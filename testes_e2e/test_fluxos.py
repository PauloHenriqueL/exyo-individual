"""Os fluxos principais, no computador e no celular.

Os nomes levam o número da entrega (`E07`, `E08`…) de `demandas.md`; os sem
número são do sistema base.
"""

from datetime import date

from playwright.sync_api import expect

from financeiro.models import ContaAReceber
from pacientes.models import Caso, Desfecho
from pacientes.servicos import abrir_caso

from .base import TesteDeTela


class Fluxos:
    def test_entrar_e_ver_as_sessoes_do_dia(self):
        self.sessao(self.maria.caso_individual, dias=0, hora=10)
        self.entrar()
        expect(self.pagina.get_by_role('link', name='Maria Silva', exact=True)).to_be_visible()
        self.conferir_que_cabe_na_tela()
        self.foto('painel')

    def test_o_menu_leva_a_cada_secao(self):
        self.entrar()
        for rotulo, titulo in [('Pacientes', 'Pacientes'), ('Agenda', 'Agenda'),
                               ('Financeiro', 'Financeiro'), ('Prontuário', 'Prontuário'),
                               ('Relatórios', 'Relatórios')]:
            with self.subTest(secao=rotulo):
                self.ir_pelo_menu(rotulo)
                expect(self.pagina).to_have_title(f'{titulo} — Exyo individual')
                self.conferir_que_cabe_na_tela()
                self.foto(rotulo.lower())

    def test_pontuar_a_frequencia_gera_a_conta(self):
        sessao = self.sessao(self.maria.caso_individual, dias=-1)
        self.entrar()
        self.abrir(f'/pacientes/{self.maria.pk}/historico/')
        self.pagina.get_by_label('Frequência da sessão').select_option('realizada')
        expect(self.pagina.get_by_text('Frequência registrada')).to_be_visible()
        self.conferir_que_cabe_na_tela()

        conta = ContaAReceber.todos.get(caso=sessao.caso)
        self.assertEqual(str(conta.valor), '200.00')
        self.ir_pelo_menu('Financeiro')
        expect(self.pagina.get_by_text('Maria Silva').first).to_be_visible()

    def test_E07_atendimento_de_casal_do_cadastro_a_agenda(self):
        self.entrar()
        self.abrir('/atendimentos/')
        self.pagina.get_by_role('link', name='Novo atendimento coletivo').first.click()
        self.pagina.get_by_label('Tipo').select_option('casal')
        self.pagina.get_by_role('checkbox', name='Maria Silva').check()
        self.pagina.get_by_role('checkbox', name='João Silva').check()
        self.pagina.get_by_label('Valor da sessão').fill('320,00')
        self.pagina.get_by_role('button', name='Salvar').click()

        expect(self.pagina.get_by_role('heading', name='João Silva e Maria Silva')).to_be_visible()
        self.conferir_que_cabe_na_tela()
        self.foto('atendimento-de-casal')
        casal = Caso.objetos.do(self.ana).coletivos().get()

        self.pagina.get_by_role('link', name='Agendar').click()
        expect(self.pagina.get_by_label('Paciente ou atendimento')).to_have_value(str(casal.pk))
        self.pagina.get_by_label('Data').fill(date.today().isoformat())
        self.pagina.get_by_label('Hora').fill('15:00')
        self.pagina.locator('form').get_by_role('button', name='Agendar').click()
        expect(self.pagina.get_by_text('marcada')).to_be_visible()
        self.assertEqual(str(casal.sessoes.get().valor), '320.00')

    def test_E08_encerrar_e_retomar_o_atendimento(self):
        self.entrar()
        self.abrir(f'/pacientes/{self.maria.pk}/')
        self.pagina.get_by_role('link', name='Encerrar atendimento').click()
        self.pagina.get_by_label('Desfecho').select_option('alta')
        self.pagina.get_by_label('Iniciativa').select_option('psicologo')
        self.pagina.get_by_label('Motivo').fill('Objetivos alcançados.')
        self.foto('encerrar-atendimento')
        self.pagina.get_by_role('button', name='Encerrar atendimento').click()

        expect(self.pagina.get_by_text('Alta ·')).to_be_visible()
        self.conferir_que_cabe_na_tela()
        self.maria.refresh_from_db()
        self.assertEqual(self.maria.status, 'inativo')

        self.pagina.get_by_role('button', name='Retomar atendimento').click()
        expect(self.pagina.get_by_text('voltou a ser atendido')).to_be_visible()
        self.assertIsNotNone(Desfecho.todos.get().retomado_em)

    def test_E05_a_aba_acessos_mostra_a_trilha(self):
        self.entrar()
        self.abrir(f'/pacientes/{self.maria.pk}/')
        self.pagina.get_by_role('navigation', name='Seções do paciente') \
            .get_by_role('link', name='Acessos').click()
        expect(self.pagina.get_by_text('Visualizou · Paciente')).to_be_visible()
        self.conferir_que_cabe_na_tela()
        self.foto('acessos')

    def test_E06_nao_se_ve_paciente_de_outro_psicologo(self):
        from django.contrib.auth import get_user_model
        from pacientes.models import Paciente
        bruno = get_user_model().objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        dele = Paciente.todos.create(psicologo=bruno, nome_completo='Paciente do Bruno')
        abrir_caso(bruno, [dele, Paciente.todos.create(
            psicologo=bruno, nome_completo='Outro do Bruno')], tipo='casal')

        self.entrar()
        self.ir_pelo_menu('Pacientes')
        expect(self.pagina.get_by_text('Maria Silva')).to_be_visible()
        expect(self.pagina.get_by_text('Paciente do Bruno')).to_have_count(0)
        # Pela API do contexto (mesmos cookies), e não navegando: um 404 na
        # barra de endereço vira erro no console, que o `tearDown` reprova.
        resposta = self.pagina.context.request.get(
            f'{self.live_server_url}/pacientes/{dele.pk}/')
        self.assertEqual(resposta.status, 404)


class NoComputador(Fluxos, TesteDeTela):
    largura, altura = 1440, 900


class NoCelular(Fluxos, TesteDeTela):
    largura, altura, celular = 390, 844, True
