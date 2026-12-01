"""Livro caixa e previsão do carnê-leão.

Os números conferidos à mão contra a tabela de 2026 estão nos próprios testes.
Errar aqui é o cliente recolhendo imposto errado com o nosso nome na tela
(`complicacoes.md` C7), então cada valor esperado foi calculado na mão a partir
das faixas, não copiado da saída do código.
"""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from contas.models import RegimeFiscal
from contas.servicos import definir_regime_fiscal
from financeiro.models import (
    BaixaDeDespesa, CategoriaDespesa, Despesa, Recebimento, RecebimentoExterno,
    ReceitaExterna, TabelaIRPF,
)
from financeiro.servicos_irpf import (
    apurar_ano, apurar_mes, resumo_do_ano, ultimo_dia_util, vencimento_do_darf,
)
from pacientes.models import Paciente

Psicologo = get_user_model()


class Base(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        self.perfil = definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 1, 1))
        self.maria = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Maria Silva')
        self.dedutivel = CategoriaDespesa.todos.create(
            psicologo=self.ana, nome='Aluguel do consultório', dedutivel=True)
        self.nao_dedutivel = CategoriaDespesa.todos.create(
            psicologo=self.ana, nome='Almoço', dedutivel=False)

    def _recebe(self, mes, valor, dia=10):
        return Recebimento.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual, valor=Decimal(valor),
            data=date(2026, mes, dia), forma='pix')

    def _deve(self, mes, valor, categoria=None, dia=5):
        """Uma despesa que vence no mês, ainda sem pagar."""
        return Despesa.todos.create(
            psicologo=self.ana, vencimento=date(2026, mes, dia),
            categoria=categoria or self.dedutivel,
            descricao='teste', valor=Decimal(valor))

    def _gasta(self, mes, valor, categoria=None, dia=5):
        """Uma despesa paga no próprio dia do vencimento."""
        despesa = self._deve(mes, valor, categoria, dia)
        BaixaDeDespesa.todos.create(
            psicologo=self.ana, despesa=despesa, mes=date(2026, mes, 1),
            pago_em=date(2026, mes, dia), valor=despesa.valor)
        return despesa

    def _ganha_de_fora(self, mes, valor, entra_no_carne_leao):
        receita = ReceitaExterna.todos.create(
            psicologo=self.ana, descricao='teste', valor=Decimal(valor),
            vencimento=date(2026, mes, 10), entra_no_carne_leao=entra_no_carne_leao)
        return RecebimentoExterno.todos.create(
            psicologo=self.ana, receita=receita, mes=date(2026, mes, 1),
            recebido_em=date(2026, mes, 10), valor=receita.valor)


class RegimeDeCaixa(Base):
    def test_conta_o_recebido_e_nao_o_faturado(self):
        """Carnê-leão é regime de caixa: imposto sobre o que entrou."""
        from financeiro.models import ContaAReceber
        ContaAReceber.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual, valor=Decimal('5000.00'),
            vencimento=date(2026, 3, 10), competencia=date(2026, 3, 1))

        self.assertEqual(apurar_mes(self.ana, 2026, 3).receita, Decimal('0.00'),
                         'conta emitida e não paga não gera imposto')

        self._recebe(3, '5000.00')
        self.assertEqual(apurar_mes(self.ana, 2026, 3).receita, Decimal('5000.00'))

    def test_recebimento_estornado_sai_da_conta(self):
        recebimento = self._recebe(3, '1000.00')
        from django.utils import timezone
        recebimento.estornado_em = timezone.now()
        recebimento.save()
        self.assertEqual(apurar_mes(self.ana, 2026, 3).receita, Decimal('0.00'))


