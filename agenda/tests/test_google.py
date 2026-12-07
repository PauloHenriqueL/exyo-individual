"""GCAL-01 e GCAL-02 — calendário compartilhado no modelo Psicomanager (P31)."""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from agenda.google import (
    PAPEL_DONO, PAPEL_LEITOR, ClienteFalso, ErroDoGoogleAgenda, obter_cliente,
)
from agenda.servicos import (
    compartilhar_calendario, nome_do_calendario, provisionar_calendario,
)

Psicologo = get_user_model()


class ProvisionarCalendario(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        self.google = ClienteFalso()

    def test_cria_o_calendario_e_guarda_o_id(self):
        calendario_id = provisionar_calendario(self.ana, cliente=self.google)

        self.ana.refresh_from_db()
        self.assertEqual(self.ana.google_calendar_id, calendario_id)
        self.assertIn(calendario_id, self.google.calendarios)

    def test_compartilha_como_leitor_e_nao_como_escritor(self):
        """P34: se ele puder editar no Google, voltam o eco (G2) e o conflito (G3)."""
        calendario_id = provisionar_calendario(self.ana, cliente=self.google)

        self.assertEqual(
            self.google.compartilhamentos,
            [(calendario_id, 'ana@exemplo.com', PAPEL_LEITOR)],
        )
        self.assertNotIn(
            PAPEL_DONO, [papel for _, _, papel in self.google.compartilhamentos])

    def test_provisionar_duas_vezes_nao_cria_dois_calendarios(self):
        primeiro = provisionar_calendario(self.ana, cliente=self.google)
        segundo = provisionar_calendario(self.ana, cliente=self.google)

        self.assertEqual(primeiro, segundo)
        self.assertEqual(len(self.google.calendarios), 1)

    def test_um_calendario_por_psicologo(self):
        """P33: nunca um calendário compartilhado por vários."""
        bia = Psicologo.objects.create_user(
            email='bia@exemplo.com', password='x', nome_completo='Bia Lima')

        da_ana = provisionar_calendario(self.ana, cliente=self.google)
        da_bia = provisionar_calendario(bia, cliente=self.google)

        self.assertNotEqual(da_ana, da_bia)
        self.assertEqual(len(self.google.calendarios), 2)

    def test_o_nome_do_calendario_nao_leva_dado_de_paciente(self):
        """Ele aparece na lista do psicólogo e pode ser compartilhado por ele."""
        provisionar_calendario(self.ana, cliente=self.google)
        nome = list(self.google.calendarios.values())[0]['nome']

        self.assertEqual(nome, nome_do_calendario(self.ana))
        self.assertNotIn('Ana', nome)
        self.assertNotIn('@', nome)

    def test_id_e_gravado_antes_da_partilha(self):
        """Se a partilha falhar, o calendário fica vinculado e é reenviável.

        Na ordem inversa sobraria um calendário órfão na nossa conta Google,
        invisível e sem dono, que ninguém encontraria depois.
        """
        class PartilhaQuebrada(ClienteFalso):
            def compartilhar(self, calendario_id, email, papel):
                raise ErroDoGoogleAgenda('sem rede')

        with self.assertRaises(ErroDoGoogleAgenda):
            provisionar_calendario(self.ana, cliente=PartilhaQuebrada())

        self.ana.refresh_from_db()
        self.assertTrue(
            self.ana.google_calendar_id,
            'o id precisa sobreviver à falha de partilha, senão o calendário vira órfão')

    def test_reenviar_convite_sem_calendario_falha_com_mensagem_clara(self):
        with self.assertRaises(ErroDoGoogleAgenda):
            compartilhar_calendario(self.ana, cliente=self.google)

    def test_reenviar_convite_e_seguro_de_repetir(self):
        """G21: ele pode não ter clicado, ou ter removido o calendário sem querer."""
        provisionar_calendario(self.ana, cliente=self.google)
        compartilhar_calendario(self.ana, cliente=self.google)
        compartilhar_calendario(self.ana, cliente=self.google)

        self.assertEqual(len(self.google.compartilhamentos), 3)
        self.assertEqual(len(self.google.calendarios), 1)


class EscolhaDoCliente(TestCase):
    def test_a_suite_nunca_fala_com_o_google(self):
        """Padrão seguro: esquecer de configurar não escreve em produção."""
        self.assertIsInstance(obter_cliente(), ClienteFalso)

    @override_settings(GOOGLE_AGENDA_ATIVO=True, GOOGLE_CLIENT_ID='',
                       GOOGLE_CLIENT_SECRET='', GOOGLE_REFRESH_TOKEN='')
    def test_credencial_incompleta_falha_alto(self):
        """Melhor estourar na partida do que escrever em lugar nenhum calado."""
        with self.assertRaises(ErroDoGoogleAgenda):
            obter_cliente()


class BotaoDeConectarNaAgenda(TestCase):
    """O botão "Conectar ao Google Agenda", no topo da agenda."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        self.ana = get_user_model().objects.create_user(
            email='ana.botao@exemplo.com', password='x', nome_completo='Ana Souza')
        self.client.force_login(self.ana)

    def test_a_agenda_mostra_o_botao_e_troca_quando_ja_ha_calendario(self):
        from django.urls import reverse
        self.assertContains(self.client.get(reverse('agenda')), 'Conectar ao Google Agenda')
        self.ana.google_calendar_id = 'cal-1'
        self.ana.save()
        tela = self.client.get(reverse('agenda'))
        self.assertContains(tela, 'Google Agenda conectado')
        self.assertNotContains(tela, 'Conectar ao Google Agenda')

    def test_com_a_integracao_desligada_avisa_e_nao_inventa_calendario(self):
        from django.urls import reverse
        resposta = self.client.post(reverse('conectar_google'), follow=True)
        self.assertContains(resposta, 'ainda não está ligada neste servidor')
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.google_calendar_id, '')

    def test_ligada_cria_o_calendario_e_manda_o_convite(self):
        from django.test import override_settings
        from django.urls import reverse
        from unittest import mock
        falso = ClienteFalso()
        with override_settings(GOOGLE_AGENDA_ATIVO=True), \
                mock.patch('agenda.servicos.obter_cliente', return_value=falso):
            resposta = self.client.post(reverse('conectar_google'), follow=True)
        self.assertContains(resposta, 'Convite do calendário enviado para ana.botao@exemplo.com')
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.google_calendar_id)

    def test_so_por_post(self):
        from django.urls import reverse
        self.assertEqual(self.client.get(reverse('conectar_google')).status_code, 405)
