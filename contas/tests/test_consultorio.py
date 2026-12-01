"""CONT-04 (dados do consultório) e CONT-05 (horários de atendimento)."""

from datetime import time
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from contas.models import HorarioAtendimento

Psicologo = get_user_model()


class DadosDoConsultorio(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        self.client.force_login(self.ana)

    def test_a_tela_substituiu_o_placeholder(self):
        resposta = self.client.get(reverse('configuracao'))
        self.assertEqual(resposta.status_code, 200)
        self.assertNotContains(resposta, 'Fora do escopo deste protótipo')

    def test_salvar_dados(self):
        self.client.post(reverse('configuracao'), {
            'nome_completo': 'Ana Souza Lima', 'crp': '04/12345',
            'cpf': '529.982.247-25', 'telefone': '(31) 99999-0000',
            'cep': '30110-000', 'logradouro': 'Rua das Flores', 'numero': '100',
            'complemento': 'sala 3', 'bairro': 'Centro', 'cidade': 'Belo Horizonte',
            'uf': 'mg',
            'valor_sessao_padrao': '180,00', 'duracao_sessao_padrao': '50',
            'cobrar_falta': 'on', 'atende_presencial': 'on',
        })
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.crp, '04/12345')
        self.assertEqual(self.ana.valor_sessao_padrao, Decimal('180.00'))
        self.assertEqual(self.ana.uf, 'MG', 'a UF deve ser normalizada em maiúsculas')

    def test_crp_em_formato_errado_e_recusado(self):
        resposta = self.client.post(reverse('configuracao'), {
            'nome_completo': 'Ana', 'crp': '12345',
            'valor_sessao_padrao': '0', 'duracao_sessao_padrao': '50',
        })
        self.assertFormError(resposta.context['formulario'], 'crp',
                             'Informe o CRP no formato região/número, por exemplo 04/12345.')

    def test_cpf_com_digito_errado_e_recusado(self):
        resposta = self.client.post(reverse('configuracao'), {
            'nome_completo': 'Ana', 'cpf': '111.111.111-11',
            'valor_sessao_padrao': '0', 'duracao_sessao_padrao': '50',
        })
        self.assertFormError(resposta.context['formulario'], 'cpf', 'CPF inválido.')

    def _salvar(self, **ajustes):
        return self.client.post(reverse('configuracao'), {
            'nome_completo': 'Ana Souza', 'valor_sessao_padrao': '0',
            'duracao_sessao_padrao': '50', 'atende_presencial': 'on', **ajustes})

    def test_a_abordagem_e_escolhida_do_catalogo_e_nao_escrita(self):
        resposta = self.client.get(reverse('configuracao'))
        self.assertContains(resposta, 'name="abordagens" value="PSICANALISE"')
        self.assertNotContains(resposta, 'name="abordagem"')

        self._salvar(abordagens=['GESTALT', 'OUTRA'], abordagem_outra='EMDR',
                     outras_areas=['SUPERVISAO'], atende_online='on',
                     nome_clinica='Consultório da Ana', telefone_clinica='(31) 3333-4444')
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.abordagens, ['GESTALT', 'OUTRA'])
        self.assertEqual(self.ana.abordagem_descrita, 'Gestalt-terapia, EMDR')
        self.assertEqual(self.ana.outras_areas, ['SUPERVISAO'])
        self.assertTrue(self.ana.atende_online)
        self.assertEqual(self.ana.nome_clinica, 'Consultório da Ana')

    def test_conta_sem_abordagem_continua_salvando_as_configuracoes(self):
        """Conta criada por comando não passou pelo quiz: a lista não pode travá-la."""
        self.assertRedirects(self._salvar(telefone='(31) 99999-0000'), reverse('configuracao'))

    def test_outra_sem_texto_e_nenhuma_forma_de_atendimento_sao_recusados(self):
        resposta = self._salvar(abordagens=['OUTRA'], atende_presencial='')
        erros = resposta.context['formulario'].errors
        self.assertIn('abordagem_outra', erros)
        self.assertIn('atende_presencial', erros)

    def test_crp_de_outra_conta_e_recusado_com_mensagem_no_campo(self):
        """O isolamento por linha esconde a outra conta: quem recusa é o banco."""
        Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima',
            crp='04/77777')
        resposta = self._salvar(crp='04/77777', telefone='(31) 99999-0000')
        self.assertFormError(resposta.context['formulario'], 'crp',
                             'Já existe uma conta com este CRP.')
        self.ana.refresh_from_db()
        self.assertEqual((self.ana.crp, self.ana.telefone), ('', ''))

    def test_contas_sem_crp_nao_colidem(self):
        Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        self.assertEqual(Psicologo.objects.filter(crp='').count(), 2)


