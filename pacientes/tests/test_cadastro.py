"""PAC-02 (cadastrar), PAC-03 (editar) e PAC-05 (inativar/reativar)."""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from pacientes.models import Grupo, Paciente

Psicologo = get_user_model()


class BaseAutenticada(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'))
        self.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        self.client.force_login(self.ana)

    def dados(self, responsaveis=None, **extra):
        """O POST completo do formulário, incluindo a formset de responsáveis.

        Sem os campos de controle da formset o Django recusa o envio inteiro,
        e o erro não aparece em nenhum campo — parece que "nada aconteceu".
        """
        base = {
            'nome_completo': 'Joana Prado Nunes',
            'nome_social': '', 'grupo_nome': '',
            'cpf': '', 'rg': '', 'data_nascimento': '', 'genero': '',
            'email': '', 'celular': '', 'telefone': '',
            'modalidade': 'presencial', 'status': 'ativo', 'observacoes': '',
            'modelo_cobranca': 'por_sessao', 'valor_sessao': '', 'dia_vencimento': '',
        }
        base.update(self._controle_da_formset(responsaveis or []))
        base.update(extra)
        return base

    def _controle_da_formset(self, responsaveis):
        controle = {
            'responsaveis-TOTAL_FORMS': str(max(1, len(responsaveis))),
            'responsaveis-INITIAL_FORMS': '0',
            'responsaveis-MIN_NUM_FORMS': '0',
            'responsaveis-MAX_NUM_FORMS': '1000',
        }
        for i, r in enumerate(responsaveis):
            for campo in ['nome', 'parentesco', 'cpf', 'telefone', 'email']:
                controle[f'responsaveis-{i}-{campo}'] = r.get(campo, '')
        if not responsaveis:
            # O formulário extra vazio precisa bater com o valor inicial, senão
            # o Django o considera preenchido e exige os campos obrigatórios.
            # No navegador isso acontece sozinho: o select já vem com 'Mãe'.
            controle['responsaveis-0-nome'] = ''
            controle['responsaveis-0-parentesco'] = 'mae'
            controle['responsaveis-0-cpf'] = ''
            controle['responsaveis-0-telefone'] = ''
            controle['responsaveis-0-email'] = ''
        return controle


class Cadastrar(BaseAutenticada):
    def test_cadastra_e_aparece_na_listagem(self):
        self.client.post(reverse('novo_paciente'), self.dados())
        self.assertTrue(
            Paciente.objetos.do(self.ana).filter(nome_completo='Joana Prado Nunes').exists())

        nomes = [p.nome_completo for p in
                 self.client.get(reverse('pacientes')).context['pacientes']]
        self.assertIn('Joana Prado Nunes', nomes)

    def test_nome_vazio_e_recusado(self):
        resposta = self.client.post(reverse('novo_paciente'), self.dados(nome_completo='   '))
        self.assertEqual(Paciente.objetos.do(self.ana).count(), 0)
        self.assertFormError(resposta.context['formulario'], 'nome_completo',
                             'Informe o nome completo do paciente.')

    def test_valor_aceita_formato_brasileiro(self):
        self.client.post(reverse('novo_paciente'), self.dados(valor_sessao='1.234,56'))
        p = Paciente.objetos.do(self.ana).get()
        self.assertEqual(p.valor_sessao, Decimal('1234.56'))

    def test_valor_vazio_herda_o_padrao_do_consultorio(self):
        self.client.post(reverse('novo_paciente'), self.dados(valor_sessao=''))
        p = Paciente.objetos.do(self.ana).get()
        self.assertIsNone(p.valor_sessao)
        self.assertEqual(p.valor_efetivo, Decimal('200.00'))

    def test_cpf_e_guardado_so_com_digitos(self):
        """Assim '529.982.247-25' e '52998224725' não viram dois cadastros."""
        self.client.post(reverse('novo_paciente'), self.dados(cpf='529.982.247-25'))
        self.assertEqual(Paciente.objetos.do(self.ana).get().cpf, '52998224725')

    def test_cpf_invalido_e_recusado(self):
        resposta = self.client.post(reverse('novo_paciente'), self.dados(cpf='111.111.111-11'))
        self.assertEqual(Paciente.objetos.do(self.ana).count(), 0)
        self.assertFormError(resposta.context['formulario'], 'cpf', 'CPF inválido.')

    def test_cpf_duplicado_no_mesmo_psicologo_e_recusado(self):
        self.client.post(reverse('novo_paciente'), self.dados(cpf='52998224725'))
        resposta = self.client.post(
            reverse('novo_paciente'), self.dados(nome_completo='Outra', cpf='529.982.247-25'))
        self.assertEqual(Paciente.objetos.do(self.ana).count(), 1)
        # A mensagem precisa ser em português, e não o nome da restrição do banco.
        self.assertContains(resposta, 'Já existe um paciente com este CPF.')

    def test_grupo_e_criado_ao_digitar(self):
        self.client.post(reverse('novo_paciente'), self.dados(grupo_nome='Infantil'))
        p = Paciente.objetos.do(self.ana).get()
        self.assertEqual(p.grupo.nome, 'Infantil')
        self.assertEqual(Grupo.objetos.do(self.ana).count(), 1)

    def test_grupo_repetido_reaproveita_em_vez_de_duplicar(self):
        self.client.post(reverse('novo_paciente'), self.dados(grupo_nome='Adulto'))
        self.client.post(reverse('novo_paciente'),
                         self.dados(nome_completo='Outro', grupo_nome='Adulto'))
        self.assertEqual(Grupo.objetos.do(self.ana).count(), 1)

    def test_mensalidade_exige_dia_de_vencimento(self):
        resposta = self.client.post(
            reverse('novo_paciente'), self.dados(modelo_cobranca='mensalidade'))
        self.assertEqual(Paciente.objetos.do(self.ana).count(), 0)
        self.assertFormError(resposta.context['formulario'], 'dia_vencimento',
                             'Informe o dia do vencimento para cobrança mensal.')

    def test_nome_social_marcado_sem_nome_social_e_recusado(self):
        resposta = self.client.post(
            reverse('novo_paciente'), self.dados(usa_nome_social='on'))
        self.assertEqual(Paciente.objetos.do(self.ana).count(), 0)
        self.assertTrue(resposta.context['formulario'].errors['nome_social'])

    def test_o_paciente_nasce_no_escopo_de_quem_criou(self):
        self.client.post(reverse('novo_paciente'), self.dados())
        self.assertEqual(Paciente.objetos.do(self.ana).count(), 1)
        self.assertEqual(Paciente.objetos.do(self.bruno).count(), 0)


class Editar(BaseAutenticada):
    def setUp(self):
        super().setUp()
        self.paciente = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Joana Prado', modalidade='presencial')

    def test_formulario_abre_preenchido(self):
        resposta = self.client.get(reverse('editar_paciente', args=[self.paciente.pk]))
        self.assertContains(resposta, 'Joana Prado')

    def test_cpf_e_exibido_formatado_ao_editar(self):
        self.paciente.cpf = '52998224725'
        self.paciente.save()
        resposta = self.client.get(reverse('editar_paciente', args=[self.paciente.pk]))
        self.assertContains(resposta, '529.982.247-25')

    def test_salvar_altera(self):
        self.client.post(reverse('editar_paciente', args=[self.paciente.pk]),
                         self.dados(nome_completo='Joana Prado Nunes', modalidade='online'))
        self.paciente.refresh_from_db()
        self.assertEqual(self.paciente.nome_completo, 'Joana Prado Nunes')
        self.assertEqual(self.paciente.modalidade, 'online')

    def test_confirmacao_aparece_apos_salvar(self):
        resposta = self.client.post(
            reverse('editar_paciente', args=[self.paciente.pk]), self.dados(), follow=True)
        self.assertContains(resposta, 'Cadastro atualizado')

    def test_limpar_grupo_desvincula_sem_apagar_o_grupo(self):
        grupo = Grupo.todos.create(psicologo=self.ana, nome='Adulto')
        self.paciente.grupo = grupo
        self.paciente.save()

        self.client.post(reverse('editar_paciente', args=[self.paciente.pk]),
                         self.dados(grupo_nome=''))
        self.paciente.refresh_from_db()
        self.assertIsNone(self.paciente.grupo)
        self.assertTrue(Grupo.todos.filter(pk=grupo.pk).exists())

    def test_nao_edito_paciente_de_outro_psicologo(self):
        dele = Paciente.todos.create(psicologo=self.bruno, nome_completo='Do Bruno')
        self.assertEqual(
            self.client.get(reverse('editar_paciente', args=[dele.pk])).status_code, 404)
        self.client.post(reverse('editar_paciente', args=[dele.pk]),
                         self.dados(nome_completo='Invadido'))
        dele.refresh_from_db()
        self.assertEqual(dele.nome_completo, 'Do Bruno')


class ResponsavelLegal(BaseAutenticada):
    """PAC-04 — responsável obrigatório para menor de 18 anos."""

    def _nascimento(self, anos):
        return (date.today() - timedelta(days=anos * 365 + 30)).isoformat()

    def test_menor_sem_responsavel_e_recusado(self):
        resposta = self.client.post(reverse('novo_paciente'),
                                    self.dados(data_nascimento=self._nascimento(12)))
        self.assertEqual(Paciente.objetos.do(self.ana).count(), 0)
        self.assertContains(resposta, 'precisa de ao menos um responsável legal')

    def test_menor_com_responsavel_e_aceito(self):
        self.client.post(reverse('novo_paciente'), self.dados(
            data_nascimento=self._nascimento(12),
            responsaveis=[{'nome': 'Marta Prado', 'parentesco': 'mae',
                           'telefone': '(31) 99999-0000'}]))
        paciente = Paciente.objetos.do(self.ana).get()
        self.assertEqual(paciente.responsaveis.count(), 1)
        self.assertEqual(paciente.responsaveis.first().nome, 'Marta Prado')

    def test_adulto_nao_precisa_de_responsavel(self):
        self.client.post(reverse('novo_paciente'),
                         self.dados(data_nascimento=self._nascimento(30)))
        self.assertEqual(Paciente.objetos.do(self.ana).count(), 1)

    def test_dois_responsaveis_sao_permitidos(self):
        """Mãe e pai podem estar ambos cadastrados."""
        self.client.post(reverse('novo_paciente'), self.dados(
            data_nascimento=self._nascimento(10),
            responsaveis=[{'nome': 'Marta Prado', 'parentesco': 'mae'},
                          {'nome': 'Jorge Prado', 'parentesco': 'pai'}]))
        self.assertEqual(Paciente.objetos.do(self.ana).get().responsaveis.count(), 2)

    def test_a_exigencia_segue_a_data_enviada_e_nao_a_do_banco(self):
        """Corrigir a data de um adulto para uma de menor cobra na hora."""
        adulto = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Era Adulto',
            data_nascimento=date.today() - timedelta(days=30 * 365))
        resposta = self.client.post(
            reverse('editar_paciente', args=[adulto.pk]),
            self.dados(nome_completo='Era Adulto',
                       data_nascimento=self._nascimento(9)))
        self.assertContains(resposta, 'precisa de ao menos um responsável legal')
        adulto.refresh_from_db()
        self.assertEqual(adulto.data_nascimento.year,
                         (date.today() - timedelta(days=30 * 365)).year)

    def test_completar_18_anos_nao_invalida_o_registro(self):
        """Quem já tinha responsável continua válido depois de virar adulto."""
        self.client.post(reverse('novo_paciente'), self.dados(
            data_nascimento=self._nascimento(17),
            responsaveis=[{'nome': 'Marta Prado', 'parentesco': 'mae'}]))
        paciente = Paciente.objetos.do(self.ana).get()

        resposta = self.client.post(
            reverse('editar_paciente', args=[paciente.pk]),
            self.dados(nome_completo=paciente.nome_completo,
                       data_nascimento=self._nascimento(19)))
        self.assertRedirects(resposta, reverse('editar_paciente', args=[paciente.pk]))
        self.assertEqual(paciente.responsaveis.count(), 1,
                         'o responsável antigo continua no registro')

    def test_responsavel_nasce_no_escopo_do_psicologo(self):
        self.client.post(reverse('novo_paciente'), self.dados(
            data_nascimento=self._nascimento(8),
            responsaveis=[{'nome': 'Marta Prado', 'parentesco': 'mae'}]))
        responsavel = Paciente.objetos.do(self.ana).get().responsaveis.first()
        self.assertEqual(responsavel.psicologo, self.ana)


