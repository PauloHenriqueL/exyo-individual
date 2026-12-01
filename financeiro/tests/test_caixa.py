"""Despesa com baixa, outros ganhos e fluxo de caixa.

- `Ocorrencias` — a regra mensal é uma linha e aparece em todo mês; a de um
  mês só, no mês dela.
- `Baixas` — pagar, desfazer, encerrar e excluir; o valor pago fica no mês.
- `OutrosGanhos` — o mesmo, do outro lado do caixa.
- `FluxoDeCaixa` — o realizado pelo dia em que o dinheiro andou, e o previsto.
- `Telas` e `NoBanco` — o caminho pela tela e a fronteira entre psicólogos.

As datas são de 2025, fixas e no passado: a baixa recusa data futura, e o
teste não pode depender do dia em que roda.
"""

from datetime import date
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from auditoria.api import historico_de
from core.models import DonoDiferente
from core.rls import PAPEL_APLICACAO
from financeiro import servicos_caixa as caixa
from financeiro.models import (
    BaixaDeDespesa, CategoriaDespesa, ContaAReceber, Despesa, Recebimento,
    RecebimentoExterno, ReceitaExterna,
)
from pacientes.models import Paciente
from testes_integrados.test_rls import como, consultar

Psicologo = get_user_model()

AGOSTO, SETEMBRO = date(2025, 8, 1), date(2025, 9, 1)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        cls.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')

        categoria = CategoriaDespesa.todos.create(psicologo=cls.ana, nome='Consultório')
        cls.aluguel = Despesa.todos.create(
            psicologo=cls.ana, categoria=categoria, descricao='Aluguel da sala',
            valor=Decimal('1200.00'), vencimento=date(2025, 1, 31), mensal=True)
        cls.curso = Despesa.todos.create(
            psicologo=cls.ana, categoria=categoria, descricao='Curso',
            valor=Decimal('890.00'), vencimento=date(2025, 8, 12))
        cls.do_bruno = Despesa.todos.create(
            psicologo=cls.bruno, descricao='Sala do Bruno', valor=Decimal('900.00'),
            vencimento=date(2025, 1, 5), mensal=True,
            categoria=CategoriaDespesa.todos.create(psicologo=cls.bruno, nome='Consultório'))

        cls.supervisao = ReceitaExterna.todos.create(
            psicologo=cls.ana, descricao='Supervisão', valor=Decimal('600.00'),
            vencimento=date(2025, 1, 10), mensal=True)
        cls.clt = ReceitaExterna.todos.create(
            psicologo=cls.ana, descricao='CLT no hospital', valor=Decimal('3000.00'),
            vencimento=date(2025, 1, 5), mensal=True, entra_no_carne_leao=False)
        cls.palestra = ReceitaExterna.todos.create(
            psicologo=cls.ana, descricao='Palestra', valor=Decimal('800.00'),
            vencimento=date(2025, 8, 20))

    def despesas(self, mes, psicologo=None):
        return caixa.ocorrencias_do_mes(Despesa.objetos.do(psicologo or self.ana), mes)

    def ganhos(self, mes):
        return caixa.ocorrencias_do_mes(ReceitaExterna.objetos.do(self.ana), mes)

    def ganho(self, receita, mes):
        return next(o for o in self.ganhos(mes) if o.regra == receita)


