"""O quiz de cadastro (ADR-071, ADR-094) e o sistema trancado enquanto ele não termina.

- `PerguntasDoQuiz` — cada pergunta grava o que coletou; a última libera o
  sistema; as regras de cada uma.
- `SistemaTrancado` — conta incompleta volta ao quiz de qualquer tela, menos
  sair; conta criada por código nunca passa por ele.
"""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from contas.models import PerfilFiscal, RegimeFiscal

Psicologo = get_user_model()

SENHA = 'Uma-Senha-Longa-123!'


def criar_conta(cliente):
    """O caminho de quem chega: daqui em diante, o que o espera é o quiz."""
    cliente.post(reverse('criar_conta'), {
        'email': 'ana.quiz@exemplo.com', 'crp': '04/123456',
        'password1': SENHA, 'password2': SENHA})
    # Escolher o plano vem antes do quiz (etapa 9): começa o teste grátis.
    cliente.post(reverse('assinatura'))
    return Psicologo.objects.get(email='ana.quiz@exemplo.com')


class Base(TestCase):
    def setUp(self):
        self.psicologo = criar_conta(self.client)

    def passo(self, numero):
        return reverse('quiz', args=[numero])

    def responder_quem_e(self, **ajustes):
        return self.client.post(self.passo(1), {
            'nome_completo': 'Ana Ribeiro', 'cpf': '529.982.247-25',
            'telefone': '(31) 98888-7777', **ajustes})

    def responder_atendimento(self, **ajustes):
        return self.client.post(self.passo(2), {
            'abordagens': ['PSICANALISE'], 'atende_presencial': 'on', **ajustes})

    def responder_regime(self, **ajustes):
        return self.client.post(self.passo(3), {'regime': 'PF', **ajustes})

    def responder_padroes(self, **ajustes):
        return self.client.post(self.passo(4), {
            'valor_sessao_padrao': '180,00', 'duracao_sessao_padrao': '50',
            'cobrar_falta': 'on', **ajustes})

    def responder_clinica(self, **ajustes):
        return self.client.post(self.passo(5), {
            'nome_clinica': 'Consultório da Ana', 'telefone_clinica': '(31) 3333-4444',
            'cep': '30140-071', 'logradouro': 'Rua da Bahia', 'numero': '1200',
            'bairro': 'Lourdes', 'cidade': 'Belo Horizonte', 'uf': 'mg', **ajustes})

    def ate_o_regime(self):
        self.responder_quem_e()
        self.responder_atendimento()

    def perfis(self):
        return list(PerfilFiscal.todos.filter(psicologo=self.psicologo))


