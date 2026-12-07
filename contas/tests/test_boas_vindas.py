"""O tour de boas-vindas (ADR-138): uma vez, no primeiro painel, e não volta."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from contas.boas_vindas import PASSOS

Psicologo = get_user_model()


class TourDeBoasVindas(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        self.client.force_login(self.ana)

    def test_aparece_no_primeiro_painel_com_um_passo_por_recurso(self):
        resposta = self.client.get(reverse('painel'), follow=True)
        self.assertContains(resposta, 'id="tour-titulo"')
        for passo in PASSOS:
            with self.subTest(passo=passo.titulo):
                self.assertContains(resposta, passo.titulo)
        # Só título e texto: os prints do sistema antigo não vieram.
        self.assertNotContains(resposta, '<img class="tour')
        self.assertNotContains(resposta, 'Polaris')

    def test_cobre_os_recursos_do_menu(self):
        icones = {passo.icone for passo in PASSOS}
        self.assertLessEqual(
            {'pacientes', 'agenda', 'prontuario', 'financeiro', 'relatorios',
             'configuracao'}, icones)

    def test_fechado_grava_a_data_e_nao_volta(self):
        self.assertEqual(self.client.post(reverse('boas_vindas_vistas')).status_code, 204)
        self.ana.refresh_from_db()
        self.assertIsNotNone(self.ana.boas_vindas_vistas_em)
        self.assertNotContains(self.client.get(reverse('painel'), follow=True), 'id="tour-titulo"')

    def test_enquanto_nao_for_fechado_continua_aparecendo(self):
        self.client.get(reverse('painel'), follow=True)
        self.assertContains(self.client.get(reverse('painel'), follow=True), 'id="tour-titulo"')

    def test_marcar_de_novo_nao_muda_a_data(self):
        self.client.post(reverse('boas_vindas_vistas'))
        self.ana.refresh_from_db()
        primeira = self.ana.boas_vindas_vistas_em
        self.client.post(reverse('boas_vindas_vistas'))
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.boas_vindas_vistas_em, primeira)

    def test_marcar_so_por_post(self):
        self.assertEqual(self.client.get(reverse('boas_vindas_vistas')).status_code, 405)

    def test_o_tour_de_um_nao_some_porque_outro_fechou(self):
        self.client.post(reverse('boas_vindas_vistas'))
        bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        self.client.force_login(bruno)
        self.assertContains(self.client.get(reverse('painel'), follow=True), 'id="tour-titulo"')