class Ocorrencias(Base):
    def test_mensal_aparece_em_todo_mes_e_avulsa_so_no_dela(self):
        self.assertEqual([o.regra.descricao for o in self.despesas(AGOSTO)],
                         ['Curso', 'Aluguel da sala'])
        self.assertEqual([o.regra.descricao for o in self.despesas(SETEMBRO)],
                         ['Aluguel da sala'])
        self.assertEqual(self.despesas(date(2024, 12, 1)), [],
                         'antes do primeiro vencimento a regra ainda não existe')

    def test_dia_31_cai_no_ultimo_dia_do_mes_mais_curto(self):
        self.assertEqual(self.despesas(date(2025, 2, 1))[0].vencimento, date(2025, 2, 28))
        self.assertEqual(self.despesas(date(2025, 3, 1))[0].vencimento, date(2025, 3, 31))

    def test_a_mensal_e_uma_linha_so_no_banco(self):
        for mes in range(1, 13):
            self.despesas(date(2025, mes, 1))
        self.assertEqual(Despesa.objetos.do(self.ana).count(), 2)

    def test_encerrada_para_de_aparecer_depois_do_ultimo_mes(self):
        caixa.encerrar(self.aluguel, AGOSTO)
        self.assertEqual(len(self.despesas(AGOSTO)), 2)
        self.assertEqual(self.despesas(SETEMBRO), [])

    def test_a_de_um_mes_so_nao_se_encerra(self):
        with self.assertRaises(ValidationError):
            caixa.encerrar(self.curso, AGOSTO)

    def test_atraso_e_vencida_e_nao_paga(self):
        aluguel = self.despesas(AGOSTO)[1]
        with mock.patch.object(caixa, 'hoje', return_value=date(2025, 8, 31)):
            self.assertFalse(aluguel.atrasada, 'vence hoje: ainda não atrasou')
        with mock.patch.object(caixa, 'hoje', return_value=date(2025, 9, 1)):
            self.assertTrue(aluguel.atrasada)
        caixa.pagar(self.aluguel, AGOSTO, pago_em=date(2025, 9, 3))
        self.assertFalse(self.despesas(AGOSTO)[1].atrasada)

    def test_cada_um_ve_so_as_proprias(self):
        self.assertEqual([o.regra.descricao for o in self.despesas(AGOSTO, self.bruno)],
                         ['Sala do Bruno'])


class Baixas(Base):
    def test_pagar_marca_so_aquele_mes_e_guarda_o_valor_pago(self):
        caixa.pagar(self.aluguel, AGOSTO, pago_em=date(2025, 8, 28))
        self.aluguel.valor = Decimal('1350.00')  # reajuste
        self.aluguel.save()

        agosto, setembro = self.despesas(AGOSTO)[1], self.despesas(SETEMBRO)[0]
        self.assertTrue(agosto.quitada)
        self.assertEqual(agosto.valor, Decimal('1200.00'),
                         'o que saiu do caixa não muda com o reajuste')
        self.assertFalse(setembro.quitada)
        self.assertEqual(setembro.valor, Decimal('1350.00'))

    def test_o_valor_pago_pode_ser_outro(self):
        """A conta de luz muda todo mês; multa e juros também entram aqui."""
        caixa.pagar(self.aluguel, AGOSTO, pago_em=date(2025, 9, 5), valor=Decimal('1224.00'))
        self.assertEqual(self.despesas(AGOSTO)[1].valor, Decimal('1224.00'))

    def test_nao_paga_duas_vezes_nem_no_futuro_nem_em_mes_que_nao_existe(self):
        caixa.pagar(self.aluguel, AGOSTO, pago_em=date(2025, 8, 28))
        recusados = [(self.aluguel, AGOSTO, date(2025, 8, 29)),
                     (self.aluguel, SETEMBRO, date(2099, 1, 1)),
                     (self.curso, SETEMBRO, date(2025, 9, 1))]
        for despesa, mes, pago_em in recusados:
            with self.subTest(despesa=despesa.descricao, mes=mes):
                with self.assertRaises(ValidationError):
                    caixa.pagar(despesa, mes, pago_em=pago_em)

    def test_desfazer_volta_a_ficar_em_aberto(self):
        caixa.pagar(self.curso, AGOSTO, pago_em=date(2025, 8, 12))
        caixa.desfazer(self.curso, AGOSTO)
        self.assertFalse(self.despesas(AGOSTO)[0].quitada)
        with self.assertRaises(ValidationError):
            caixa.desfazer(self.curso, AGOSTO)

    def test_despesa_com_mes_pago_se_encerra_e_nao_se_apaga(self):
        caixa.pagar(self.aluguel, AGOSTO, pago_em=date(2025, 8, 28))
        with self.assertRaises(ValidationError):
            caixa.excluir(self.aluguel)
        with self.assertRaises(ProtectedError):
            self.aluguel.delete()  # nem por fora do serviço: o banco segura

        caixa.excluir(self.curso)
        self.assertEqual([d.descricao for d in Despesa.objetos.do(self.ana)],
                         ['Aluguel da sala'])

    def test_ultimo_mes_so_para_a_mensal_e_nunca_antes_do_comeco(self):
        self.curso.fim = date(2025, 9, 30)
        with self.assertRaises(ValidationError):
            self.curso.full_clean()
        self.aluguel.fim = date(2024, 12, 31)
        with self.assertRaises(ValidationError):
            self.aluguel.full_clean()

    def test_mudar_as_datas_nao_pode_deixar_mes_pago_de_fora(self):
        """A baixa sumiria da tela e continuaria contando no caixa."""
        caixa.pagar(self.aluguel, AGOSTO, pago_em=date(2025, 8, 28))
        with self.assertRaises(ValidationError):
            caixa.encerrar(self.aluguel, date(2025, 7, 1))
        self.aluguel.refresh_from_db()
        self.aluguel.vencimento = date(2025, 9, 5)
        with self.assertRaises(ValidationError):
            self.aluguel.full_clean()

    def test_nao_dou_baixa_na_despesa_de_outro(self):
        with self.assertRaises(DonoDiferente):
            BaixaDeDespesa.todos.create(
                psicologo=self.bruno, despesa=self.aluguel, mes=AGOSTO,
                pago_em=AGOSTO, valor=Decimal('1.00'))

    def test_a_baixa_entra_no_historico_da_despesa(self):
        caixa.pagar(self.aluguel, AGOSTO, pago_em=date(2025, 8, 28))
        caixa.desfazer(self.aluguel, AGOSTO)
        trilha = list(historico_de(self.ana, self.aluguel).order_by('pk')
                      .values_list('acao', 'alvo'))
        self.assertEqual(trilha[-2:], [('criar', 'financeiro.baixadedespesa'),
                                       ('excluir', 'financeiro.baixadedespesa')])


