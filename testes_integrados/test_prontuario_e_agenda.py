"""O prontuário onde ele encosta nos outros domínios.

`prontuario` não importa `agenda`: o registro aponta para a sessão por
referência textual, e é aqui — fora dos apps — que os dois são vistos juntos.
"""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda.models import Sessao
from core.rls import PAPEL_APLICACAO
from pacientes.models import Paciente
from pacientes.servicos import abrir_caso
from painel.management.commands import popular_demo
from prontuario import anamneses, servicos
from prontuario.models import FichaClinica, RegistroDeSessao, VersaoProntuario

from .test_rls import como, consultar

Psicologo = get_user_model()


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        cls.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        cls.maria = Paciente.todos.create(psicologo=cls.ana, nome_completo='Maria Silva')
        cls.joao = Paciente.todos.create(psicologo=cls.ana, nome_completo='João Prado')
        cls.ontem = timezone.now() - timedelta(days=1)
        cls.sessao = cls._sessao(cls.maria.caso_individual, cls.ontem)
        cls.casal = abrir_caso(cls.ana, [cls.maria, cls.joao], tipo='casal')
        cls.sessao_do_casal = cls._sessao(cls.casal, cls.ontem)

    @classmethod
    def _sessao(cls, caso, inicio):
        return Sessao.todos.create(
            psicologo=cls.ana, caso=caso, inicio=inicio, valor=Decimal('100.00'))

    def setUp(self):
        self.client.force_login(self.ana)


class RegistroDaSessao(Base):
    def novo(self, sessao):
        return f'{reverse("novo_registro")}?sessao={sessao.pk}'

    def abrir(self, sessao, paciente):
        return self.client.post(self.novo(sessao), {
            'sessao': sessao.pk, 'paciente': paciente.pk,
            'data_sessao': timezone.localdate(sessao.inicio).isoformat()})

    def test_sessao_individual_ja_traz_o_paciente_e_a_data(self):
        tela = self.client.get(self.novo(self.sessao))
        formulario = tela.context['formulario']
        self.assertEqual(formulario['paciente'].value(), self.maria.pk)
        self.assertEqual(formulario['data_sessao'].value(), timezone.localdate(self.ontem))
        self.assertEqual(formulario['sessao'].value(), self.sessao.pk)
        self.assertContains(tela, 'Registro da sessão de')

    def test_sessao_de_casal_deixa_escolher_de_quem_e_o_registro(self):
        formulario = self.client.get(self.novo(self.sessao_do_casal)).context['formulario']
        self.assertIsNone(formulario['paciente'].value())
        self.assertEqual(formulario['sessao'].value(), self.sessao_do_casal.pk)

    def test_o_registro_nasce_ligado_a_sessao(self):
        resposta = self.abrir(self.sessao, self.maria)
        registro = RegistroDeSessao.objetos.do(self.ana).get()
        self.assertRedirects(resposta, reverse('editar_registro', args=[registro.pk]))
        self.assertEqual((registro.sessao, registro.paciente, registro.data_sessao),
                         (self.sessao, self.maria, timezone.localdate(self.ontem)))

    def test_um_registro_por_participante_por_sessao(self):
        self.abrir(self.sessao_do_casal, self.maria)
        self.abrir(self.sessao_do_casal, self.joao)
        repetido = self.abrir(self.sessao_do_casal, self.maria)
        self.assertContains(repetido, 'Esta sessão já tem registro deste paciente.')
        self.assertEqual(
            set(RegistroDeSessao.objetos.do(self.ana).values_list('sessao', 'paciente')),
            {(self.sessao_do_casal.pk, self.maria.pk), (self.sessao_do_casal.pk, self.joao.pk)})

    def test_o_banco_tambem_recusa_o_segundo_registro(self):
        servicos.criar_registro(self.ana, self.maria, date.today(), sessao=self.sessao)
        with self.assertRaises(IntegrityError), transaction.atomic():
            servicos.criar_registro(self.ana, self.maria, date.today(), sessao=self.sessao)

    def test_registro_sem_sessao_continua_livre(self):
        """A ligação é opcional: o registro existe sem agendamento."""
        servicos.criar_registro(self.ana, self.maria, date.today())
        servicos.criar_registro(self.ana, self.maria, date.today())
        self.assertEqual(RegistroDeSessao.objetos.do(self.ana).count(), 2)

    def test_quem_nao_participa_da_sessao_e_recusado(self):
        resposta = self.abrir(self.sessao, self.joao)
        self.assertContains(resposta, 'Este paciente não participa desta sessão.')
        self.assertFalse(RegistroDeSessao.objetos.do(self.ana).exists())

    def test_sessao_que_ainda_nao_comecou_e_recusada(self):
        amanha = self._sessao(self.maria.caso_individual, timezone.now() + timedelta(days=1))
        resposta = self.abrir(amanha, self.maria)
        self.assertContains(resposta, 'Só dá para registrar sessão que já começou.')
        self.assertFalse(RegistroDeSessao.objetos.do(self.ana).exists())

    def test_sessao_com_registro_nao_some_da_agenda(self):
        servicos.criar_registro(self.ana, self.maria, date.today(), sessao=self.sessao)
        with self.assertRaises(ProtectedError):
            self.sessao.delete()

    def test_identificador_que_nao_e_numero_abre_o_formulario_sem_ligacao(self):
        tela = self.client.get(f'{reverse("novo_registro")}?sessao=abc')
        self.assertEqual(tela.status_code, 200)
        self.assertNotContains(tela, 'Registro da sessão de')


