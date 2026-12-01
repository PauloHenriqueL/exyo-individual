"""FUND-03: o isolamento entre psicólogos é estrutural, não disciplinar.

Os models de tenant ainda não existem — chegam em PAC-01. Aqui o alvo é o
**contrato**: o manager recusa consulta sem escopo, a base declara o que precisa
declarar, e existe verificação que impede o próximo model de desfazer isso.

O teste de vazamento com dados reais entra em PAC-01; o de vazamento por URL,
em FUND-05.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.checks import Error
from django.db import models
from django.test import SimpleTestCase, TestCase
from django.test.utils import isolate_apps

from core.checks import validar_meta_dos_models_de_tenant
from core.models import (
    EscopoNaoDefinido, GerenciadorComEscopo, ModeloDoPsicologo,
)

Psicologo = get_user_model()


class ContratoDoManager(SimpleTestCase):
    """Não toca no banco: verifica a recusa antes de qualquer SQL."""

    def _gerenciador(self):
        class Anotacao:
            """Só precisa de um nome: o manager falha antes de tocar no banco."""

        g = GerenciadorComEscopo()
        g.model = Anotacao
        return g

    def test_consulta_sem_escopo_levanta(self):
        with self.assertRaises(EscopoNaoDefinido):
            self._gerenciador().get_queryset()

    def test_a_mensagem_ensina_as_duas_saidas(self):
        with self.assertRaises(EscopoNaoDefinido) as ctx:
            self._gerenciador().get_queryset()
        mensagem = str(ctx.exception)
        self.assertIn('objetos.do(psicologo)', mensagem)
        self.assertIn('Anotacao.todos', mensagem)


class BaseDoTenant(SimpleTestCase):
    def test_declara_manager_interno_sem_escopo(self):
        """Sem isto, admin, migrations e relacionamentos quebram."""
        meta = ModeloDoPsicologo._meta
        self.assertEqual(meta.base_manager_name, 'todos')
        self.assertEqual(meta.default_manager_name, 'todos')

    def test_aponta_para_o_usuario_do_projeto(self):
        campo = ModeloDoPsicologo._meta.get_field('psicologo')
        self.assertTrue(campo.is_relation)
        # Em model abstrato a referência fica textual, sem resolver.
        self.assertEqual(campo.remote_field.model, settings.AUTH_USER_MODEL)

    def test_declara_os_dois_managers(self):
        por_nome = {m.name: m for m in ModeloDoPsicologo._meta.local_managers}
        self.assertEqual(set(por_nome), {'objetos', 'todos'})
        self.assertIsInstance(por_nome['objetos'], GerenciadorComEscopo)
        self.assertNotIsInstance(por_nome['todos'], GerenciadorComEscopo)


@isolate_apps('core')
class VerificacaoDeMeta(SimpleTestCase):
    """A armadilha: declarar Meta própria descarta a configuração da base."""

    def test_model_que_esquece_de_herdar_a_meta_e_reprovado(self):
        class Errado(ModeloDoPsicologo):
            class Meta:
                app_label = 'core'
                db_table = 'errado'

        erros = validar_meta_dos_models_de_tenant([Errado])
        self.assertEqual(len(erros), 1)
        self.assertIsInstance(erros[0], Error)
        self.assertEqual(erros[0].id, 'core.E001')
        self.assertIn('ModeloDoPsicologo.Meta', erros[0].hint)

    def test_model_que_herda_a_meta_passa(self):
        class Certo(ModeloDoPsicologo):
            class Meta(ModeloDoPsicologo.Meta):
                app_label = 'core'
                db_table = 'certo'

        self.assertEqual(validar_meta_dos_models_de_tenant([Certo]), [])

    def test_o_projeto_inteiro_passa(self):
        from django.apps import apps
        self.assertEqual(validar_meta_dos_models_de_tenant(apps.get_models()), [])


class UsuarioPsicologo(TestCase):
    def test_login_e_por_email(self):
        self.assertEqual(Psicologo.USERNAME_FIELD, 'email')

    def test_nao_existe_username_nem_nome_partido(self):
        campos = {c.name for c in Psicologo._meta.get_fields()}
        self.assertNotIn('username', campos)
        self.assertNotIn('first_name', campos)

    def test_email_e_unico(self):
        Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana')
        with self.assertRaises(Exception):
            Psicologo.objects.create_user(
                email='ana@exemplo.com', password='y', nome_completo='Outra Ana')

    def test_criar_sem_email_falha(self):
        with self.assertRaises(ValueError):
            Psicologo.objects.create_user(
                email='', password='x', nome_completo='Sem E-mail')

    def test_superusuario(self):
        p = Psicologo.objects.create_superuser(
            email='admin@exemplo.com', password='x', nome_completo='Admin')
        self.assertTrue(p.is_staff and p.is_superuser)

    def test_iniciais(self):
        p = Psicologo(email='a@b.com', nome_completo='Amanda de Alves Souza')
        self.assertEqual(p.iniciais, 'AS')

    def test_padroes_do_consultorio(self):
        p = Psicologo(email='a@b.com', nome_completo='Ana')
        self.assertEqual(p.duracao_sessao_padrao, 50)
        self.assertTrue(p.cobrar_falta)