class OutrosGanhos(Base):
    def test_mensal_aparece_todo_mes_e_avulso_so_no_dele(self):
        self.assertEqual({o.regra.descricao for o in self.ganhos(AGOSTO)},
                         {'Supervisão', 'CLT no hospital', 'Palestra'})
        self.assertEqual({o.regra.descricao for o in self.ganhos(SETEMBRO)},
                         {'Supervisão', 'CLT no hospital'})

    def test_receber_marca_o_mes_e_guarda_o_valor(self):
        caixa.receber(self.palestra, AGOSTO, recebido_em=date(2025, 8, 21),
                      valor=Decimal('750.00'))
        ocorrencia = self.ganho(self.palestra, AGOSTO)
        self.assertTrue(ocorrencia.quitada)
        self.assertEqual(ocorrencia.valor, Decimal('750.00'))
        self.assertEqual(ocorrencia.baixa.recebido_em, date(2025, 8, 21))

    def test_nao_recebe_duas_vezes_o_mesmo_mes(self):
        caixa.receber(self.supervisao, AGOSTO, recebido_em=date(2025, 8, 10))
        with self.assertRaises(ValidationError):
            caixa.receber(self.supervisao, AGOSTO, recebido_em=date(2025, 8, 11))
        caixa.receber(self.supervisao, SETEMBRO, recebido_em=date(2025, 9, 10))
        self.assertEqual(RecebimentoExterno.objetos.do(self.ana).count(), 2)

    def test_desfazer_devolve_a_a_receber(self):
        caixa.receber(self.supervisao, AGOSTO, recebido_em=date(2025, 8, 10))
        caixa.desfazer(self.supervisao, AGOSTO)
        self.assertFalse(self.ganho(self.supervisao, AGOSTO).quitada)

    def test_encerrado_para_de_aparecer_depois(self):
        caixa.encerrar(self.supervisao, AGOSTO)
        self.assertIn('Supervisão', {o.regra.descricao for o in self.ganhos(AGOSTO)})
        self.assertNotIn('Supervisão', {o.regra.descricao for o in self.ganhos(SETEMBRO)})

    def test_com_recebimento_nao_se_apaga(self):
        caixa.receber(self.palestra, AGOSTO, recebido_em=date(2025, 8, 21))
        with self.assertRaises(ValidationError):
            caixa.excluir(self.palestra)

    def test_o_recebimento_entra_no_historico_do_ganho(self):
        caixa.receber(self.palestra, AGOSTO, recebido_em=date(2025, 8, 21))
        ultimo = historico_de(self.ana, self.palestra).order_by('pk').last()
        self.assertEqual((ultimo.acao, ultimo.alvo),
                         ('criar', 'financeiro.recebimentoexterno'))