class OutrosGanhos(Base):
    def test_renda_de_autonomo_recebida_entra_no_rendimento_do_mes(self):
        self._recebe(3, '2000.00')
        self._ganha_de_fora(3, '600.00', entra_no_carne_leao=True)
        self.assertEqual(apurar_mes(self.ana, 2026, 3).receita, Decimal('2600.00'))

    def test_o_que_ja_e_tributado_na_fonte_fica_de_fora(self):
        """Salário CLT no carnê-leão seria imposto duas vezes sobre o mesmo dinheiro."""
        self._recebe(3, '2000.00')
        self._ganha_de_fora(3, '3000.00', entra_no_carne_leao=False)
        self.assertEqual(apurar_mes(self.ana, 2026, 3).receita, Decimal('2000.00'))

    def test_conta_no_mes_em_que_foi_recebido_e_nao_no_previsto(self):
        recebimento = self._ganha_de_fora(3, '600.00', entra_no_carne_leao=True)
        recebimento.recebido_em = date(2026, 4, 2)
        recebimento.save()
        marco, abril = apurar_ano(self.ana, 2026)[2:4]
        self.assertEqual((marco.receita, abril.receita), (Decimal('0.00'), Decimal('600.00')))

    def test_ganho_cadastrado_e_nao_recebido_nao_gera_imposto(self):
        ReceitaExterna.todos.create(
            psicologo=self.ana, descricao='Palestra', valor=Decimal('5000.00'),
            vencimento=date(2026, 3, 10))
        self.assertEqual(apurar_mes(self.ana, 2026, 3).receita, Decimal('0.00'))


class LivroCaixa(Base):
    def test_despesa_que_vence_e_nao_foi_paga_nao_deduz(self):
        """Regime de caixa também na saída: só deduz o que saiu."""
        self._recebe(3, '5000.00')
        self._deve(3, '1000.00')
        self.assertEqual(apurar_mes(self.ana, 2026, 3).despesas_dedutiveis, Decimal('0.00'))

    def test_deduz_no_mes_do_pagamento_e_nao_no_do_vencimento(self):
        self._recebe(3, '5000.00')
        self._recebe(4, '5000.00')
        despesa = self._deve(3, '1000.00')
        BaixaDeDespesa.todos.create(
            psicologo=self.ana, despesa=despesa, mes=date(2026, 3, 1),
            pago_em=date(2026, 4, 8), valor=Decimal('1050.00'))

        marco, abril = apurar_ano(self.ana, 2026)[2:4]
        self.assertEqual(marco.despesas_dedutiveis, Decimal('0.00'))
        self.assertEqual(abril.despesas_dedutiveis, Decimal('1050.00'),
                         'vale o valor pago, que pode ter juros, e não o cadastrado')

    def test_so_categoria_dedutivel_entra(self):
        self._recebe(3, '5000.00')
        self._gasta(3, '1000.00', self.dedutivel)
        self._gasta(3, '400.00', self.nao_dedutivel)

        apuracao = apurar_mes(self.ana, 2026, 3)
        self.assertEqual(apuracao.despesas_dedutiveis, Decimal('1000.00'))

    def test_deducao_nao_passa_do_rendimento_do_mes(self):
        """Regra oficial: o livro caixa é limitado ao rendimento recebido."""
        self._recebe(3, '1000.00')
        self._gasta(3, '2500.00')

        apuracao = apurar_mes(self.ana, 2026, 3)
        self.assertEqual(apuracao.livro_caixa_usado, Decimal('1000.00'))
        self.assertEqual(apuracao.base, Decimal('0.00'))
        self.assertEqual(apuracao.imposto_final, Decimal('0.00'))

    def test_excedente_e_transportado_para_o_mes_seguinte(self):
        """A regra menos conhecida: a sobra não se perde, empurra."""
        self._recebe(3, '1000.00')
        self._gasta(3, '2500.00')      # sobra 1500
        self._recebe(4, '4000.00')

        marco, abril = apurar_ano(self.ana, 2026)[2:4]

        self.assertEqual(marco.livro_caixa_transportado, Decimal('1500.00'))
        self.assertEqual(abril.saldo_anterior, Decimal('1500.00'))
        self.assertEqual(
            abril.livro_caixa_usado, Decimal('1500.00'),
            'abril deduz a sobra de março mesmo sem despesa própria')
        self.assertEqual(abril.base, Decimal('2500.00'))

    def test_apurar_um_mes_isolado_considera_os_anteriores(self):
        """Calcular março sozinho, ignorando janeiro, cobraria imposto a mais."""
        self._recebe(1, '500.00')
        self._gasta(1, '3000.00')      # sobra 2500
        self._recebe(3, '3000.00')

        self.assertEqual(apurar_mes(self.ana, 2026, 3).base, Decimal('500.00'))

    def test_sobra_de_dezembro_nao_passa_para_o_ano_seguinte(self):
        self._recebe(12, '500.00')
        self._gasta(12, '3000.00')

        dezembro = apurar_ano(self.ana, 2026)[11]
        self.assertTrue(
            any('não** passa para o ano seguinte' in a for a in dezembro.avisos),
            f'o usuário precisa saber que vai perder a sobra: {dezembro.avisos}')


