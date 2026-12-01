"""O histórico de troca de regime (ADR-100), contado pelos perfis fiscais.

Não há tabela de mudança: a sequência de `PerfilFiscal`, por vigência, é o
histórico. A tela de Configurações lista e troca; o perfil encerrado é passado.
"""

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from contas.models import PerfilFiscal, PerfilFiscalEncerrado, RegimeFiscal
from contas.servicos import definir_regime_fiscal
from core.datas import hoje

Psicologo = get_user_model()


class TrocaDeRegime(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 1, 1))
        self.client.force_login(self.ana)

    def trocar(self, regime='PJ', a_partir_de=None):
        return self.client.post(reverse('trocar_regime'), {
            'regime': regime, 'a_partir_de': (a_partir_de or hoje()).isoformat()}, follow=True)

    def perfis(self):
        return list(PerfilFiscal.todos.filter(psicologo=self.ana).order_by('vigencia_inicio'))

    def test_a_tela_lista_os_perfis_por_vigencia(self):
        self.trocar()
        resposta = self.client.get(reverse('configuracao'))
        self.assertEqual([p.regime for p in resposta.context['perfis_fiscais']], ['PJ', 'PF'])
        self.assertContains(resposta, 'de 01/01/2026')
        self.assertContains(resposta, 'Encerrado')
        self.assertContains(resposta, 'Em vigor')

    def test_a_troca_encerra_o_anterior_na_vespera_e_o_passado_continua_como_era(self):
        amanha = hoje() + timedelta(days=1)
        resposta = self.trocar(a_partir_de=amanha)
        self.assertContains(resposta, 'você atende como pessoa jurídica')
        pf, pj = self.perfis()
        self.assertEqual((pf.regime, pf.vigencia_fim), ('PF', hoje()))
        self.assertEqual((pj.regime, pj.vigencia_inicio, pj.vigencia_fim), ('PJ', amanha, None))
        self.assertEqual(self.ana.perfil_fiscal_em(hoje()).regime, 'PF')
        self.assertEqual(self.ana.perfil_fiscal_em(date(2026, 3, 1)).regime, 'PF')
        self.assertEqual(self.ana.perfil_fiscal_em(amanha).regime, 'PJ')

    def test_a_troca_volta_para_a_aba_do_regime(self):
        resposta = self.client.post(reverse('trocar_regime'), {
            'regime': 'PJ', 'a_partir_de': hoje().isoformat()})
        self.assertRedirects(resposta, reverse('configuracao') + '#regime',
                             fetch_redirect_response=False)

    def test_a_troca_nao_vale_para_tras(self):
        resposta = self.trocar(a_partir_de=hoje() - timedelta(days=1))
        self.assertContains(resposta, 'vale de hoje em diante')
        self.assertEqual(len(self.perfis()), 1)

    def test_sem_escolher_o_regime_nada_muda(self):
        self.client.post(reverse('trocar_regime'), {'a_partir_de': hoje().isoformat()})
        self.assertEqual(len(self.perfis()), 1)

    def test_escolher_o_regime_que_ja_vale_nao_abre_perfil_novo(self):
        self.trocar(regime='PF')
        self.assertEqual(len(self.perfis()), 1)

    def test_troca_que_atravessa_outra_ja_marcada_e_recusada_com_mensagem(self):
        self.trocar(a_partir_de=hoje() + timedelta(days=30))
        resposta = self.trocar(regime='PJ', a_partir_de=hoje() + timedelta(days=10))
        self.assertContains(resposta, 'Já existe um perfil')
        self.assertEqual(len(self.perfis()), 2)

    def test_conta_sem_regime_registrado_define_o_primeiro(self):
        PerfilFiscal.todos.filter(psicologo=self.ana).delete()
        self.assertContains(self.client.get(reverse('configuracao')),
                            'Nenhum regime registrado')
        self.trocar(regime='PF')
        [perfil] = self.perfis()
        self.assertEqual((perfil.regime, perfil.vigencia_inicio), ('PF', hoje()))

    def test_trocar_so_por_post(self):
        self.assertEqual(self.client.get(reverse('trocar_regime')).status_code, 405)

    def test_o_historico_de_um_nao_aparece_para_outro(self):
        self.trocar()
        bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        self.client.force_login(bruno)
        resposta = self.client.get(reverse('configuracao'))
        self.assertEqual(list(resposta.context['perfis_fiscais']), [])
        self.assertIsNone(bruno.perfil_fiscal)


class PerfilEncerrado(TestCase):
    """Perfil com `vigencia_fim` é histórico: regime e vigência não mudam, e ele não se apaga."""

    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 1, 1))
        self.vigente = definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 7, 1))
        self.encerrado = PerfilFiscal.todos.get(psicologo=self.ana, regime=RegimeFiscal.PF)

    def test_regime_e_vigencia_do_encerrado_nao_se_editam(self):
        mudancas = {'regime': RegimeFiscal.PJ, 'vigencia_inicio': date(2026, 2, 1),
                    'vigencia_fim': None}
        for campo, valor in mudancas.items():
            with self.subTest(campo=campo):
                perfil = PerfilFiscal.todos.get(pk=self.encerrado.pk)
                setattr(perfil, campo, valor)
                with self.assertRaises(PerfilFiscalEncerrado):
                    perfil.save()
                with self.assertRaises(PerfilFiscalEncerrado):
                    perfil.save(update_fields=[campo])
                # No formulário (admin) a recusa chega como erro de validação.
                with self.assertRaisesMessage(ValidationError, 'encerrado é histórico'):
                    perfil.full_clean()
        self.encerrado.refresh_from_db()
        self.assertEqual(
            (self.encerrado.regime, self.encerrado.vigencia_inicio, self.encerrado.vigencia_fim),
            ('PF', date(2026, 1, 1), date(2026, 6, 30)))

    def test_o_encerrado_nao_se_apaga(self):
        with self.assertRaises(PerfilFiscalEncerrado):
            self.encerrado.delete()
        self.assertTrue(PerfilFiscal.todos.filter(pk=self.encerrado.pk).exists())

    def test_os_dados_fiscais_do_encerrado_continuam_editaveis(self):
        """Corrigir um dado digitado errado não muda sob que regime o período foi apurado."""
        self.encerrado.dependentes = 2
        self.encerrado.save()
        self.encerrado.refresh_from_db()
        self.assertEqual(self.encerrado.dependentes, 2)

    def test_o_vigente_continua_podendo_ser_encerrado_e_corrigido(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 10, 1))
        self.vigente.refresh_from_db()
        self.assertEqual(self.vigente.vigencia_fim, date(2026, 9, 30))

    def test_perfil_que_comecou_no_dia_da_troca_ainda_pode_ser_substituido(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 7, 1))
        regimes = PerfilFiscal.todos.filter(psicologo=self.ana).values_list('regime', flat=True)
        self.assertEqual(list(regimes), ['PF', 'PF'])

    def test_apagar_a_conta_leva_os_perfis_junto(self):
        """A recusa é do model, não do banco: o descarte da conta apaga em cascata."""
        self.ana.delete()
        self.assertFalse(PerfilFiscal.todos.exists())