class HorariosDeAtendimento(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        self.client.force_login(self.ana)

    def _adicionar(self, dia, inicio, fim):
        return self.client.post(reverse('adicionar_horario'), {
            'dia_semana': dia, 'inicio': inicio, 'fim': fim,
        }, follow=True)

    def test_adiciona_faixa(self):
        self._adicionar(0, '08:00', '12:00')
        self.assertEqual(HorarioAtendimento.objetos.do(self.ana).count(), 1)

    def test_duas_faixas_no_mesmo_dia_sao_manha_e_tarde(self):
        self._adicionar(0, '08:00', '12:00')
        self._adicionar(0, '13:00', '18:00')
        self.assertEqual(HorarioAtendimento.objetos.do(self.ana).count(), 2)

    def test_faixas_sobrepostas_no_mesmo_dia_sao_recusadas(self):
        self._adicionar(0, '08:00', '12:00')
        resposta = self._adicionar(0, '11:00', '15:00')
        self.assertEqual(HorarioAtendimento.objetos.do(self.ana).count(), 1)
        self.assertContains(resposta, 'se sobrepõe')

    def test_fim_antes_do_inicio_e_recusado(self):
        resposta = self._adicionar(0, '18:00', '09:00')
        self.assertEqual(HorarioAtendimento.objetos.do(self.ana).count(), 0)
        self.assertContains(resposta, 'depois do início')

    def test_mesma_faixa_em_dia_diferente_e_permitida(self):
        self._adicionar(0, '08:00', '12:00')
        self._adicionar(1, '08:00', '12:00')
        self.assertEqual(HorarioAtendimento.objetos.do(self.ana).count(), 2)

    def test_sobreposicao_nao_confunde_psicologos_diferentes(self):
        bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        HorarioAtendimento.todos.create(
            psicologo=bruno, dia_semana=0, inicio=time(8), fim=time(12))
        self._adicionar(0, '08:00', '12:00')
        self.assertEqual(HorarioAtendimento.objetos.do(self.ana).count(), 1)

    def test_remover(self):
        self._adicionar(0, '08:00', '12:00')
        h = HorarioAtendimento.objetos.do(self.ana).first()
        self.client.post(reverse('remover_horario', args=[h.pk]))
        self.assertEqual(HorarioAtendimento.objetos.do(self.ana).count(), 0)

    def test_nao_remove_horario_de_outro_psicologo(self):
        bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        dele = HorarioAtendimento.todos.create(
            psicologo=bruno, dia_semana=2, inicio=time(9), fim=time(11))
        resposta = self.client.post(reverse('remover_horario', args=[dele.pk]))
        self.assertEqual(resposta.status_code, 404)
        self.assertTrue(HorarioAtendimento.todos.filter(pk=dele.pk).exists())

    def test_model_valida_direto_tambem(self):
        HorarioAtendimento.todos.create(
            psicologo=self.ana, dia_semana=3, inicio=time(8), fim=time(12))
        conflito = HorarioAtendimento(
            psicologo=self.ana, dia_semana=3, inicio=time(10), fim=time(14))
        with self.assertRaises(ValidationError):
            conflito.full_clean()