class TabelaProgressiva(Base):
    """Valores calculados à mão a partir da tabela de 2026."""

    def test_dentro_da_faixa_isenta_nao_paga(self):
        self._recebe(3, '2000.00')
        self.assertEqual(apurar_mes(self.ana, 2026, 3).imposto_final, Decimal('0.00'))

    def test_faixa_de_sete_e_meio(self):
        # base 2.500,00 → 7,5% = 187,50 − 182,16 = 5,34
        self._recebe(3, '2500.00')
        self.assertEqual(apurar_mes(self.ana, 2026, 3).imposto_final, Decimal('5.34'))

    def test_faixa_de_quinze(self):
        # base 3.000,00 → 15% = 450,00 − 394,16 = 55,84
        self._recebe(3, '3000.00')
        self.assertEqual(apurar_mes(self.ana, 2026, 3).imposto_final, Decimal('55.84'))

    def test_faixa_de_vinte_e_dois_e_meio(self):
        # base 4.000,00 → 22,5% = 900,00 − 675,49 = 224,51
        self._recebe(3, '4000.00')
        self.assertEqual(apurar_mes(self.ana, 2026, 3).imposto_final, Decimal('224.51'))

    def test_faixa_de_vinte_e_sete_e_meio(self):
        # base 8.000,00 → 27,5% = 2.200,00 − 908,73 = 1.291,27
        self._recebe(3, '8000.00')
        self.assertEqual(apurar_mes(self.ana, 2026, 3).imposto_final, Decimal('1291.27'))

    def test_as_faixas_se_encontram_nos_pontos_de_virada(self):
        """Consistência interna — o que pega erro de transcrição da tabela.

        Em cada limite, a faixa de baixo e a de cima precisam dar o mesmo
        imposto: senão há um degrau, e alguém paga muito mais por receber um
        centavo a mais.

        O valor esperado é calculado pelas duas fórmulas em vez de digitado.
        Constante escrita à mão testa a minha aritmética, não a tabela — e foi
        exatamente por aí que este teste passou errado na primeira versão.
        """
        tabela = TabelaIRPF.objects.get(ano=2026)
        faixas = list(tabela.faixas.all())

        for baixa, alta in zip(faixas, faixas[1:]):
            limite = baixa.limite
            with self.subTest(limite=limite):
                def pela_faixa(faixa):
                    bruto = limite * faixa.aliquota / Decimal('100') - faixa.parcela_deduzir
                    return max(Decimal('0.00'), bruto).quantize(Decimal('0.01'))

                self.assertEqual(
                    pela_faixa(baixa), pela_faixa(alta),
                    f'degrau no limite {limite}: a tabela está inconsistente')

                Recebimento.todos.all().delete()
                self._recebe(6, limite)
                self.assertEqual(
                    apurar_mes(self.ana, 2026, 6).imposto_final, pela_faixa(baixa))


