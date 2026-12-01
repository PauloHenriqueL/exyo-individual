"""PJ-00 — natureza fiscal da conta e portão de funcionalidade (P24, P37)."""

from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from contas.models import PerfilFiscal, RegimeFiscal
from contas.servicos import (
    MudancaDeRegimeInvalida, PerfilFiscalIncompleto, definir_regime_fiscal,
    garantir_perfil_fiscal, habilitar_emissao,
)

Psicologo = get_user_model()


class PerfilFiscalVigencia(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')

    def test_conta_sem_perfil_nao_emite_nada(self):
        """Padrão seguro: falta de perfil nega, não libera."""
        self.assertIsNone(self.ana.perfil_fiscal)
        self.assertFalse(self.ana.pode('nfse'))

    def test_conta_nasce_pf(self):
        perfil = garantir_perfil_fiscal(self.ana)
        self.assertEqual(perfil.regime, RegimeFiscal.PF)
        self.assertTrue(perfil.vigente)

    def test_garantir_e_idempotente(self):
        primeiro = garantir_perfil_fiscal(self.ana)
        segundo = garantir_perfil_fiscal(self.ana)
        self.assertEqual(primeiro.pk, segundo.pk)
        self.assertEqual(PerfilFiscal.todos.filter(psicologo=self.ana).count(), 1)

    def test_upgrade_encerra_o_anterior_em_vez_de_sobrescrever(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 1, 1))
        definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 7, 1))

        perfis = list(PerfilFiscal.todos.filter(psicologo=self.ana).order_by('vigencia_inicio'))
        self.assertEqual(len(perfis), 2, 'o upgrade abre um perfil novo, não faz UPDATE')

        pf, pj = perfis
        self.assertEqual(pf.regime, RegimeFiscal.PF)
        self.assertEqual(
            pf.vigencia_fim, date(2026, 6, 30),
            'o perfil antigo encerra na véspera: o dia da virada é do novo')
        self.assertEqual(pj.regime, RegimeFiscal.PJ)
        self.assertIsNone(pj.vigencia_fim)

    def test_o_passado_continua_lido_com_o_regime_da_epoca(self):
        """O caso da F8: PF no primeiro semestre, PJ no segundo, mesmo ano."""
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 1, 1))
        definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 7, 1))

        self.assertEqual(self.ana.perfil_fiscal_em(date(2026, 3, 15)).regime, RegimeFiscal.PF)
        self.assertEqual(self.ana.perfil_fiscal_em(date(2026, 6, 30)).regime, RegimeFiscal.PF)
        self.assertEqual(self.ana.perfil_fiscal_em(date(2026, 7, 1)).regime, RegimeFiscal.PJ)
        self.assertEqual(self.ana.perfil_fiscal_em(date(2026, 11, 20)).regime, RegimeFiscal.PJ)

    def test_antes_do_primeiro_perfil_nao_ha_regime(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 1, 1))
        self.assertIsNone(self.ana.perfil_fiscal_em(date(2025, 12, 31)))

    def test_definir_o_mesmo_regime_nao_abre_perfil_novo(self):
        primeiro = definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 1, 1))
        segundo = definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 5, 1))
        self.assertEqual(primeiro.pk, segundo.pk)
        self.assertEqual(PerfilFiscal.todos.filter(psicologo=self.ana).count(), 1)

    def test_mudanca_retroativa_que_atravessa_perfil_existente_e_recusada(self):
        """Ambígua: substituir o perfil de julho ou preencher o buraco antes?

        Adivinhar escreveria histórico fiscal errado sem ninguém notar.
        """
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 7, 1))
        with self.assertRaises(MudancaDeRegimeInvalida):
            definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 3, 1))

    def test_mudar_no_mesmo_dia_em_que_o_perfil_comecou_e_correcao(self):
        """Cria a conta e marca PJ no mesmo dia: caso comum, não pode falhar.

        O perfil PF nasceria e morreria sem cobrir data nenhuma — não é
        transição de regime, é correção de cadastro.
        """
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 9, 5))
        definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 9, 5))

        perfis = list(PerfilFiscal.todos.filter(psicologo=self.ana))
        self.assertEqual(len(perfis), 1, 'período de duração zero não deve sobrar')
        self.assertEqual(perfis[0].regime, RegimeFiscal.PJ)
        self.assertEqual(perfis[0].vigencia_inicio, date(2026, 9, 5))

    def test_periodos_sobrepostos_sao_recusados(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 1, 1))
        intruso = PerfilFiscal(
            psicologo=self.ana, regime=RegimeFiscal.PJ,
            vigencia_inicio=date(2026, 3, 1), vigencia_fim=date(2026, 4, 1),
        )
        with self.assertRaises(ValidationError):
            intruso.full_clean()

    def test_fim_antes_do_inicio_e_recusado(self):
        perfil = PerfilFiscal(
            psicologo=self.ana, regime=RegimeFiscal.PF,
            vigencia_inicio=date(2026, 5, 1), vigencia_fim=date(2026, 4, 1),
        )
        with self.assertRaises(ValidationError):
            perfil.full_clean()

    def test_perfil_de_um_nao_conflita_com_o_de_outro(self):
        bia = Psicologo.objects.create_user(
            email='bia@exemplo.com', password='x', nome_completo='Bia Lima')
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 1, 1))
        definir_regime_fiscal(bia, RegimeFiscal.PJ, date(2026, 1, 1))
        self.assertEqual(self.ana.perfil_fiscal.regime, RegimeFiscal.PF)
        self.assertEqual(bia.perfil_fiscal.regime, RegimeFiscal.PJ)


