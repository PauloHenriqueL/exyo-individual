"""Sair pelo /admin/ volta ao login do sistema."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class SairDoAdmin(TestCase):
    def test_logout_do_admin_volta_ao_login(self):
        admin = get_user_model().objects.create_superuser('adm@exemplo.com', 'x')
        self.client.force_login(admin)
        resposta = self.client.post('/admin/logout/')
        self.assertRedirects(resposta, reverse('login'), fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)
