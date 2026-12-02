from django.test import TestCase
from django.urls import reverse

from assinaturas.models import DIAS_DE_TESTE, PrecoDaAssinatura


class Landing(TestCase):
    def test_anonimo_ve_a_landing_sem_preco_quando_nao_ha_preco(self):
        resposta = self.client.get(reverse('painel'))
        self.assertTemplateUsed(resposta, 'painel/landing.html')
        self.assertContains(resposta, f'Testar grátis por {DIAS_DE_TESTE} dias')
        self.assertNotContains(resposta, 'class="preco"')

    def test_preco_configurado_aparece(self):
        PrecoDaAssinatura.objects.update_or_create(pk=1, defaults={'valor_mensal': '89.90'})
        self.assertContains(self.client.get(reverse('painel')), 'R$ 89,90')
