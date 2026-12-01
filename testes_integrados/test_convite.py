"""A fresta do visitante anônimo na tabela de convites — e só nela.

Como em `test_rls.py`, estes testes passam quando a tentativa **falha**: SQL
cru sob o papel da web, com e sem um token apresentado.
"""

from contextlib import contextmanager
from datetime import timedelta

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import ProgrammingError
from django.test import TestCase
from django.utils import timezone

from core import db
from core.models import ModeloDoPsicologo
from core.rls import PAPEL_APLICACAO, PAPEL_WEB
from pacientes.models import ConviteDeCadastro, Paciente
from pacientes.servicos import gerar_convite, responder_convite

from .test_rls import como, consultar

Psicologo = get_user_model()

RESPONDER = "UPDATE convite_de_cadastro SET respostas = '{\"nome_completo\": \"Intruso\"}'"


@contextmanager
def visitante(convite=None):
    """A requisição anônima, tendo ou não apresentado o token de um convite."""
    with como(PAPEL_WEB):
        if convite is not None:
            db.aplicar_convite(convite.token_hash)
        yield


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        cls.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        cls.convite, _ = gerar_convite(cls.ana, 'Para a Helena')
        cls.respondido, _ = gerar_convite(cls.ana)
        responder_convite(cls.respondido, {'nome_completo': 'Helena Prado'})
        cls.do_bruno, _ = gerar_convite(cls.bruno)
        Paciente.todos.create(psicologo=cls.ana, nome_completo='Paciente Clínico')


class OQueOVisitanteLe(Base):
    def test_sem_apresentar_token_nao_ve_convite_nenhum(self):
        with visitante():
            self.assertEqual(consultar('SELECT id FROM convite_de_cadastro'), [])

    def test_com_o_token_ve_so_aquela_linha(self):
        with visitante(self.convite):
            self.assertEqual(
                consultar('SELECT id FROM convite_de_cadastro'), [(self.convite.pk,)])

    def test_nem_com_o_token_le_as_respostas_ou_o_rotulo(self):
        """Link vazado depois de respondido não devolve o que foi respondido."""
        for coluna in ('respostas', 'rotulo', 'paciente_id', '*'):
            with self.subTest(coluna=coluna):
                with self.assertRaises(ProgrammingError), visitante(self.respondido):
                    consultar(f'SELECT {coluna} FROM convite_de_cadastro')

    def test_o_token_nao_abre_nenhuma_tabela_clinica(self):
        for modelo in apps.get_models():
            if not issubclass(modelo, ModeloDoPsicologo) or modelo is ConviteDeCadastro:
                continue
            tabela = modelo._meta.db_table
            with self.subTest(tabela=tabela):
                with self.assertRaises(ProgrammingError), visitante(self.convite):
                    consultar(f'SELECT count(*) FROM {tabela}')

    def test_o_token_nao_serve_a_requisicao_autenticada_de_outro(self):
        """A fresta é do papel da web; o psicólogo logado segue vendo só os seus."""
        with como(PAPEL_APLICACAO, self.bruno):
            db.aplicar_convite(self.convite.token_hash)
            self.assertEqual(
                consultar('SELECT id FROM convite_de_cadastro'), [(self.do_bruno.pk,)])


class OQueOVisitanteGrava(Base):
    def test_responde_o_seu_e_so_uma_vez(self):
        with visitante(self.respondido):
            self.assertEqual(consultar(RESPONDER), 0)  # já respondido
        with visitante(self.convite):
            self.assertEqual(consultar(RESPONDER + ', respondido_em = now()'), 1)
            self.assertEqual(consultar(RESPONDER), 0)
        self.respondido.refresh_from_db()
        self.assertEqual(self.respondido.nome_informado, 'Helena Prado')
        self.do_bruno.refresh_from_db()
        self.assertEqual(self.do_bruno.respostas, {})

    def test_nao_responde_link_vencido(self):
        ConviteDeCadastro.todos.filter(pk=self.convite.pk).update(
            expira_em=timezone.now() - timedelta(hours=1))
        with visitante(self.convite):
            self.assertEqual(consultar(RESPONDER), 0)

    def test_nao_troca_dono_prazo_hash_paciente_nem_o_aceite(self):
        for coluna, valor in [('psicologo_id', str(self.bruno.pk)),
                              ('expira_em', "now() + interval '10 years'"),
                              ('token_hash', "'x'"), ('aceito_em', 'now()'),
                              ('paciente_id', '1'), ('rotulo', "'x'")]:
            with self.subTest(coluna=coluna):
                with self.assertRaises(ProgrammingError), visitante(self.convite):
                    consultar(f'UPDATE convite_de_cadastro SET {coluna} = {valor}')

    def test_nao_cria_nem_apaga_convite(self):
        for sql in ['DELETE FROM convite_de_cadastro',
                    "INSERT INTO convite_de_cadastro (token_hash) VALUES ('x')"]:
            with self.subTest(sql=sql):
                with self.assertRaises(ProgrammingError), visitante(self.convite):
                    consultar(sql)
