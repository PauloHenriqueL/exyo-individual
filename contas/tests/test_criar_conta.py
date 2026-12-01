"""A porta de entrada (ADR-094): a conta nasce só com login e CRP, e incompleta.

`DuploEnvio` reproduz o que aconteceu com uma psicóloga de verdade (ADR-126):
dois envios com um segundo de diferença, o primeiro criando a conta e o segundo
recebendo "e-mail já cadastrado". O segundo chega **sem o cookie de sessão** do
primeiro — por isso os testes usam um cliente novo.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

Psicologo = get_user_model()

SENHA = 'Uma-Senha-Longa-123!'
DADOS = {'email': 'ana.nova@exemplo.com', 'crp': '04/123456',
         'password1': SENHA, 'password2': SENHA}


class Base(TestCase):
    def criar(self, cliente=None, **ajustes):
        return (cliente or self.client).post(reverse('criar_conta'), {**DADOS, **ajustes})


class CriarConta(Base):
    def test_o_login_leva_a_tela_de_criar_conta(self):
        self.assertContains(self.client.get(reverse('login')), reverse('criar_conta'))

    def test_pede_so_login_e_crp(self):
        resposta = self.client.get(reverse('criar_conta'))
        for campo in ['email', 'password1', 'password2', 'crp']:
            self.assertContains(resposta, f'name="{campo}"')
        for campo in ['nome_completo', 'cpf', 'telefone']:
            self.assertNotContains(resposta, f'name="{campo}"')

    def test_cria_a_conta_incompleta_loga_e_leva_ao_quiz(self):
        resposta = self.criar()
        self.assertRedirects(resposta, reverse('quiz', args=[1]), fetch_redirect_response=False)
        psicologo = Psicologo.objects.get(email='ana.nova@exemplo.com')
        self.assertEqual((psicologo.crp, psicologo.nome_completo), ('04/123456', ''))
        self.assertFalse(psicologo.cadastro_completo)
        self.assertTrue(psicologo.check_password(SENHA))
        self.assertEqual(self.client.session.get('_auth_user_id'), str(psicologo.pk))

    def test_o_email_e_guardado_em_minusculas(self):
        self.criar(email='Ana.Nova@Exemplo.COM')
        self.assertTrue(Psicologo.objects.filter(email='ana.nova@exemplo.com').exists())

    def test_sem_crp_nao_cria_conta(self):
        resposta = self.criar(crp='')
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Psicologo.objects.exists())

    def test_crp_em_formato_errado_e_recusado(self):
        resposta = self.criar(crp='123456')
        self.assertContains(resposta, 'formato região/número')
        self.assertFalse(Psicologo.objects.exists())

    def test_senhas_diferentes_nao_criam_conta(self):
        resposta = self.criar(password2='Outra-Senha-Diferente-123!')
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Psicologo.objects.exists())

    def test_senha_fraca_e_recusada(self):
        resposta = self.criar(password1='12345678', password2='12345678')
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Psicologo.objects.exists())

    def test_crp_repetido_e_recusado_com_mensagem_no_campo(self):
        self.criar()
        resposta = self.criar(Client(), email='outra@exemplo.com')
        self.assertFormError(resposta.context['formulario'], 'crp',
                             'Já existe uma conta com este CRP.')
        self.assertContains(resposta, 'Esqueci minha senha')
        self.assertFalse(Psicologo.objects.filter(email='outra@exemplo.com').exists())

    def test_email_repetido_diz_o_que_fazer(self):
        self.criar()
        resposta = self.criar(Client(), crp='04/654321',
                              password1='Outra-Senha-456!', password2='Outra-Senha-456!')
        self.assertContains(resposta, 'Este e-mail já tem uma conta')
        self.assertContains(resposta, 'Se você acabou de se cadastrar, deu certo')
        self.assertEqual(Psicologo.objects.count(), 1)

    def test_quem_ja_esta_logado_nao_cria_outra_conta(self):
        self.client.force_login(Psicologo.objects.create_user(
            email='bia@exemplo.com', password='x', nome_completo='Bia Lima'))
        self.assertRedirects(self.client.get(reverse('criar_conta')), reverse('painel'),
                             fetch_redirect_response=False)


class DuploEnvio(Base):
    def test_o_segundo_envio_entra_em_vez_de_recusar(self):
        """Mesmo gesto, mesmo dono: o sistema deixa de dizer que deu errado."""
        self.criar()
        sem_sessao = Client()
        resposta = self.criar(sem_sessao)
        self.assertRedirects(resposta, reverse('quiz', args=[1]), fetch_redirect_response=False)
        self.assertEqual(Psicologo.objects.count(), 1)
        self.assertIn('_auth_user_id', sem_sessao.session)

    def test_com_a_senha_errada_nao_entra(self):
        """A recuperação é para o dono. Senha diferente é outra pessoa no mesmo e-mail."""
        self.criar()
        sem_sessao = Client()
        resposta = self.criar(sem_sessao, password1='Outra-Senha-456!',
                              password2='Outra-Senha-456!')
        self.assertContains(resposta, 'Este e-mail já tem uma conta')
        self.assertNotIn('_auth_user_id', sem_sessao.session)

    def test_conta_antiga_nao_e_resgatada(self):
        """Fora da janela isto seria um login paralelo: o lugar de entrar é a tela de entrar."""
        self.criar()
        Psicologo.objects.update(criado_em=timezone.now() - timedelta(hours=2))
        sem_sessao = Client()
        resposta = self.criar(sem_sessao)
        self.assertContains(resposta, 'Este e-mail já tem uma conta')
        self.assertNotIn('_auth_user_id', sem_sessao.session)

    def test_crp_diferente_nao_e_resgatado(self):
        """CRP diferente não é duplo clique: é correção, e entrar a jogaria fora."""
        self.criar()
        sem_sessao = Client()
        resposta = self.criar(sem_sessao, crp='04/626262')
        self.assertContains(resposta, 'Este e-mail já tem uma conta')
        self.assertNotIn('_auth_user_id', sem_sessao.session)