def _habilitar_pj(psicologo, quando=None):
    """PJ com cadastro completo e emissão liberada (PJ-01)."""
    from decimal import Decimal
    perfil = definir_regime_fiscal(psicologo, RegimeFiscal.PJ, quando)
    perfil.cnpj = '12.345.678/0001-90'
    perfil.razao_social = 'Consultório ME'
    perfil.inscricao_municipal = '123456'
    perfil.municipio = 'Belo Horizonte'
    perfil.codigo_servico = '041601'
    perfil.aliquota_iss = Decimal('3.00')
    perfil.save()
    return habilitar_emissao(perfil)


class PortaoDeFuncionalidade(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')

    def test_pf_nao_emite_nfse(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PF)
        self.assertFalse(self.ana.pode('nfse'))

    def test_pj_sem_habilitacao_ainda_nao_emite(self):
        """Ser PJ não basta: falta inscrição municipal, código e alíquota (F6)."""
        definir_regime_fiscal(self.ana, RegimeFiscal.PJ)
        self.assertFalse(self.ana.pode('nfse'))

    def test_pj_habilitada_emite_nfse(self):
        _habilitar_pj(self.ana)
        self.assertTrue(self.ana.pode('nfse'))

    def test_habilitar_sem_dados_diz_o_que_falta(self):
        perfil = definir_regime_fiscal(self.ana, RegimeFiscal.PJ)
        with self.assertRaises(PerfilFiscalIncompleto) as contexto:
            habilitar_emissao(perfil)
        self.assertIn('CNPJ', str(contexto.exception))

    def test_upgrade_com_habilitacao_libera(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PF)
        self.assertFalse(self.ana.pode('nfse'))
        _habilitar_pj(self.ana)
        self.assertTrue(self.ana.pode('nfse'))

    def test_chave_desconhecida_estoura(self):
        """Erro alto, não `False` silencioso: senão vira 'sumiu o botão'."""
        with self.assertRaises(ValueError):
            self.ana.pode('nfse_typo')

    def test_consumir_respeita_o_portao(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PF)
        self.assertFalse(self.ana.consumir('nfse', 1))
        _habilitar_pj(self.ana)
        self.assertTrue(self.ana.consumir('nfse', 5))