class FluxoDeCaixa(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.caso = Paciente.todos.create(
            psicologo=cls.ana, nome_completo='Marcos Teles').caso_individual

    def recebe(self, dia, valor='200.00', **campos):
        return Recebimento.todos.create(
            psicologo=self.ana, caso=self.caso, valor=Decimal(valor), data=dia,
            forma='pix', **campos)

    def deve(self, vencimento, valor='200.00', pago='0.00'):
        return ContaAReceber.todos.create(
            psicologo=self.ana, caso=self.caso, competencia=vencimento.replace(day=1),
            vencimento=vencimento, valor=Decimal(valor), valor_pago=Decimal(pago))

    def agosto(self):
        return caixa.fluxo_do_ano(self.ana, 2025)[7]

    def test_o_realizado_e_o_previsto_do_mes(self):
        """Agosto: um paciente pagou e outro deve; o aluguel saiu e o curso
        não; a supervisão entrou, o salário e a palestra ainda não."""
        self.recebe(date(2025, 8, 12))
        self.deve(date(2025, 8, 20))
        caixa.pagar(self.aluguel, AGOSTO, pago_em=date(2025, 8, 31))
        caixa.receber(self.supervisao, AGOSTO, recebido_em=date(2025, 8, 10))

        fluxo = self.agosto()
        self.assertEqual((fluxo.de_pacientes, fluxo.de_outros_ganhos, fluxo.entradas),
                         (Decimal('200.00'), Decimal('600.00'), Decimal('800.00')))
        self.assertEqual(fluxo.saidas, Decimal('1200.00'))
        self.assertEqual(fluxo.saldo, Decimal('-400.00'))
        self.assertEqual(fluxo.a_receber, Decimal('4000.00'), 'conta 200 + CLT 3000 + palestra 800')
        self.assertEqual(fluxo.a_pagar, Decimal('890.00'))
        self.assertEqual(fluxo.saldo_previsto, Decimal('2710.00'))

    def test_conta_no_mes_em_que_o_dinheiro_andou(self):
        """O aluguel de agosto pago em setembro é saída de setembro."""
        caixa.pagar(self.aluguel, AGOSTO, pago_em=date(2025, 9, 3))
        caixa.receber(self.palestra, AGOSTO, recebido_em=date(2025, 9, 15))

        agosto, setembro = caixa.fluxo_do_ano(self.ana, 2025)[7:9]
        self.assertEqual((agosto.saidas, agosto.de_outros_ganhos), (Decimal('0.00'),) * 2)
        self.assertEqual(agosto.a_pagar, Decimal('890.00'), 'só o curso continua em aberto')
        self.assertEqual(setembro.saidas, Decimal('1200.00'))
        self.assertEqual(setembro.de_outros_ganhos, Decimal('800.00'))
        self.assertEqual(setembro.a_pagar, Decimal('1200.00'), 'o aluguel de setembro')

    def test_recebimento_estornado_nao_e_entrada(self):
        self.recebe(date(2025, 8, 12), estornado_em=timezone.now())
        self.assertEqual(self.agosto().de_pacientes, Decimal('0.00'))

    def test_conta_paga_em_parte_entra_pelo_saldo_e_a_quitada_nao_entra(self):
        self.deve(date(2025, 8, 20), valor='200.00', pago='50.00')
        quitada = self.deve(date(2025, 8, 25))
        quitada.situacao = 'quitada'
        quitada.save()
        self.supervisao.delete()
        self.clt.delete()
        self.palestra.delete()
        self.assertEqual(self.agosto().a_receber, Decimal('150.00'))

    def test_o_ano_tem_doze_meses_e_o_futuro_ja_esta_previsto(self):
        ano = caixa.fluxo_do_ano(self.ana, 2025)
        self.assertEqual([f.mes.month for f in ano], list(range(1, 13)))
        self.assertEqual(ano[11].a_pagar, Decimal('1200.00'))
        self.assertEqual(ano[11].a_receber, Decimal('3600.00'))

    def test_ano_sem_nada_e_zero(self):
        for fluxo in caixa.fluxo_do_ano(self.ana, 2024):
            self.assertEqual((fluxo.entradas, fluxo.saidas, fluxo.saldo_previsto),
                             (Decimal('0.00'),) * 3)

    def test_o_fluxo_de_um_nao_ve_o_caixa_do_outro(self):
        self.recebe(date(2025, 8, 12))
        caixa.pagar(self.aluguel, AGOSTO, pago_em=date(2025, 8, 31))
        agosto = caixa.fluxo_do_ano(self.bruno, 2025)[7]
        self.assertEqual((agosto.entradas, agosto.saidas, agosto.a_receber, agosto.a_pagar),
                         (Decimal('0.00'), Decimal('0.00'), Decimal('0.00'), Decimal('900.00')))


class Telas(Base):
    def setUp(self):
        self.client.force_login(self.ana)

    def em(self, rota, *args, mes='2025-08'):
        return f'{reverse(rota, args=args)}?mes={mes}'

    def test_a_faixa_de_abas_esta_em_todas_as_telas_irmas(self):
        rotas = ['financeiro', 'despesas', 'recebimentos', 'outros_ganhos',
                 'fluxo_de_caixa', 'livro_caixa']
        for rota in rotas:
            with self.subTest(rota=rota):
                resposta = self.client.get(reverse(rota))
                for irma in rotas:
                    self.assertContains(resposta, reverse(irma))

    def test_trocar_de_aba_leva_o_mes_em_foco(self):
        for rota in ['financeiro', 'despesas', 'outros_ganhos']:
            with self.subTest(rota=rota):
                resposta = self.client.get(self.em(rota))
                self.assertContains(resposta, 'Agosto de 2025')
                self.assertContains(resposta, self.em('despesas'))
                self.assertContains(resposta, self.em('outros_ganhos'))
                self.assertContains(resposta, reverse('fluxo_de_caixa') + '?ano=2025')

    def test_a_tela_separa_a_pagar_de_pago(self):
        caixa.pagar(self.aluguel, AGOSTO, pago_em=date(2025, 8, 28))
        contexto = self.client.get(self.em('despesas')).context
        self.assertEqual([o.regra for o in contexto['abertas']], [self.curso])
        self.assertEqual([o.regra for o in contexto['quitadas']], [self.aluguel])
        self.assertEqual((contexto['total_aberto'], contexto['total_quitado']),
                         (Decimal('890.00'), Decimal('1200.00')))

    def test_paguei_com_um_clique_e_desfazer(self):
        resposta = self.client.get(self.em('despesas'))
        self.assertContains(resposta, 'Em atraso')
        self.assertContains(resposta, 'Paguei')

        self.client.post(self.em('pagar_despesa', self.aluguel.pk))
        baixa = BaixaDeDespesa.objetos.do(self.ana).get()
        self.assertEqual((baixa.mes, baixa.pago_em, baixa.valor),
                         (AGOSTO, date.today(), Decimal('1200.00')))
        self.assertContains(self.client.get(self.em('despesas')), 'Desfazer')

        self.client.post(self.em('desfazer_pagamento', self.aluguel.pk))
        self.assertFalse(BaixaDeDespesa.objetos.do(self.ana).exists())

    def test_paguei_em_outra_data_com_outro_valor(self):
        url = self.em('pagar_despesa', self.aluguel.pk)
        self.assertContains(self.client.get(url), 'Aluguel da sala')
        resposta = self.client.post(url, {'pago_em': '2025-09-03', 'valor': '1.224,00'})
        self.assertRedirects(resposta, self.em('despesas'), fetch_redirect_response=False)
        baixa = BaixaDeDespesa.objetos.do(self.ana).get()
        self.assertEqual((baixa.pago_em, baixa.valor), (date(2025, 9, 3), Decimal('1224.00')))

    def test_pagamento_no_futuro_volta_com_o_erro_na_tela(self):
        resposta = self.client.post(
            self.em('pagar_despesa', self.aluguel.pk), {'pago_em': '2099-01-01'})
        self.assertTrue(resposta.context['formulario'].non_field_errors())
        self.assertFalse(BaixaDeDespesa.objetos.do(self.ana).exists())

    def test_encerrar_pela_tela(self):
        self.client.post(self.em('encerrar_despesa', self.aluguel.pk))
        self.aluguel.refresh_from_db()
        self.assertEqual(self.aluguel.fim, AGOSTO)
        self.assertEqual(self.client.get(self.em('despesas', mes='2025-09')).context['abertas'], [])

    def test_get_nao_executa_acao(self):
        self.client.get(self.em('encerrar_despesa', self.aluguel.pk))
        self.client.get(self.em('remover_despesa', self.curso.pk))
        self.aluguel.refresh_from_db()
        self.assertIsNone(self.aluguel.fim)
        self.assertTrue(Despesa.objetos.do(self.ana).filter(pk=self.curso.pk).exists())

    def test_cadastrar_ganho_pela_tela(self):
        resposta = self.client.post(reverse('novo_ganho'), {
            'descricao': 'Aula na pós', 'valor': '1.400,50', 'forma': 'transferencia',
            'vencimento': '2025-08-20', 'mensal': 'on', 'entra_no_carne_leao': 'on'})
        self.assertRedirects(resposta, self.em('outros_ganhos'), fetch_redirect_response=False)
        ganho = ReceitaExterna.objetos.do(self.ana).get(descricao='Aula na pós')
        self.assertEqual((ganho.valor, ganho.mensal, ganho.entra_no_carne_leao),
                         (Decimal('1400.50'), True, True))

    def test_recebi_com_um_clique_desfazer_e_remover(self):
        self.client.post(self.em('receber_ganho', self.palestra.pk))
        recebimento = RecebimentoExterno.objetos.do(self.ana).get()
        self.assertEqual((recebimento.mes, recebimento.recebido_em, recebimento.valor),
                         (AGOSTO, date.today(), Decimal('800.00')))
        contexto = self.client.get(self.em('outros_ganhos')).context
        self.assertEqual([o.regra for o in contexto['quitadas']], [self.palestra])
        self.assertEqual(contexto['total_aberto'], Decimal('3600.00'))

        self.client.post(self.em('desfazer_recebimento', self.palestra.pk))
        self.client.post(self.em('remover_ganho', self.palestra.pk))
        self.assertFalse(ReceitaExterna.objetos.do(self.ana).filter(pk=self.palestra.pk).exists())

    def test_o_fluxo_de_caixa_mostra_o_ano(self):
        caixa.pagar(self.aluguel, AGOSTO, pago_em=date(2025, 8, 28))
        resposta = self.client.get(reverse('fluxo_de_caixa'), {'ano': '2025'})
        self.assertEqual(resposta.context['ano'], 2025)
        self.assertEqual(len(resposta.context['meses']), 12)
        self.assertEqual(resposta.context['total']['saidas'], Decimal('1200.00'))
        self.assertContains(resposta, '1.200,00')
        self.assertContains(resposta, 'Saldo previsto')

    def test_periodo_absurdo_na_url_nao_derruba_as_telas(self):
        for rota in ['despesas', 'outros_ganhos']:
            for mes in ('9999-12', '99999999999-1', 'abc-def', '0-0', '1-1'):
                with self.subTest(rota=rota, mes=mes):
                    self.assertEqual(self.client.get(self.em(rota, mes=mes)).status_code, 200)
        for ano in ('9999', '-5', 'abc'):
            with self.subTest(ano=ano):
                resposta = self.client.get(reverse('fluxo_de_caixa'), {'ano': ano})
                self.assertEqual(resposta.context['ano'], date.today().year)

    def test_nao_vejo_a_despesa_de_outro_psicologo(self):
        self.assertNotContains(self.client.get(self.em('despesas')), 'Sala do Bruno')


class NoBanco(Base):
    def test_sql_cru_so_devolve_as_linhas_do_dono(self):
        caixa.pagar(self.aluguel, AGOSTO, pago_em=date(2025, 8, 28))
        caixa.pagar(self.do_bruno, AGOSTO, pago_em=date(2025, 8, 28))
        caixa.receber(self.palestra, AGOSTO, recebido_em=date(2025, 8, 21))
        do_bruno = ReceitaExterna.todos.create(
            psicologo=self.bruno, descricao='Aula', valor=Decimal('100.00'),
            vencimento=AGOSTO)
        caixa.receber(do_bruno, AGOSTO, recebido_em=AGOSTO)

        tabelas = ['despesa', 'baixa_de_despesa', 'receita_externa', 'recebimento_externo']
        for tabela in tabelas:
            with self.subTest(tabela=tabela), como(PAPEL_APLICACAO, self.ana):
                self.assertEqual(
                    consultar(f'SELECT DISTINCT psicologo_id FROM {tabela}'),
                    [(self.ana.pk,)])
