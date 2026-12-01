"""A sessão de um casal é uma sessão só, com uma conta só e frequência do caso."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda.emails import enviar_confirmacao
from agenda.models import Sessao
from financeiro import servicos as financeiro
from financeiro.models import ContaAReceber
from pacientes.models import Paciente
from pacientes.servicos import abrir_caso

Psicologo = get_user_model()


class SessaoDeCasal(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'))
        self.maria = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Maria Silva', email='maria@exemplo.com')
        self.joao = Paciente.todos.create(
            psicologo=self.ana, nome_completo='João Silva', email='joao@exemplo.com')
        self.casal = abrir_caso(
            self.ana, [self.maria, self.joao], tipo='casal',
            pagador_paciente=self.joao, valor=Decimal('320.00'))
        self.client.force_login(self.ana)

    def sessao(self, dias=-1, hora=10):
        quando = timezone.make_aware(
            datetime.combine(date.today() + timedelta(days=dias), time(hora)))
        return Sessao.todos.create(
            psicologo=self.ana, caso=self.casal, inicio=quando,
            valor=self.casal.valor_da_sessao())

    def test_agendar_pelo_formulario_congela_o_valor_do_casal(self):
        self.client.post(reverse('nova_sessao'), {
            'caso': self.casal.pk, 'data': date.today().isoformat(), 'hora': '10:00',
            'duracao_min': '50', 'modalidade': 'presencial', 'valor': ''})
        self.assertEqual(Sessao.objetos.do(self.ana).get().valor, Decimal('320.00'))

    def test_pontuar_gera_uma_conta_so_para_o_caso(self):
        conta = financeiro.pontuar_frequencia(self.sessao(), 'realizada')
        self.assertEqual((conta.caso, conta.valor), (self.casal, Decimal('320.00')))
        self.assertEqual(ContaAReceber.objetos.do(self.ana).count(), 1)

    def test_a_conta_aparece_na_ficha_dos_dois(self):
        financeiro.pontuar_frequencia(self.sessao(), 'realizada')
        for paciente in (self.maria, self.joao):
            contexto = self.client.get(
                reverse('ficha_paciente', args=[paciente.pk])).context
            self.assertEqual(contexto['saldo_devedor'], Decimal('320.00'))
            self.assertEqual(contexto['contagem']['realizadas'], 1)

    def test_frequencia_do_caso_conta_a_sessao_uma_vez(self):
        financeiro.pontuar_frequencia(self.sessao(-1), 'realizada')
        financeiro.pontuar_frequencia(self.sessao(-8), 'falta')
        contexto = self.client.get(reverse('ficha_caso', args=[self.casal.pk])).context
        self.assertEqual(contexto['contagem']['realizadas'], 1)
        self.assertEqual(contexto['contagem']['faltas'], 1)
        self.assertEqual(contexto['taxa_falta'], 50)

    def test_recebimento_abate_a_conta_do_caso(self):
        conta = financeiro.pontuar_frequencia(self.sessao(), 'realizada')
        financeiro.registrar_recebimento(
            psicologo=self.ana, caso=self.casal, valor=Decimal('320.00'),
            data=date.today(), forma='pix')
        conta.refresh_from_db()
        self.assertEqual(conta.situacao, 'quitada')

    def test_o_aviso_vai_para_os_dois_participantes(self):
        entregue = enviar_confirmacao(self.sessao(dias=2))
        self.assertTrue(entregue['paciente'])
        para = [m.to for m in mail.outbox if 'maria@exemplo.com' in m.to]
        self.assertEqual(para, [['maria@exemplo.com', 'joao@exemplo.com']])


class CobrancaDoCancelamento(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'), cobrar_falta=True)
        self.maria = Paciente.todos.create(psicologo=self.ana, nome_completo='Maria Silva')
        self.sessao = Sessao.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual,
            inicio=timezone.now() - timedelta(days=1), valor=Decimal('200.00'))
        self.client.force_login(self.ana)

    def test_cancelamento_do_paciente_nao_cobra_por_padrao(self):
        self.assertIsNone(financeiro.pontuar_frequencia(self.sessao, 'cancelada_paciente'))
        self.assertFalse(self.sessao.cobrada)

    def test_cancelamento_do_paciente_pode_ser_cobrado(self):
        conta = financeiro.pontuar_frequencia(self.sessao, 'cancelada_paciente', cobrar=True)
        self.assertEqual(conta.valor, Decimal('200.00'))

    def test_a_escolha_de_cobrar_chega_pela_tela(self):
        self.client.post(reverse('pontuar', args=[self.sessao.pk]),
                         {'status': 'cancelada_paciente_cobrada'})
        self.sessao.refresh_from_db()
        self.assertEqual((self.sessao.status, self.sessao.cobrada),
                         ('cancelada_paciente', True))
        self.assertIsNotNone(self.sessao.conta)

    def test_cancelamento_do_profissional_nunca_cobra(self):
        self.assertIsNone(financeiro.pontuar_frequencia(
            self.sessao, 'cancelada_profissional', cobrar=True))

    def test_falta_segue_o_padrao_do_consultorio(self):
        self.assertIsNotNone(financeiro.pontuar_frequencia(self.sessao, 'falta'))
        self.ana.cobrar_falta = False
        self.ana.save()
        outra = Sessao.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual,
            inicio=timezone.now() - timedelta(days=2), valor=Decimal('200.00'))
        self.assertIsNone(financeiro.pontuar_frequencia(outra, 'falta'))

    def test_quem_cancelou_e_registrado_pelo_formulario_da_sessao(self):
        self.client.post(reverse('cancelar_sessao', args=[self.sessao.pk]),
                         {'quem': 'cancelada_profissional'})
        self.sessao.refresh_from_db()
        self.assertEqual(self.sessao.status, 'cancelada_profissional')