class SqlCru(Base):
    """As tabelas novas do prontuário atrás do isolamento por linha."""

    def test_so_devolve_as_linhas_do_dono(self):
        dele = Paciente.todos.create(psicologo=self.bruno, nome_completo='Do Bruno')
        for psicologo, paciente in ((self.ana, self.maria), (self.bruno, dele)):
            registro = servicos.criar_registro(psicologo, paciente, date.today())
            servicos.salvar_revisao(registro, f'Evolução de {paciente}.', '')
            servicos.assinar(registro)
            tema = anamneses.roteiro(psicologo).first()
            anamneses.salvar(psicologo, paciente, {tema.pk: f'Queixa de {paciente}.'})

        with como(PAPEL_APLICACAO, self.ana):
            self.assertEqual(consultar('SELECT evolucao FROM versao_prontuario'),
                             [('Evolução de Maria Silva.',)])
            self.assertEqual(consultar('SELECT texto FROM resposta_de_anamnese'),
                             [('Queixa de Maria Silva.',)])
            for tabela in ('anamnese', 'tema_de_anamnese'):
                with self.subTest(tabela=tabela):
                    self.assertEqual(
                        consultar(f'SELECT DISTINCT psicologo_id FROM {tabela}'),
                        [(self.ana.pk,)])

    def test_a_requisicao_autenticada_tambem_nao_altera_a_versao(self):
        registro = servicos.criar_registro(self.ana, self.maria, date.today())
        servicos.salvar_revisao(registro, 'Original.', '')
        servicos.assinar(registro)
        with self.assertRaises(DatabaseError), como(PAPEL_APLICACAO, self.ana):
            consultar("UPDATE versao_prontuario SET evolucao = 'adulterada'")
        self.assertEqual(VersaoProntuario.todos.get().evolucao, 'Original.')


class LimpezaDaDemonstracao(Base):
    def test_recriar_a_demonstracao_apaga_ate_o_prontuario_congelado(self):
        """O gatilho recusa apagar versão e ficha; só a limpeza da conta de
        demonstração passa por ele, e o religa em seguida."""
        registro = servicos.criar_registro(self.ana, self.maria, date.today(), sessao=self.sessao)
        servicos.salvar_revisao(registro, 'Evolução fictícia.', '')
        servicos.assinar(registro)
        servicos.salvar_ficha(self.ana, self.maria, demanda_inicial='Demanda fictícia.',
                              objetivos='', encerramento='')
        tema = anamneses.roteiro(self.ana).first()
        anamneses.salvar(self.ana, self.maria, {tema.pk: 'Queixa fictícia.'})
        dele = Paciente.todos.create(psicologo=self.bruno, nome_completo='Do Bruno')
        servicos.salvar_ficha(self.bruno, dele, demanda_inicial='Demanda dele.',
                              objetivos='', encerramento='')

        # O teste é uma transação só; no uso real o que foi gravado antes já
        # está confirmado. Sem isto as checagens adiadas de chave estrangeira
        # ficam pendentes, e o Postgres recusa mexer no gatilho da tabela.
        connection.check_constraints()
        # É o que o `--recriar` faz com a conta antes de povoá-la de novo.
        popular_demo.Command()._limpar(self.ana)
        self.ana.delete()

        self.assertFalse(VersaoProntuario.todos.exists())
        # O gatilho voltou, e a ficha dos outros continuou onde estava.
        with self.assertRaises(DatabaseError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("UPDATE ficha_clinica SET demanda_inicial = 'adulterada'")
        self.assertEqual(FichaClinica.todos.get().demanda_inicial, 'Demanda dele.')