class PerguntasDoQuiz(Base):
    def test_cada_pergunta_grava_o_que_coletou_e_a_ultima_libera_o_sistema(self):
        self.assertRedirects(self.responder_quem_e(), self.passo(2), fetch_redirect_response=False)
        self.assertRedirects(self.responder_atendimento(), self.passo(3),
                             fetch_redirect_response=False)
        self.assertRedirects(self.responder_regime(), self.passo(4), fetch_redirect_response=False)
        self.assertRedirects(self.responder_padroes(), self.passo(5), fetch_redirect_response=False)
        self.psicologo.refresh_from_db()
        self.assertEqual((self.psicologo.nome_completo, self.psicologo.abordagens),
                         ('Ana Ribeiro', ['PSICANALISE']))
        self.assertEqual(self.psicologo.valor_sessao_padrao, Decimal('180.00'))
        self.assertFalse(self.psicologo.cadastro_completo)  # ainda falta a clínica

        self.assertRedirects(self.responder_clinica(), reverse('painel'),
                             fetch_redirect_response=False)
        self.psicologo.refresh_from_db()
        self.assertTrue(self.psicologo.cadastro_completo)
        self.assertEqual(
            (self.psicologo.nome_clinica, self.psicologo.cidade, self.psicologo.uf),
            ('Consultório da Ana', 'Belo Horizonte', 'MG'))

    def test_nome_cpf_e_telefone_sao_obrigatorios_no_quiz(self):
        resposta = self.responder_quem_e(nome_completo='', cpf='', telefone='')
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(len(resposta.context['formulario'].errors), 3)

    def test_cpf_com_digito_errado_e_recusado(self):
        resposta = self.responder_quem_e(cpf='111.111.111-11')
        self.assertFormError(resposta.context['formulario'], 'cpf', 'CPF inválido.')

    def test_varias_abordagens_e_uma_area(self):
        self.responder_quem_e()
        self.responder_atendimento(abordagens=['TCC', 'TERAPIA_DO_ESQUEMA'],
                                   outras_areas=['AVALIACAO_NEUROPSICOLOGICA'])
        self.psicologo.refresh_from_db()
        self.assertEqual(self.psicologo.abordagens, ['TCC', 'TERAPIA_DO_ESQUEMA'])
        self.assertEqual(self.psicologo.outras_areas, ['AVALIACAO_NEUROPSICOLOGICA'])
        # O que se mostra é o rótulo, na ordem do catálogo; o que se guarda é o código.
        self.assertEqual(self.psicologo.abordagem_descrita,
                         'Terapia cognitivo-comportamental (TCC), Terapia do esquema')

    def test_a_abordagem_e_escolhida_da_lista_e_nao_escrita(self):
        self.responder_quem_e()
        resposta = self.client.get(self.passo(2))
        self.assertContains(resposta, 'name="abordagens" value="PSICANALISE"')
        self.assertContains(resposta, 'Gestalt-terapia')
        # Avaliação neuropsicológica é área, não abordagem: nas duas, contaria duas vezes.
        self.assertNotContains(resposta, 'name="abordagens" value="AVALIACAO_NEUROPSICOLOGICA"')
        self.assertContains(resposta, 'name="outras_areas" value="AVALIACAO_NEUROPSICOLOGICA"')

    def test_na_primeira_vez_nenhuma_forma_de_atendimento_vem_marcada(self):
        self.responder_quem_e()
        formulario = self.client.get(self.passo(2)).context['formulario']
        self.assertFalse(formulario['atende_presencial'].value())
        self.assertFalse(formulario['atende_online'].value())

    def test_abordagem_fora_do_catalogo_e_recusada(self):
        """A lista fechada não aceita o que não está nela — é o que torna a contagem confiável."""
        self.responder_quem_e()
        resposta = self.responder_atendimento(abordagens=['Esquizoanálise'])
        self.assertEqual(resposta.status_code, 200)
        self.assertIn('abordagens', resposta.context['formulario'].errors)

    def test_quem_nao_esta_na_lista_marca_outra_e_escreve(self):
        self.responder_quem_e()
        self.responder_atendimento(abordagens=['OUTRA'], abordagem_outra='Esquizoanálise')
        self.psicologo.refresh_from_db()
        self.assertEqual(self.psicologo.abordagens, ['OUTRA'])
        self.assertEqual(self.psicologo.abordagem_descrita, 'Esquizoanálise')

    def test_outra_marcada_sem_escrever_nao_passa(self):
        self.responder_quem_e()
        resposta = self.responder_atendimento(abordagens=['OUTRA'], abordagem_outra='  ')
        self.assertEqual(resposta.status_code, 200)
        self.assertIn('abordagem_outra', resposta.context['formulario'].errors)

    def test_texto_de_outra_some_quando_outra_e_desmarcada(self):
        """Senão a tela continuaria mostrando uma abordagem que a pessoa tirou."""
        self.responder_quem_e()
        self.responder_atendimento(abordagens=['PSICANALISE'], abordagem_outra='Esquizoanálise')
        self.psicologo.refresh_from_db()
        self.assertEqual(self.psicologo.abordagem_outra, '')
        self.assertEqual(self.psicologo.abordagem_descrita, 'Psicanálise')

    def test_sem_nenhuma_abordagem_nao_passa(self):
        self.responder_quem_e()
        resposta = self.responder_atendimento(abordagens=[])
        self.assertEqual(resposta.status_code, 200)
        self.assertIn('abordagens', resposta.context['formulario'].errors)

    def test_precisa_de_pelo_menos_uma_forma_de_atendimento(self):
        self.responder_quem_e()
        resposta = self.responder_atendimento(atende_presencial='')
        self.assertContains(resposta, 'pelo menos uma forma')

    def test_o_regime_do_quiz_vira_perfil_fiscal_desde_a_criacao_da_conta(self):
        self.ate_o_regime()
        self.responder_regime(regime='PJ')
        [perfil] = self.perfis()
        self.assertEqual(perfil.regime, RegimeFiscal.PJ)
        self.assertEqual(perfil.vigencia_inicio, timezone.localdate(self.psicologo.criado_em))
        self.assertIsNone(perfil.vigencia_fim)

    def test_voltar_e_trocar_a_resposta_corrige_o_perfil_sem_abrir_historico(self):
        """Mesmo quando a pessoa volta ao quiz dias depois de criar a conta."""
        Psicologo.objects.update(criado_em=timezone.now() - timedelta(days=3))
        self.ate_o_regime()
        self.responder_regime(regime='PF')
        self.responder_regime(regime='PJ')
        [perfil] = self.perfis()
        self.assertEqual(perfil.regime, RegimeFiscal.PJ)
        self.assertEqual(self.client.get(self.passo(3)).context['formulario']['regime'].value(),
                         'PJ')

    def test_sem_escolher_o_regime_nao_passa(self):
        self.ate_o_regime()
        resposta = self.responder_regime(regime='')
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(self.perfis(), [])

    def test_a_ia_nasce_marcada_o_whatsapp_nao_e_a_tela_explica_cada_um(self):
        self.ate_o_regime()
        resposta = self.client.get(self.passo(3))
        formulario = resposta.context['formulario']
        self.assertTrue(formulario['usa_ia_no_prontuario'].value())
        self.assertFalse(formulario['lembretes_whatsapp'].value())
        for trecho in ['serviço de fora (OpenAI)', 'resumo da sua agenda toda', 'consentimento',
                       'nota fiscal de serviço']:
            with self.subTest(trecho=trecho):
                self.assertContains(resposta, trecho)

        # Marcada por padrão, mas desmarcável: quem envia o passo sem ela fica sem.
        self.responder_regime()
        self.psicologo.refresh_from_db()
        self.assertFalse(self.psicologo.usa_ia_no_prontuario)
        self.assertFalse(self.psicologo.whatsapp_ligado)

    def test_marcar_os_lembretes_liga_o_mestre_e_os_dois_resumos_nos_padroes(self):
        self.ate_o_regime()
        self.responder_regime(lembretes_whatsapp='on', usa_ia_no_prontuario='on')
        self.psicologo.refresh_from_db()
        self.assertTrue(self.psicologo.usa_ia_no_prontuario)
        self.assertTrue(self.psicologo.whatsapp_ligado)
        self.assertTrue(self.psicologo.whatsapp_agenda_manha)
        self.assertTrue(self.psicologo.whatsapp_pendencias_semana)
        self.assertFalse(self.psicologo.whatsapp_confirmacoes)
        self.assertEqual(
            (self.psicologo.whatsapp_agenda_manha_hora.hour, self.psicologo.whatsapp_pendencias_dia,
             self.psicologo.whatsapp_pendencias_hora.hour), (7, 0, 8))

        # Voltou e desmarcou: desliga o que tinha ligado.
        self.responder_regime()
        self.psicologo.refresh_from_db()
        self.assertFalse(self.psicologo.whatsapp_ligado)
        self.assertFalse(self.psicologo.whatsapp_agenda_manha)

    def test_os_padroes_do_consultorio_sao_os_que_o_sistema_ja_usa(self):
        self.ate_o_regime()
        self.responder_regime()
        resposta = self.client.get(self.passo(4))
        for campo in ['valor_sessao_padrao', 'duracao_sessao_padrao', 'cobrar_falta']:
            self.assertContains(resposta, f'name="{campo}"')
        self.responder_padroes(valor_sessao_padrao='1.250,50', duracao_sessao_padrao='40',
                               cobrar_falta='')
        self.psicologo.refresh_from_db()
        self.assertEqual(
            (self.psicologo.valor_sessao_padrao, self.psicologo.duracao_sessao_padrao,
             self.psicologo.cobrar_falta), (Decimal('1250.50'), 40, False))

    def test_quem_atende_presencialmente_precisa_do_endereco(self):
        self.ate_o_regime()
        self.responder_regime()
        resposta = self.responder_clinica(
            cep='', logradouro='', numero='', bairro='', cidade='', uf='')
        self.assertContains(resposta, 'precisa informar o endereço')
        self.psicologo.refresh_from_db()
        self.assertFalse(self.psicologo.cadastro_completo)

    def test_quem_atende_so_online_conclui_sem_endereco(self):
        self.responder_quem_e()
        self.responder_atendimento(atende_presencial='', atende_online='on')
        self.responder_regime()
        resposta = self.client.post(self.passo(5), {'nome_clinica': 'Consultório da Ana'})
        self.assertRedirects(resposta, reverse('painel'), fetch_redirect_response=False)
        self.psicologo.refresh_from_db()
        self.assertTrue(self.psicologo.cadastro_completo)

    def test_ninguem_conclui_pulando_pergunta_pela_barra_de_endereco(self):
        self.assertRedirects(self.responder_clinica(), self.passo(1), fetch_redirect_response=False)
        self.responder_quem_e()
        self.assertRedirects(self.responder_clinica(), self.passo(2), fetch_redirect_response=False)
        self.responder_atendimento()
        self.assertRedirects(self.responder_clinica(), self.passo(3), fetch_redirect_response=False)
        self.psicologo.refresh_from_db()
        self.assertFalse(self.psicologo.cadastro_completo)

    def test_voltar_a_uma_pergunta_ja_respondida_e_permitido(self):
        self.ate_o_regime()
        resposta = self.client.get(self.passo(1))
        self.assertContains(resposta, 'value="Ana Ribeiro"')

    def test_passo_inexistente_da_404(self):
        for numero in (0, 9):
            with self.subTest(passo=numero):
                self.assertEqual(self.client.get(self.passo(numero)).status_code, 404)

    def test_cadastro_concluido_nao_reabre_o_quiz(self):
        """Daí em diante o regime só troca com data, em Configurações."""
        self.ate_o_regime()
        self.responder_regime()
        self.responder_clinica()
        self.assertRedirects(self.responder_regime(regime='PJ'), reverse('painel'),
                             fetch_redirect_response=False)
        [perfil] = self.perfis()
        self.assertEqual(perfil.regime, RegimeFiscal.PF)