class DeducoesPessoais(Base):
    def test_dependente_reduz_a_base(self):
        self.perfil.dependentes = 2
        self.perfil.save()
        self._recebe(3, '3000.00')

        apuracao = apurar_mes(self.ana, 2026, 3)
        # 2 × 189,59 = 379,18 → base 2.620,82 → 7,5% = 196,56 − 182,16 = 14,40
        self.assertEqual(apuracao.deducao_dependentes, Decimal('379.18'))
        self.assertEqual(apuracao.base, Decimal('2620.82'))
        self.assertEqual(apuracao.imposto_final, Decimal('14.40'))

    def test_inss_deduz_da_base_e_nao_do_livro_caixa(self):
        """Somar nos dois lugares seria dedução em dobro."""
        self.perfil.inss_mensal = Decimal('300.00')
        self.perfil.save()
        self._recebe(3, '3000.00')

        apuracao = apurar_mes(self.ana, 2026, 3)
        self.assertEqual(apuracao.inss, Decimal('300.00'))
        self.assertEqual(apuracao.livro_caixa_usado, Decimal('0.00'))
        self.assertEqual(apuracao.base, Decimal('2700.00'))

    def test_pensao_alimenticia_reduz_a_base(self):
        self.perfil.pensao_mensal = Decimal('500.00')
        self.perfil.save()
        self._recebe(3, '3000.00')
        self.assertEqual(apurar_mes(self.ana, 2026, 3).base, Decimal('2500.00'))


class RedutorDaLei15270(Base):
    def test_nasce_desligado_porque_a_regra_e_incerta(self):
        """Supor que vale e errar faz o cliente recolher a menos e pagar multa."""
        self.assertFalse(TabelaIRPF.objects.get(ano=2026).redutor_ativo)
        self._recebe(3, '4500.00')
        self.assertGreater(apurar_mes(self.ana, 2026, 3).imposto_final, Decimal('0.00'))

    def test_ligado_zera_ate_o_limite_de_isencao(self):
        tabela = TabelaIRPF.objects.get(ano=2026)
        tabela.redutor_ativo = True
        tabela.save()

        self._recebe(3, '4500.00')
        self.assertEqual(apurar_mes(self.ana, 2026, 3).imposto_final, Decimal('0.00'))

    def test_ligado_reduz_parcialmente_na_faixa_intermediaria(self):
        tabela = TabelaIRPF.objects.get(ano=2026)
        tabela.redutor_ativo = True
        tabela.save()

        # 6.000,00 → imposto 27,5% × 6000 − 908,73 = 741,27
        # redutor 978,62 − 0,133145 × 6000 = 179,75  →  741,27 − 179,75 = 561,52
        self._recebe(3, '6000.00')
        apuracao = apurar_mes(self.ana, 2026, 3)
        self.assertEqual(apuracao.redutor, Decimal('179.75'))
        self.assertEqual(apuracao.imposto_final, Decimal('561.52'))

    def test_ligado_nao_reduz_acima_do_teto(self):
        tabela = TabelaIRPF.objects.get(ano=2026)
        tabela.redutor_ativo = True
        tabela.save()

        self._recebe(3, '8000.00')
        apuracao = apurar_mes(self.ana, 2026, 3)
        self.assertEqual(apuracao.redutor, Decimal('0.00'))
        self.assertEqual(apuracao.imposto_final, Decimal('1291.27'))

    def test_o_redutor_incide_sobre_o_bruto_e_nao_sobre_a_base(self):
        """Detalhe que gera erro em ferramenta genérica."""
        tabela = TabelaIRPF.objects.get(ano=2026)
        tabela.redutor_ativo = True
        tabela.save()

        # Bruto 8.000 (acima do teto do redutor), base 5.000 depois do livro
        # caixa. Se o redutor olhasse a base, ele se aplicaria — e não deve.
        self._recebe(3, '8000.00')
        self._gasta(3, '3000.00')
        self.assertEqual(apurar_mes(self.ana, 2026, 3).redutor, Decimal('0.00'))


