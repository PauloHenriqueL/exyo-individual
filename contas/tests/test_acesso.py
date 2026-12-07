"""CONT-01 (login) e CONT-02 (criação de conta por comando)."""

from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

Psicologo = get_user_model()


class Login(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.senha = 'senha-bem-longa-123'
        cls.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password=cls.senha, nome_completo='Ana Souza')

    def test_rota_protegida_redireciona_para_o_login(self):
        resposta = self.client.get(reverse('relatorios'))
        self.assertRedirects(resposta, f"{reverse('login')}?next={reverse('relatorios')}")

    def test_login_com_email_funciona(self):
        resposta = self.client.post(reverse('login'), {
            'username': 'ana@exemplo.com', 'password': self.senha,
        })
        self.assertRedirects(resposta, reverse('painel'), target_status_code=302)

    def test_senha_errada_nao_revela_se_o_email_existe(self):
        """A mesma mensagem para e-mail inexistente e para senha errada."""
        errada = self.client.post(reverse('login'), {
            'username': 'ana@exemplo.com', 'password': 'errada'})
        inexistente = self.client.post(reverse('login'), {
            'username': 'ninguem@exemplo.com', 'password': 'errada'})

        self.assertContains(errada, 'E-mail ou senha incorretos')
        self.assertContains(inexistente, 'E-mail ou senha incorretos')
        self.assertEqual(
            errada.context['form'].non_field_errors().as_text(),
            inexistente.context['form'].non_field_errors().as_text(),
        )

    def test_conta_desativada_nao_entra(self):
        self.ana.is_active = False
        self.ana.save()
        resposta = self.client.post(reverse('login'), {
            'username': 'ana@exemplo.com', 'password': self.senha})
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(resposta.wsgi_request.user.is_authenticated)

    def test_logout_exige_post(self):
        """Logout por GET permitiria deslogar alguém com um link."""
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)
        self.assertEqual(self.client.post(reverse('logout')).status_code, 302)
        self.assertFalse('_auth_user_id' in self.client.session)

    def test_navegacao_carrega_para_quem_esta_logado(self):
        self.client.force_login(self.ana)
        # A home redireciona para a lista de pacientes (o painel saiu).
        self.assertRedirects(self.client.get(reverse('painel')), reverse('pacientes'))
        for rota in ['pacientes', 'prontuario', 'agenda']:
            with self.subTest(rota=rota):
                self.assertEqual(self.client.get(reverse(rota)).status_code, 200)

    def test_itens_de_menu_nao_levam_a_link_morto(self):
        self.client.force_login(self.ana)
        resposta = self.client.get(reverse('painel'), follow=True)
        itens = resposta.context['itens_menu']
        for item in itens:
            with self.subTest(item=item['rotulo']):
                self.assertEqual(self.client.get(item['url']).status_code, 200)

    def test_menu_nao_tem_marketing_nem_consultorio_solto(self):
        """NAV-01: Marketing sai; 'Meu consultório' é absorvido por Configurações."""
        self.client.force_login(self.ana)
        resposta = self.client.get(reverse('painel'), follow=True)
        chaves = {i['chave'] for i in resposta.context['itens_menu']}
        self.assertNotIn('marketing', chaves)
        self.assertNotIn('consultorio', chaves)
        self.assertIn('prontuario', chaves)


class CriarPsicologo(TestCase):
    def _rodar(self, *args, **kwargs):
        saida = StringIO()
        call_command('criar_psicologo', *args, stdout=saida, stderr=saida, **kwargs)
        return saida.getvalue()

    def test_cria_a_conta(self):
        self._rodar('nova@exemplo.com', 'Nova Psicóloga', '--senha', 'x-longa-123')
        p = Psicologo.objects.get(email='nova@exemplo.com')
        self.assertEqual(p.nome_completo, 'Nova Psicóloga')
        self.assertTrue(p.check_password('x-longa-123'))
        self.assertFalse(p.is_staff)

    def test_gera_senha_temporaria_e_mostra_uma_vez(self):
        saida = self._rodar('temp@exemplo.com', 'Temporária')
        self.assertIn('Senha temporária:', saida)
        self.assertTrue(Psicologo.objects.filter(email='temp@exemplo.com').exists())

    def test_email_duplicado_falha_com_mensagem_clara(self):
        self._rodar('dup@exemplo.com', 'Primeira', '--senha', 'x-longa-123')
        with self.assertRaises(CommandError) as ctx:
            self._rodar('dup@exemplo.com', 'Segunda', '--senha', 'x-longa-123')
        self.assertIn('Já existe uma conta', str(ctx.exception))

    def test_email_invalido_falha(self):
        with self.assertRaises(CommandError):
            self._rodar('nao-e-email', 'Alguém', '--senha', 'x-longa-123')

    def test_crp_em_formato_errado_falha(self):
        with self.assertRaises(CommandError) as ctx:
            self._rodar('crp@exemplo.com', 'Com CRP', '--crp', '12345',
                        '--senha', 'x-longa-123')
        self.assertIn('crp', str(ctx.exception).lower())

    def test_email_e_normalizado_para_minusculas(self):
        self._rodar('MAIUSCULA@Exemplo.COM', 'Maiúscula', '--senha', 'x-longa-123')
        self.assertTrue(Psicologo.objects.filter(email='maiuscula@exemplo.com').exists())

    def test_conta_criada_por_comando_nasce_com_o_cadastro_concluido(self):
        self._rodar('pronta@exemplo.com', 'Pronta', '--senha', 'x-longa-123')
        self.assertTrue(Psicologo.objects.get(email='pronta@exemplo.com').cadastro_completo)

    def test_crp_de_outra_conta_falha(self):
        self._rodar('uma@exemplo.com', 'Uma', '--crp', '04/55555', '--senha', 'x-longa-123')
        with self.assertRaises(CommandError) as ctx:
            self._rodar('outra@exemplo.com', 'Outra', '--crp', '04/55555',
                        '--senha', 'x-longa-123')
        self.assertIn('Já existe uma conta com este CRP', str(ctx.exception))


class ConfiguracoesNoMenuDaConta(TestCase):
    def test_fica_no_menu_do_nome_e_nao_na_barra(self):
        ana = Psicologo.objects.create_user(
            email='ana.menu@exemplo.com', password='x', nome_completo='Ana Souza')
        self.client.force_login(ana)
        resposta = self.client.get(reverse('pacientes'))
        self.assertNotIn('configuracao', {i['chave'] for i in resposta.context['itens_menu']})
        conteudo = resposta.content.decode()
        painel = conteudo[conteudo.index('id="conta-painel"'):]
        self.assertIn(f'href="{reverse("configuracao")}"', painel[:painel.index('</div>')])
