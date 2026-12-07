"""As duas telas de adesão: a do psicólogo, em Configurações, e a de cada paciente."""

from datetime import date, time

from django.test import TestCase, override_settings
from django.urls import reverse

from auditoria.api import historico_de

from .base import criar_paciente, criar_psicologo


class LembretesDoPsicologo(TestCase):
    def setUp(self):
        self.ana = criar_psicologo(whatsapp_ligado=False)
        self.client.force_login(self.ana)
        self.rota = reverse('configurar_whatsapp')

    def test_exige_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.rota).status_code, 302)

    def test_conta_nova_nasce_com_tudo_ligado(self):
        from django.contrib.auth import get_user_model
        nova = get_user_model().objects.create_user(
            email='nova@exemplo.com', password='x', nome_completo='Nova Conta')
        self.client.force_login(nova)
        resposta = self.client.get(self.rota)
        self.assertContains(resposta, 'Lembretes por WhatsApp')
        for opcao in ('whatsapp_ligado', 'whatsapp_confirmacoes',
                      'whatsapp_agenda_manha', 'whatsapp_pendencias_semana'):
            with self.subTest(opcao=opcao):
                self.assertTrue(getattr(nova, opcao))
                self.assertTrue(resposta.context['formulario'][opcao].value())

    def test_salva_o_interruptor_e_cada_aviso_com_o_seu_horario(self):
        resposta = self.client.post(self.rota, {
            'whatsapp_ligado': 'on', 'whatsapp_confirmacoes': 'on',
            'whatsapp_agenda_manha': 'on', 'whatsapp_agenda_manha_hora': '07:30',
            'whatsapp_pendencias_dia': '2', 'whatsapp_pendencias_hora': '08:15'})
        self.assertRedirects(resposta, self.rota)

        self.ana.refresh_from_db()
        self.assertTrue(self.ana.whatsapp_ligado)
        self.assertTrue(self.ana.whatsapp_confirmacoes)
        self.assertTrue(self.ana.whatsapp_agenda_manha)
        self.assertFalse(self.ana.whatsapp_pendencias_semana)
        self.assertEqual(self.ana.whatsapp_agenda_manha_hora, time(7, 30))
        self.assertEqual(self.ana.whatsapp_pendencias_dia, 2)
        self.assertEqual(self.ana.whatsapp_pendencias_hora, time(8, 15))

    def test_horario_invalido_volta_com_erro_e_nao_grava(self):
        resposta = self.client.post(self.rota, {
            'whatsapp_ligado': 'on', 'whatsapp_agenda_manha_hora': '25:00',
            'whatsapp_pendencias_dia': '0', 'whatsapp_pendencias_hora': '08:00'})
        self.assertEqual(resposta.status_code, 200)
        self.assertTrue(resposta.context['formulario'].errors['whatsapp_agenda_manha_hora'])
        self.ana.refresh_from_db()
        self.assertFalse(self.ana.whatsapp_ligado)

    def test_a_tela_diz_que_os_envios_estao_em_modo_simulado(self):
        self.assertContains(self.client.get(self.rota), 'Envios em modo simulado')

    @override_settings(WHATSAPP_SIMULADO=False)
    def test_com_o_envio_ligado_o_aviso_some(self):
        self.assertNotContains(self.client.get(self.rota), 'modo simulado')

    def test_sem_telefone_avisa_que_nao_ha_para_onde_enviar(self):
        self.assertNotContains(self.client.get(self.rota), 'não tem telefone cadastrado')
        self.ana.telefone = ''
        self.ana.save()
        self.assertContains(self.client.get(self.rota), 'não tem telefone cadastrado')

    def test_configuracoes_tem_a_aba_whatsapp(self):
        self.assertContains(
            self.client.get(reverse('configuracao')), f'href="{self.rota}">WhatsApp</a>')