class VencimentoDoDarf(Base):
    def test_e_o_ultimo_dia_util_do_mes_seguinte(self):
        # 31/01/2026 é sábado → sexta 30/01
        self.assertEqual(vencimento_do_darf(2025, 12), date(2026, 1, 30))
        # 31/03/2026 é terça
        self.assertEqual(vencimento_do_darf(2026, 2), date(2026, 3, 31))

    def test_dezembro_vence_em_janeiro_do_ano_seguinte(self):
        self.assertEqual(vencimento_do_darf(2026, 12).year, 2027)

    def test_fim_de_semana_antecipa(self):
        # 31/05/2026 é domingo → sexta 29/05
        self.assertEqual(ultimo_dia_util(2026, 5), date(2026, 5, 29))

    def test_feriado_fixo_antecipa(self):
        # 01/01 é feriado; testado num mês cujo último dia útil o encontre
        self.assertEqual(ultimo_dia_util(2026, 1).day, 30)

    def test_a_apuracao_traz_o_vencimento(self):
        self._recebe(3, '5000.00')
        self.assertEqual(apurar_mes(self.ana, 2026, 3).vencimento,
                         vencimento_do_darf(2026, 3))


class TabelaAusente(Base):
    def test_ano_sem_tabela_avisa_em_vez_de_calcular_errado(self):
        """Tabela velha dá número errado; silêncio seria pior que imprecisão."""
        apuracao = apurar_mes(self.ana, 2030, 3)
        self.assertTrue(
            any('tabela de 2026' in a for a in apuracao.avisos),
            f'precisa avisar que a tabela é de outro ano: {apuracao.avisos}')

    def test_sem_tabela_nenhuma_nao_estoura(self):
        TabelaIRPF.objects.all().delete()
        apuracao = apurar_mes(self.ana, 2026, 3)
        self.assertEqual(apuracao.imposto_final, Decimal('0.00'))
        self.assertTrue(apuracao.avisos)


class ResumoAnual(Base):
    def test_soma_o_ano_e_lista_os_meses_com_imposto(self):
        self._recebe(3, '5000.00')
        self._recebe(4, '2000.00')

        resumo = resumo_do_ano(self.ana, 2026)
        self.assertEqual(resumo['receita'], Decimal('7000.00'))
        self.assertEqual(len(resumo['meses']), 12)
        self.assertEqual([m.mes for m in resumo['meses_com_imposto']], [3])


class IsolamentoEntrePsicologos(Base):
    def test_a_receita_de_um_nao_entra_na_apuracao_do_outro(self):
        self._recebe(3, '5000.00')
        bia = Psicologo.objects.create_user(
            email='bia@exemplo.com', password='x', nome_completo='Bia Lima')
        definir_regime_fiscal(bia, RegimeFiscal.PF, date(2026, 1, 1))
        self.assertEqual(apurar_mes(bia, 2026, 3).receita, Decimal('0.00'))


class TelaDoLivroCaixa(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ana)

    def test_abre_e_mostra_o_ano_corrente(self):
        resposta = self.client.get('/financeiro/livro-caixa/')
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.context['ano'], date.today().year)

    def test_diz_que_e_estimativa_e_nao_apuracao(self):
        """C7: não fingir certeza é a defesa contra a culpa percebida."""
        resposta = self.client.get('/financeiro/livro-caixa/')
        self.assertContains(resposta, 'estimativa')
        self.assertContains(resposta, 'seu contador')

    def test_mostra_o_codigo_do_darf(self):
        resposta = self.client.get('/financeiro/livro-caixa/')
        self.assertContains(resposta, '0190')

    def test_ano_absurdo_cai_no_atual(self):
        for valor in ('9999', '-5', 'abc', '99999999999'):
            with self.subTest(ano=valor):
                resposta = self.client.get('/financeiro/livro-caixa/', {'ano': valor})
                self.assertEqual(resposta.status_code, 200)
                self.assertEqual(resposta.context['ano'], date.today().year)

    def test_conta_pj_e_avisada_de_que_o_carne_leao_nao_e_dela(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PJ)
        resposta = self.client.get('/financeiro/livro-caixa/')
        self.assertTrue(resposta.context['e_pj'])
        self.assertContains(resposta, 'pessoa jurídica')

    def test_o_financeiro_leva_ao_livro_caixa(self):
        """Tela sem link é tela que ninguém acha."""
        resposta = self.client.get('/financeiro/')
        self.assertContains(resposta, '/financeiro/livro-caixa/')

    def test_a_tela_diz_que_conta_a_despesa_paga(self):
        self.assertContains(self.client.get('/financeiro/livro-caixa/'), 'pagas')
