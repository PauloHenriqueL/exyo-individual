"""A lista de pacientes como tela de trabalho: prontuários, agenda e gravação.

Cada teste faz o caminho com cliques de verdade — foi um clique que não
chegava ao botão ("Escrever prontuário") que motivou este arquivo.
"""

import re
from datetime import date, timedelta
from decimal import Decimal

from playwright.sync_api import expect

from agenda.models import Sessao
from prontuario import servicos
from prontuario.models import RegistroDeSessao

from .base import TesteDeTela


class HubDoPaciente:
    def linha_da_maria(self):
        return self.pagina.get_by_role('row').filter(has_text='Maria Silva')

    def test_entrar_mostra_os_pacientes_com_as_tres_acoes(self):
        self.entrar()
        expect(self.pagina.get_by_role('heading', name='Pacientes', level=1)).to_be_visible()
        # O painel saiu: nem a tela, nem o item de menu.
        expect(self.pagina.get_by_role('link', name='Painel')).to_have_count(0)
        linha = self.linha_da_maria()
        for acao in ['Prontuários de Maria Silva', 'Agendar sessão com Maria Silva',
                     'Abrir a ficha de Maria Silva']:
            with self.subTest(acao=acao):
                expect(linha.get_by_role('link', name=acao)).to_have_count(1)
        self.conferir_que_cabe_na_tela()
        self.foto('hub-pacientes')

    def test_ficha_abre_pelo_botao(self):
        self.entrar()
        self.linha_da_maria().get_by_role('link', name='Abrir a ficha de Maria Silva').click()
        expect(self.pagina).to_have_url(
            f'{self.live_server_url}/pacientes/{self.maria.pk}/')

    def test_escrever_prontuario_de_sessao_que_ja_ocorreu(self):
        sessao = self.sessao(self.maria.caso_individual, dias=-2)
        self.sessao(self.maria.caso_individual, dias=3)   # futura: não é para aparecer
        self.entrar()
        self.linha_da_maria().get_by_role('link', name='Prontuários de Maria Silva').click()

        expect(self.pagina.get_by_role(
            'heading', name='Prontuários de Maria Silva')).to_be_visible()
        expect(self.pagina.get_by_role('heading', name='Sessões a registrar')).to_be_visible()
        botoes = self.pagina.get_by_role('button', name=re.compile('Escrever prontuário'))
        expect(botoes).to_have_count(1)
        self.conferir_que_cabe_na_tela()
        self.foto('prontuarios-do-paciente')

        botoes.click()
        expect(self.pagina).to_have_title('Registro de sessão — Exyo individual')
        expect(self.pagina.get_by_role('heading', name='Sessão nº 1')).to_be_visible()
        registro = RegistroDeSessao.todos.get(psicologo=self.ana)
        self.assertEqual(registro.sessao_id, sessao.pk)
        self.assertEqual(registro.paciente_id, self.maria.pk)
        self.assertEqual(registro.data_sessao, date.today() - timedelta(days=2))

        self.pagina.locator('[name=evolucao]').fill('Evolução escrita pelo teste.')
        self.pagina.get_by_role('button', name='Salvar rascunho').click()
        expect(self.pagina.locator('[name=evolucao]')).to_have_value(
            'Evolução escrita pelo teste.')

        # De volta à tela do paciente: o registro está na lista, com a data,
        # e a sessão saiu das pendentes.
        self.abrir(f'/prontuario/paciente/{self.maria.pk}/registros/')
        expect(self.pagina.get_by_role('link', name='Sessão nº 1')).to_be_visible()
        expect(self.pagina.get_by_text(
            (date.today() - timedelta(days=2)).strftime('%d/%m/%Y'))).to_be_visible()
        expect(self.pagina.get_by_text('Rascunho')).to_be_visible()
        expect(self.pagina.get_by_role('heading', name='Sessões a registrar')).to_have_count(0)
        self.pagina.get_by_role('link', name='Sessão nº 1').click()
        expect(self.pagina).to_have_title('Registro de sessão — Exyo individual')

    def test_novo_registro_ja_vem_com_o_paciente(self):
        self.entrar()
        self.abrir(f'/prontuario/paciente/{self.maria.pk}/registros/')
        expect(self.pagina.get_by_text('Nenhum prontuário ainda')).to_be_visible()
        self.pagina.get_by_role('link', name='Novo registro').first.click()
        expect(self.pagina.locator('[name=paciente]')).to_have_value(str(self.maria.pk))
        self.pagina.get_by_role('button', name='Abrir registro').click()
        expect(self.pagina.get_by_role('heading', name='Sessão nº 1')).to_be_visible()

    def test_agendar_ja_traz_o_valor_da_sessao(self):
        self.entrar()
        self.linha_da_maria().get_by_role(
            'link', name='Agendar sessão com Maria Silva').click()
        expect(self.pagina).to_have_title('Agendar sessão — Exyo individual')
        caso, valor = self.pagina.locator('[name=caso]'), self.pagina.locator('[name=valor]')
        expect(caso).to_have_value(str(self.maria.caso_individual.pk))
        expect(valor).to_have_value('200,00')

        # Trocar o paciente recalcula o valor sem recarregar a página.
        valor.fill('')
        caso.select_option(str(self.joao.caso_individual.pk))
        expect(valor).to_have_value('200,00')
        self.conferir_que_cabe_na_tela()
        self.foto('agendar-com-valor')

        dia = date.today() + timedelta(days=7)
        self.pagina.locator('[name=data]').fill(dia.isoformat())
        self.pagina.locator('[name=hora]').fill('10:00')
        self.pagina.get_by_role('button', name='Agendar').click()
        expect(self.pagina).to_have_title('Agenda — Exyo individual')
        marcada = Sessao.todos.get(psicologo=self.ana)
        self.assertEqual(marcada.caso_id, self.joao.caso_individual.pk)
        self.assertEqual(marcada.valor, Decimal('200.00'))

    def test_gravar_audio_transcreve_para_o_campo(self):
        registro = servicos.criar_registro(self.ana, self.maria, date.today())
        self.entrar()
        self.abrir(f'/prontuario/{registro.pk}/')
        cartao = self.pagina.locator('section.cartao').filter(has_text='1. ')
        botao = cartao.get_by_role('button', name='Gravar áudio')
        # Microfone, e não o joinha de "presente" que estava aqui.
        expect(botao.locator('svg path').first).to_have_attribute(
            'd', re.compile(r'^M168,64v64'))
        self.pagina.wait_for_function('window.Alpine !== undefined')
        botao.click()
        parar = cartao.get_by_role('button', name='Parar')
        expect(parar).to_be_visible()
        expect(cartao.get_by_text('Gravando…')).to_be_visible()
        self.pagina.wait_for_timeout(600)   # meio segundo de áudio de verdade
        parar.click()

        campo = cartao.locator('textarea')
        expect(campo).to_have_value(re.compile('transcrição simulada'))
        expect(cartao.get_by_text('Transcrição simulada')).to_be_visible()
        expect(cartao.get_by_role('button', name='Gravar áudio')).to_be_enabled()
        self.foto('gravar-audio')

        self.pagina.get_by_role('button', name='Salvar respostas').click()
        expect(self.pagina.locator('[name=pergunta_1]')).to_have_value(
            re.compile('transcrição simulada'))


class NoComputador(HubDoPaciente, TesteDeTela):
    pass


class NoCelular(HubDoPaciente, TesteDeTela):
    largura, altura = 390, 844
    celular = True