class LembretesDoPaciente(TestCase):
    def setUp(self):
        self.ana = criar_psicologo()
        self.maria = criar_paciente(self.ana, 'Maria Lima', consentiu=False)
        self.client.force_login(self.ana)
        self.rota = reverse('whatsapp_do_paciente', args=[self.maria.pk])

    def _salvar(self, **dados):
        resposta = self.client.post(self.rota, {'whatsapp_antecedencia_horas': '24', **dados})
        self.maria.refresh_from_db()
        return resposta

    def _adesao(self):
        return (self.maria.whatsapp_consentimento_em is not None,
                self.maria.whatsapp_lembrete_sessao, self.maria.whatsapp_aviso_pagamento)

    def test_exige_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.rota).status_code, 302)

    def test_com_consentimento_liga_e_grava_a_data(self):
        resposta = self._salvar(consentimento='on', whatsapp_lembrete_sessao='on',
                                whatsapp_antecedencia_horas='12')
        self.assertRedirects(resposta, self.rota)
        self.assertEqual(self._adesao(), (True, True, False))
        self.assertEqual(self.maria.whatsapp_consentimento_em, date.today())
        self.assertEqual(self.maria.whatsapp_antecedencia_horas, 12)

    def test_as_tres_chaves_sao_independentes(self):
        """Do uso real: consentimento e aviso de pagamento ligados não ligam o
        lembrete de sessão, e consentir sozinho não liga nada."""
        self._salvar(consentimento='on')
        self.assertEqual(self._adesao(), (True, False, False))
        self._salvar(consentimento='on', whatsapp_aviso_pagamento='on')
        self.assertEqual(self._adesao(), (True, False, True))
        self._salvar(consentimento='on', whatsapp_lembrete_sessao='on')
        self.assertEqual(self._adesao(), (True, True, False))

    def test_retirar_o_consentimento_apaga_a_data_e_e_ela_que_segura_o_envio(self):
        self._salvar(consentimento='on', whatsapp_lembrete_sessao='on',
                     whatsapp_aviso_pagamento='on')
        self._salvar(whatsapp_lembrete_sessao='on', whatsapp_aviso_pagamento='on')
        self.assertEqual(self._adesao(), (False, True, True))

    def test_salvar_de_novo_mantem_a_data_do_consentimento(self):
        self.maria.whatsapp_consentimento_em = date(2026, 3, 10)
        self.maria.save()
        self._salvar(consentimento='on', whatsapp_aviso_pagamento='on')
        self.assertEqual(self.maria.whatsapp_consentimento_em, date(2026, 3, 10))

    def test_antecedencia_fora_do_intervalo_e_recusada(self):
        for horas in ('0', '169', ''):
            with self.subTest(horas=horas):
                resposta = self._salvar(consentimento='on', whatsapp_antecedencia_horas=horas)
                self.assertEqual(resposta.status_code, 200)
                self.assertTrue(
                    resposta.context['formulario'].errors['whatsapp_antecedencia_horas'])
        self.assertEqual(self._adesao(), (False, False, False))

    def test_a_tela_explica_as_chaves_e_mostra_o_que_esta_gravado(self):
        resposta = self.client.get(self.rota)
        self.assertContains(resposta, 'As mensagens já vêm ligadas')
        self.assertContains(resposta, 'sem isso nada é enviado')
        self.assertContains(resposta, 'Sem consentimento')
        self.assertContains(resposta, 'Lembrete de sessão desligado')

        self._salvar(consentimento='on', whatsapp_aviso_pagamento='on')
        resposta = self.client.get(self.rota)
        self.assertContains(resposta, 'Consentimento registrado em')
        self.assertContains(resposta, f'{date.today():%d/%m/%Y}')
        self.assertContains(resposta, 'Lembrete de sessão desligado')
        self.assertContains(resposta, 'Aviso de pagamento ligado')

    def test_avisa_quando_nada_pode_sair(self):
        resposta = self.client.get(self.rota)
        self.assertContains(resposta, 'Envios em modo simulado')
        self.assertNotContains(resposta, 'não tem celular cadastrado')
        self.assertNotContains(resposta, 'Os lembretes da sua conta estão')

        self.maria.celular = ''
        self.maria.save()
        self.ana.whatsapp_ligado = False
        self.ana.save()
        resposta = self.client.get(self.rota)
        self.assertContains(resposta, 'não tem celular cadastrado')
        self.assertContains(resposta, 'Os lembretes da sua conta estão')

    def test_a_ficha_tem_a_aba_whatsapp(self):
        resposta = self.client.get(reverse('ficha_paciente', args=[self.maria.pk]))
        self.assertContains(resposta, f'href="{self.rota}"')
        self.assertContains(self.client.get(self.rota), 'aria-current="page">WhatsApp</a>')

    def test_abrir_e_alterar_entram_na_trilha_do_paciente(self):
        self.client.get(self.rota)
        self._salvar(consentimento='on', whatsapp_lembrete_sessao='on')
        trilha = list(historico_de(self.ana, self.maria).order_by('pk')
                      .values_list('acao', 'campos'))
        self.assertEqual(trilha[-2:], [
            ('ver', []),
            ('alterar', ['whatsapp_consentimento_em', 'whatsapp_lembrete_sessao'])])
