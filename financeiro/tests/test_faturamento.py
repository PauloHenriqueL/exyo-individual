"""SES-02 e FIN-01/02 — a costura entre agenda e financeiro.

O trecho de maior risco do piloto: é aqui que `valor_pago` pode passar a mentir.
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from agenda.models import Sessao
from financeiro import servicos
from financeiro.models import ContaAReceber, Recebimento
from pacientes.models import Paciente
from pacientes.servicos import definir_cobranca

Psicologo = get_user_model()


def aware(dia, hora=time(10)):
    return timezone.make_aware(
        datetime.combine(dia, hora), timezone.get_current_timezone())


class Base(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'), cobrar_falta=True)
        self.paciente = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Joana Prado')
        self.hoje = date.today()

    def sessao(self, dia=None, **extra):
        return Sessao.todos.create(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            inicio=aware(dia or self.hoje), duracao_min=50,
            valor=Decimal('200.00'), **extra)


class Faturamento(Base):
    def test_realizada_gera_conta(self):
        conta = servicos.pontuar_frequencia(self.sessao(), 'realizada')
        self.assertIsNotNone(conta)
        self.assertEqual(conta.valor, Decimal('200.00'))
        self.assertEqual(conta.situacao, 'aberta')

    def test_falta_gera_conta_quando_o_consultorio_cobra(self):
        self.assertIsNotNone(servicos.pontuar_frequencia(self.sessao(), 'falta'))

    def test_falta_nao_gera_quando_o_consultorio_nao_cobra(self):
        self.ana.cobrar_falta = False
        self.ana.save()
        self.assertIsNone(servicos.pontuar_frequencia(self.sessao(), 'falta'))

    def test_cancelada_nunca_gera(self):
        self.assertIsNone(servicos.pontuar_frequencia(self.sessao(), 'cancelada_paciente'))

    def test_agendada_nao_e_divida(self):
        self.assertIsNone(servicos.pontuar_frequencia(self.sessao(), 'agendada'))

    def test_repontuar_nao_duplica_conta(self):
        sessao = self.sessao()
        servicos.pontuar_frequencia(sessao, 'realizada')
        servicos.pontuar_frequencia(sessao, 'falta')
        self.assertEqual(ContaAReceber.objetos.do(self.ana).count(), 1)

    def test_voltar_para_cancelada_cancela_a_conta(self):
        sessao = self.sessao()
        servicos.pontuar_frequencia(sessao, 'realizada')
        servicos.pontuar_frequencia(sessao, 'cancelada_paciente')
        sessao.refresh_from_db()
        self.assertEqual(sessao.conta.situacao, 'cancelada')

    def test_conta_ja_paga_nunca_e_cancelada(self):
        """O dinheiro entrou; apagar o registro faria o recebimento apontar
        para o vazio."""
        sessao = self.sessao()
        conta = servicos.pontuar_frequencia(sessao, 'realizada')
        servicos.registrar_recebimento(
            psicologo=self.ana, caso=self.paciente.caso_individual, valor=Decimal('200.00'),
            data=self.hoje, forma='pix')

        servicos.pontuar_frequencia(sessao, 'cancelada_paciente')
        conta.refresh_from_db()
        self.assertEqual(conta.situacao, 'quitada')

    def test_mensalista_nao_gera_conta_por_sessao(self):
        definir_cobranca(self.paciente.caso_individual,
                         modelo='mensalidade', dia_vencimento=10)
        self.assertIsNone(servicos.pontuar_frequencia(self.sessao(), 'realizada'))

    def test_valor_da_conta_vem_da_sessao_e_nao_do_paciente_atual(self):
        """A sessão congelou o valor; reajuste posterior não reescreve."""
        sessao = self.sessao()
        definir_cobranca(self.paciente.caso_individual, valor=Decimal('500.00'))
        conta = servicos.pontuar_frequencia(sessao, 'realizada')
        self.assertEqual(conta.valor, Decimal('200.00'))


class Recebimentos(Base):
    def _conta(self, valor='200.00', dia=None):
        s = self.sessao(dia=dia)
        s.valor = Decimal(valor)
        s.save()
        return servicos.pontuar_frequencia(s, 'realizada')

    def test_quita_a_conta(self):
        conta = self._conta()
        servicos.registrar_recebimento(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            valor=Decimal('200.00'), data=self.hoje, forma='pix')
        conta.refresh_from_db()
        self.assertEqual(conta.situacao, 'quitada')
        self.assertEqual(conta.saldo, Decimal('0.00'))

    def test_um_pix_quita_varias_contas(self):
        contas = [self._conta(dia=self.hoje - timedelta(days=i)) for i in range(4)]
        servicos.registrar_recebimento(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            valor=Decimal('800.00'), data=self.hoje, forma='pix')
        for c in contas:
            c.refresh_from_db()
            self.assertEqual(c.situacao, 'quitada')

    def test_pagamento_parcial_deixa_saldo_certo(self):
        conta = self._conta()
        servicos.registrar_recebimento(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            valor=Decimal('50.00'), data=self.hoje, forma='dinheiro')
        conta.refresh_from_db()
        self.assertEqual(conta.situacao, 'aberta')
        self.assertEqual(conta.saldo, Decimal('150.00'))

    def test_abate_da_conta_mais_antiga_primeiro(self):
        antiga = self._conta(dia=self.hoje - timedelta(days=30))
        nova = self._conta(dia=self.hoje)
        servicos.registrar_recebimento(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            valor=Decimal('200.00'), data=self.hoje, forma='pix')
        antiga.refresh_from_db(); nova.refresh_from_db()
        self.assertEqual(antiga.situacao, 'quitada')
        self.assertEqual(nova.situacao, 'aberta')

    def test_sobra_nao_vira_saldo_negativo(self):
        conta = self._conta()
        servicos.registrar_recebimento(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            valor=Decimal('500.00'), data=self.hoje, forma='pix')
        conta.refresh_from_db()
        self.assertEqual(conta.valor_pago, Decimal('200.00'))

    def test_estorno_reabre_a_conta(self):
        conta = self._conta()
        recebimento = servicos.registrar_recebimento(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            valor=Decimal('200.00'), data=self.hoje, forma='pix')
        servicos.estornar_recebimento(recebimento)

        conta.refresh_from_db(); recebimento.refresh_from_db()
        self.assertEqual(conta.situacao, 'aberta')
        self.assertEqual(conta.valor_pago, Decimal('0.00'))
        self.assertTrue(recebimento.estornado)

    def test_estorno_nao_apaga_o_registro(self):
        recebimento = servicos.registrar_recebimento(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            valor=Decimal('10.00'), data=self.hoje, forma='pix')
        servicos.estornar_recebimento(recebimento)
        self.assertTrue(Recebimento.todos.filter(pk=recebimento.pk).exists())

    def test_estornar_duas_vezes_nao_corrompe(self):
        conta = self._conta()
        r = servicos.registrar_recebimento(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            valor=Decimal('200.00'), data=self.hoje, forma='pix')
        servicos.estornar_recebimento(r)
        servicos.estornar_recebimento(r)
        conta.refresh_from_db()
        self.assertEqual(conta.valor_pago, Decimal('0.00'))

    def test_valor_pago_sempre_bate_com_as_aplicacoes(self):
        """A invariante que protege o campo desnormalizado."""
        contas = [self._conta(dia=self.hoje - timedelta(days=i)) for i in range(3)]
        servicos.registrar_recebimento(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            valor=Decimal('350.00'), data=self.hoje, forma='pix')
        for c in contas:
            c.refresh_from_db()
            soma = sum(a.valor_aplicado for a in c.aplicacoes.all())
            self.assertEqual(c.valor_pago, soma or Decimal('0.00'))

    def test_isentar_preserva_a_conta(self):
        conta = self._conta()
        servicos.isentar(conta, 'Paciente avisou com antecedência')
        conta.refresh_from_db()
        self.assertEqual(conta.situacao, 'isenta')
        self.assertIn('antecedência', conta.motivo_isencao)


class Mensalidades(Base):
    def setUp(self):
        super().setUp()
        definir_cobranca(self.paciente.caso_individual, modelo='mensalidade',
                         valor=Decimal('800.00'), dia_vencimento=10)

    def test_gera_a_conta_do_mes(self):
        resultado = servicos.gerar_mensalidades(self.ana)
        self.assertEqual(resultado['contas_criadas'], 1)
        conta = ContaAReceber.objetos.do(self.ana).get()
        self.assertEqual(conta.valor, Decimal('800.00'))
        self.assertEqual(conta.vencimento.day, 10)

    def test_rodar_duas_vezes_no_mes_nao_duplica(self):
        servicos.gerar_mensalidades(self.ana)
        servicos.gerar_mensalidades(self.ana)
        self.assertEqual(ContaAReceber.objetos.do(self.ana).count(), 1)

    def test_paciente_inativo_nao_gera(self):
        self.paciente.status = 'inativo'
        self.paciente.save()
        self.assertEqual(servicos.gerar_mensalidades(self.ana)['contas_criadas'], 0)

    def test_dia_29_em_fevereiro_nao_estoura(self):
        """Vencimento no dia 31 num mês de 30 dias tem que cair no último."""
        definir_cobranca(self.paciente.caso_individual, modelo='mensalidade',
                         valor=Decimal('800.00'), dia_vencimento=31)
        servicos.gerar_mensalidades(self.ana, referencia=date(2026, 2, 1))
        conta = ContaAReceber.objetos.do(self.ana).get()
        self.assertEqual(conta.vencimento, date(2026, 2, 28))


class Isolamento(Base):
    def test_conta_nasce_no_escopo_certo(self):
        bruno = Psicologo.objects.create_user(
            email='b@exemplo.com', password='x', nome_completo='Bruno')
        servicos.pontuar_frequencia(self.sessao(), 'realizada')
        self.assertEqual(ContaAReceber.objetos.do(self.ana).count(), 1)
        self.assertEqual(ContaAReceber.objetos.do(bruno).count(), 0)
