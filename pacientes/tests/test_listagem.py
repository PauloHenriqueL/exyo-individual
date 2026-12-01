"""PAC-01 — listagem com filtro e busca, e o isolamento entre psicólogos."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from pacientes.models import Paciente
from pacientes.servicos import definir_cobranca

Psicologo = get_user_model()


class BaseComPacientes(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'))
        cls.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')

        cls.jose = Paciente.todos.create(
            psicologo=cls.ana, nome_completo='José Álvaro Nogueira', status='ativo')
        cls.maria = Paciente.todos.create(
            psicologo=cls.ana, nome_completo='Maria Conceição', status='espera',
            modalidade='online')
        cls.antigo = Paciente.todos.create(
            psicologo=cls.ana, nome_completo='Carlos Antigo', status='inativo')
        cls.do_bruno = Paciente.todos.create(
            psicologo=cls.bruno, nome_completo='Paciente do Bruno', status='ativo')


class BuscaEFiltro(BaseComPacientes):
    def setUp(self):
        self.client.force_login(self.ana)

    def test_padrao_mostra_so_os_ativos(self):
        nomes = self._nomes()
        self.assertIn('José Álvaro Nogueira', nomes)
        self.assertNotIn('Maria Conceição', nomes)
        self.assertNotIn('Carlos Antigo', nomes)

    def _nomes(self, **params):
        resposta = self.client.get(reverse('pacientes'), params)
        return [p.nome_completo for p in resposta.context['pacientes']]

    def test_filtro_por_status(self):
        self.assertEqual(self._nomes(status='espera'), ['Maria Conceição'])
        self.assertEqual(self._nomes(status='inativo'), ['Carlos Antigo'])
        self.assertEqual(len(self._nomes(status='todos')), 3)

    def test_busca_ignora_acento(self):
        """Quem digita com pressa entre sessões escreve 'Jose', não 'José'."""
        self.assertEqual(self._nomes(busca='Jose', status='todos'),
                         ['José Álvaro Nogueira'])
        self.assertEqual(self._nomes(busca='Conceicao', status='todos'),
                         ['Maria Conceição'])

    def test_busca_ignora_maiuscula(self):
        self.assertEqual(self._nomes(busca='NOGUEIRA', status='todos'),
                         ['José Álvaro Nogueira'])

    def test_busca_por_trecho_do_meio(self):
        self.assertEqual(self._nomes(busca='Álvaro', status='todos'),
                         ['José Álvaro Nogueira'])

    def test_busca_sem_resultado_nao_quebra(self):
        resposta = self.client.get(reverse('pacientes'), {'busca': 'zzz', 'status': 'todos'})
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, 'Nenhum paciente encontrado')

    def test_contagem_por_status(self):
        contagem = self.client.get(reverse('pacientes')).context['contagem']
        self.assertEqual(contagem, {'ativo': 1, 'espera': 1, 'inativo': 1})

    def test_a_listagem_nao_faz_query_em_laco(self):
        # Sessão, usuário, assinatura, listagem e contagem, mais as quatro do
        # papel do banco (savepoint, assumir, devolver, liberar). Número fixo:
        # se virar 8 + N, alguém introduziu consulta dentro do laço do template.
        with self.assertNumQueries(9):
            resposta = self.client.get(reverse('pacientes'), {'status': 'todos'})
            list(resposta.context['pacientes'])


class Isolamento(BaseComPacientes):
    def test_nao_vejo_paciente_de_outro_psicologo(self):
        self.client.force_login(self.ana)
        nomes = [p.nome_completo for p in
                 self.client.get(reverse('pacientes'), {'status': 'todos'}).context['pacientes']]
        self.assertNotIn('Paciente do Bruno', nomes)

    def test_o_escopo_separa_de_verdade(self):
        self.assertEqual(Paciente.objetos.do(self.ana).count(), 3)
        self.assertEqual(Paciente.objetos.do(self.bruno).count(), 1)

    def test_autocomplete_tambem_respeita_o_dono(self):
        self.client.force_login(self.ana)
        dados = self.client.get(reverse('busca'), {'q': 'Paciente'}).json()
        self.assertEqual(dados['resultados'], [])

    def test_lista_exige_login(self):
        self.client.logout()
        resposta = self.client.get(reverse('pacientes'))
        self.assertEqual(resposta.status_code, 302)


class RegrasDoPaciente(BaseComPacientes):
    def test_nome_social_vence_quando_marcado(self):
        p = Paciente(nome_completo='João da Silva', nome_social='Joana',
                     usa_nome_social=True)
        self.assertEqual(p.nome_de_tratamento, 'Joana')

    def test_nome_social_sem_marcacao_nao_vence(self):
        p = Paciente(nome_completo='João da Silva', nome_social='Joana',
                     usa_nome_social=False)
        self.assertEqual(p.nome_de_tratamento, 'João da Silva')

    def test_rotulo_marca_online(self):
        self.assertEqual(self.maria.rotulo, '(On) Maria Conceição')
        self.assertEqual(self.jose.rotulo, 'José Álvaro Nogueira')

    def test_valor_herda_do_consultorio(self):
        caso = self.jose.caso_individual
        self.assertIsNone(caso.condicao_em().valor)
        self.assertEqual(caso.valor_da_sessao(), Decimal('200.00'))

    def test_valor_proprio_vence_o_padrao(self):
        caso = self.jose.caso_individual
        definir_cobranca(caso, valor=Decimal('250.00'))
        self.assertEqual(caso.valor_da_sessao(), Decimal('250.00'))

    def test_cor_do_avatar_e_estavel(self):
        """Mesma cor entre ambientes: cor mudando é lido como bug."""
        primeira = self.jose.cor_avatar
        outro = Paciente.todos.create(
            psicologo=self.ana, nome_completo='José Álvaro Nogueira')
        self.assertEqual(primeira, outro.cor_avatar)

    def test_cpf_invalido_e_recusado(self):
        p = Paciente(psicologo=self.ana, nome_completo='Teste', cpf='123.456.789-00')
        with self.assertRaises(ValidationError):
            p.full_clean()

    def test_cpf_valido_passa(self):
        p = Paciente(psicologo=self.ana, nome_completo='Teste', cpf='529.982.247-25')
        p.full_clean()

    def test_cpf_duplicado_no_mesmo_psicologo_e_recusado(self):
        Paciente.todos.create(psicologo=self.ana, nome_completo='A', cpf='52998224725')
        with self.assertRaises(Exception):
            Paciente.todos.create(psicologo=self.ana, nome_completo='B', cpf='52998224725')

    def test_cpf_igual_em_psicologos_diferentes_e_permitido(self):
        Paciente.todos.create(psicologo=self.ana, nome_completo='A', cpf='52998224725')
        Paciente.todos.create(psicologo=self.bruno, nome_completo='B', cpf='52998224725')

    def test_varios_pacientes_sem_cpf_sao_permitidos(self):
        """A restrição de unicidade ignora o CPF em branco."""
        Paciente.todos.create(psicologo=self.ana, nome_completo='Sem CPF 1')
        Paciente.todos.create(psicologo=self.ana, nome_completo='Sem CPF 2')