class InativarEReativar(BaseAutenticada):
    def setUp(self):
        super().setUp()
        self.paciente = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Joana Prado', status='ativo')

    def test_get_mostra_confirmacao_e_nao_inativa(self):
        resposta = self.client.get(reverse('inativar_paciente', args=[self.paciente.pk]))
        self.assertContains(resposta, 'Inativar Joana Prado?')
        self.paciente.refresh_from_db()
        self.assertEqual(self.paciente.status, 'ativo')

    def test_post_inativa(self):
        self.client.post(reverse('inativar_paciente', args=[self.paciente.pk]))
        self.paciente.refresh_from_db()
        self.assertEqual(self.paciente.status, 'inativo')

    def test_inativado_some_da_listagem_padrao(self):
        self.client.post(reverse('inativar_paciente', args=[self.paciente.pk]))
        nomes = [p.nome_completo for p in
                 self.client.get(reverse('pacientes')).context['pacientes']]
        self.assertNotIn('Joana Prado', nomes)

    def test_inativar_nao_apaga(self):
        """P21: ninguém apaga. O registro continua existindo."""
        self.client.post(reverse('inativar_paciente', args=[self.paciente.pk]))
        self.assertTrue(Paciente.todos.filter(pk=self.paciente.pk).exists())
        self.assertEqual(Paciente.objetos.do(self.ana).count(), 1)

    def test_reativar_volta_para_a_listagem(self):
        self.paciente.status = 'inativo'
        self.paciente.save()
        self.client.post(reverse('reativar_paciente', args=[self.paciente.pk]))
        self.paciente.refresh_from_db()
        self.assertEqual(self.paciente.status, 'ativo')

    def test_reativar_nao_duplica_cadastro(self):
        self.paciente.status = 'inativo'
        self.paciente.save()
        self.client.post(reverse('reativar_paciente', args=[self.paciente.pk]))
        self.assertEqual(Paciente.todos.filter(nome_completo='Joana Prado').count(), 1)

    def test_nao_inativo_paciente_de_outro_psicologo(self):
        dele = Paciente.todos.create(
            psicologo=self.bruno, nome_completo='Do Bruno', status='ativo')
        self.assertEqual(
            self.client.post(reverse('inativar_paciente', args=[dele.pk])).status_code, 404)
        dele.refresh_from_db()
        self.assertEqual(dele.status, 'ativo')