class SistemaTrancado(Base):
    TELAS = ['painel', 'pacientes', 'prontuario', 'agenda', 'financeiro', 'relatorios',
             'configuracao', 'criar_conta']

    def test_qualquer_tela_volta_para_o_quiz(self):
        for nome in self.TELAS:
            with self.subTest(tela=nome):
                self.assertRedirects(self.client.get(reverse(nome)), self.passo(1),
                                     fetch_redirect_response=False)

    def test_gravar_tambem_volta_para_o_quiz(self):
        resposta = self.client.post(reverse('adicionar_horario'), {
            'dia_semana': 0, 'inicio': '08:00', 'fim': '12:00'})
        self.assertRedirects(resposta, self.passo(1), fetch_redirect_response=False)

    def test_o_quiz_abre(self):
        self.assertEqual(self.client.get(self.passo(1)).status_code, 200)

    def test_sair_continua_funcionando(self):
        self.assertRedirects(self.client.post(reverse('logout')), reverse('login'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_estaticos_e_endereco_inexistente_nao_sao_desviados(self):
        for caminho in ['/static/css/exyo.css', '/nao-existe/']:
            with self.subTest(caminho=caminho):
                self.assertEqual(self.client.get(caminho).status_code, 404)

    def test_cadastro_concluido_libera_as_telas(self):
        self.ate_o_regime()
        self.responder_regime()
        self.responder_clinica()
        for nome in self.TELAS[:-1]:
            with self.subTest(tela=nome):
                self.assertEqual(self.client.get(reverse(nome), follow=True).status_code, 200)

    def test_conta_criada_por_codigo_nao_e_mandada_ao_quiz(self):
        """Semente, comando e teste informam tudo de uma vez: não passam pelo quiz."""
        for criar, email in [(Psicologo.objects.create_user, 'bia@exemplo.com'),
                             (Psicologo.objects.create_superuser, 'raiz@exemplo.com')]:
            with self.subTest(email=email):
                conta = criar(email=email, password='x', nome_completo='Bia Lima')
                self.assertTrue(conta.cadastro_completo)
                self.client.force_login(conta)
                self.assertEqual(self.client.get(reverse('painel'), follow=True).status_code, 200)
                self.assertRedirects(self.client.get(self.passo(1)), reverse('painel'),
                                     fetch_redirect_response=False)

    def test_anonimo_continua_indo_para_o_login(self):
        self.client.logout()
        self.assertRedirects(self.client.get(reverse('relatorios')),
                             f"{reverse('login')}?next={reverse('relatorios')}")
