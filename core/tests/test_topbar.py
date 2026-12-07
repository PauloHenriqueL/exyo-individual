"""NOT-01 — a topbar não pode afirmar coisa falsa."""

import re

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

Psicologo = get_user_model()


class Topbar(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        self.client.force_login(self.ana)

    def test_o_sino_nao_anuncia_notificacao_que_nao_existe(self):
        """O contador era `05` fixo no template, para todo mundo, sempre.

        Com a NOT-03 o contador voltou, mas preenchido pelo endpoint de
        notificações. O que continua proibido é número escrito no HTML e
        rótulo acessível fixo anunciando "não lidas".
        """
        resposta = self.client.get(reverse('painel'), follow=True)
        conteudo = resposta.content.decode()

        # O atributo `x-text` tem um `>` dentro ("total > 99"), então a tag só
        # termina no primeiro `>` que estiver fora de aspas.
        contadores = re.findall(
            r'<span class="contador"(?:[^>"]|"[^"]*")*>(.*?)</span>', conteudo, re.S)
        self.assertTrue(contadores, 'o contador deve existir, vazio, para o Alpine preencher')
        for dentro in contadores:
            self.assertEqual(dentro.strip(), '', f'contador com valor fixo no HTML: {dentro!r}')
        self.assertNotIn('não lidas', conteudo)

    def test_o_sino_continua_existindo(self):
        """Ele fica à espera da NOT-02; quem sai é o número."""
        self.assertContains(self.client.get(reverse('painel'), follow=True), 'class="sino"')

    def test_nao_ha_botao_de_video_na_topbar(self):
        """O produto não faz teleatendimento, e botão morto ensina a não clicar."""
        conteudo = self.client.get(reverse('painel'), follow=True).content.decode()
        self.assertNotIn('Iniciar atendimento por vídeo', conteudo)

    def test_o_icone_de_video_sobrevive_para_marcar_sessao_online(self):
        """Apagar a definição do ícone quebraria painel, grade e histórico."""
        from pathlib import Path
        icones = (Path(__file__).resolve().parent.parent.parent
                  / 'templates' / 'componentes' / 'icone.html')
        self.assertIn(
            "nome == 'video'", icones.read_text(encoding='utf-8'),
            'o ícone é usado para indicar modalidade online em três telas')
