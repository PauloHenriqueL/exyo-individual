"""A lista de pacientes como tela de trabalho: prontuários, agenda e gravação.

Cada teste faz o caminho com cliques de verdade — foi um clique que não
chegava ao botão ("Escrever prontuário") que motivou este arquivo.
"""

import re
from datetime import date, timedelta
from decimal import Decimal

from playwright.sync_api import expect

from agenda.models import Sessao
from financeiro.models import ContaAReceber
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

    def test_gravar_audio_soma_ao_relato_numa_caixa_so(self):
        registro = servicos.criar_registro(self.ana, self.maria, date.today())
        self.entrar()
        self.abrir(f'/prontuario/{registro.pk}/')
        # Uma caixa só de relato — as cinco perguntas saíram.
        relato = self.pagina.locator('[name=relato]')
        expect(relato).to_have_count(1)
        expect(self.pagina.locator('[name^=pergunta_]')).to_have_count(0)
        botao = self.pagina.get_by_role('button', name='Gravar áudio')
        expect(botao).to_have_count(1)
        # Microfone, e não o joinha de "presente" que estava aqui.
        expect(botao.locator('svg path').first).to_have_attribute(
            'd', re.compile(r'^M168,64v64'))

        relato.fill('Digitado antes de gravar.')
        self.pagina.wait_for_function('window.Alpine !== undefined')
        botao.click()
        parar = self.pagina.get_by_role('button', name='Parar')
        expect(parar).to_be_visible()
        self.pagina.wait_for_timeout(600)   # meio segundo de áudio de verdade
        parar.click()
        # O que foi falado soma ao que já estava digitado; não substitui.
        expect(relato).to_have_value(
            re.compile(r'^Digitado antes de gravar\.\n\[transcrição simulada'))
        expect(self.pagina.get_by_text('Transcrição simulada')).to_be_visible()
        self.conferir_que_cabe_na_tela()
        self.foto('relato-com-audio')

        self.pagina.get_by_role('button', name='Gerar prontuário com IA').click()
        expect(self.pagina.locator('[name=evolucao]')).to_have_value(
            re.compile('Digitado antes de gravar'))
        registro.refresh_from_db()
        self.assertEqual(registro.estado, RegistroDeSessao.SINTETIZADO)

    def test_registrar_tres_consultas_realizadas_de_uma_vez(self):
        self.ana.valor_sessao_padrao = Decimal('250.00')
        self.ana.save()
        self.entrar()
        self.linha_da_maria().get_by_role(
            'link', name='Agendar sessão com Maria Silva').click()
        self.pagina.get_by_role('link', name='Registrar consultas realizadas').click()
        expect(self.pagina).to_have_title('Registrar consultas realizadas — Exyo individual')
        # O paciente veio da tela de agendar.
        expect(self.pagina.locator('[name=paciente]')).to_have_value(str(self.maria.pk))

        self.pagina.wait_for_function('window.Alpine !== undefined')
        quantas = self.pagina.get_by_label('Quantas consultas foram?')
        quantas.fill('3')
        quantas.blur()
        consultas = self.pagina.get_by_role('region', name=re.compile('^Consulta'))
        expect(consultas).to_have_count(3)

        dias = [date.today() - timedelta(days=d) for d in (9, 6, 2)]
        for i, (dia, valor) in enumerate(zip(dias, ['250,00', '250,00', '100,00'])):
            bloco = consultas.nth(i)
            # O valor combinado já vem preenchido em cada consulta.
            expect(bloco.get_by_label('Valor da sessão')).to_have_value('250,00')
            bloco.get_by_label('Data').fill(dia.isoformat())
            bloco.get_by_label('Valor da sessão').fill(valor)
        consultas.nth(0).get_by_label('Prontuário').fill('Primeira: falou do trabalho.')
        consultas.nth(1).get_by_label('Prontuário').fill('Segunda: falou da família.')
        # A terceira é ditada.
        ultima = consultas.nth(2)
        ultima.get_by_role('button', name='Gravar áudio').click()
        self.pagina.wait_for_timeout(600)
        ultima.get_by_role('button', name='Parar').click()
        expect(ultima.get_by_label('Prontuário')).to_have_value(
            re.compile('transcrição simulada'))
        self.conferir_que_cabe_na_tela()
        self.foto('registrar-consultas')

        self.pagina.get_by_role('button', name='Salvar as 3 consultas').click()
        expect(self.pagina.get_by_role(
            'heading', name='Prontuários de Maria Silva')).to_be_visible()
        # A fila gera os três prontuários e a tela se recarrega limpa.
        expect(self.pagina).to_have_url(
            f'{self.live_server_url}/prontuario/paciente/{self.maria.pk}/registros/')
        for numero in (1, 2, 3):
            expect(self.pagina.get_by_role('link', name=f'Sessão nº {numero}')).to_be_visible()

        registros = list(RegistroDeSessao.todos.filter(psicologo=self.ana).order_by('numero_sessao'))
        self.assertEqual([r.data_sessao for r in registros], dias)
        self.assertEqual([r.estado for r in registros], [RegistroDeSessao.SINTETIZADO] * 3)
        self.assertIn('falou do trabalho', registros[0].evolucao)
        sessoes = list(Sessao.todos.filter(psicologo=self.ana).order_by('inicio'))
        self.assertEqual([s.status for s in sessoes], ['realizada'] * 3)
        self.assertEqual([s.valor for s in sessoes],
                         [Decimal('250.00'), Decimal('250.00'), Decimal('100.00')])
        self.assertEqual([r.sessao_id for r in registros], [s.pk for s in sessoes])
        self.assertEqual(
            sorted(ContaAReceber.todos.filter(psicologo=self.ana).values_list('valor', flat=True)),
            [Decimal('100.00'), Decimal('250.00'), Decimal('250.00')])

    def test_consulta_com_data_futura_e_recusada_sem_perder_o_que_foi_digitado(self):
        self.entrar()
        self.abrir(f'/consultas-realizadas/?paciente={self.maria.pk}')
        self.pagina.wait_for_function('window.Alpine !== undefined')
        bloco = self.pagina.get_by_role('region', name='Consulta 1')
        # O seletor não deixa escolher o futuro; quem digitar é barrado no servidor.
        bloco.get_by_label('Data').evaluate(
            "(campo, dia) => { campo.removeAttribute('max'); campo.value = dia;"
            " campo.dispatchEvent(new Event('input', {bubbles: true})) }",
            (date.today() + timedelta(days=3)).isoformat())
        bloco.get_by_label('Prontuário').fill('Não pode se perder.')
        self.pagina.get_by_role('button', name='Salvar a consulta').click()
        expect(self.pagina.get_by_text('Esta data ainda não chegou')).to_be_visible()
        expect(self.pagina.get_by_role('region', name='Consulta 1')
               .get_by_label('Prontuário')).to_have_value('Não pode se perder.')
        self.assertFalse(Sessao.todos.filter(psicologo=self.ana).exists())


    def test_lembretes_de_whatsapp_na_ficha_do_paciente(self):
        self.maria.celular = '(31) 96666-0000'
        self.maria.save()
        self.entrar()
        self.linha_da_maria().get_by_role('link', name='Abrir a ficha de Maria Silva').click()
        cartao = self.pagina.locator('section.cartao').filter(
            has=self.pagina.get_by_role('heading', name='Lembretes por WhatsApp'))
        expect(cartao.get_by_text('Falta a autorização')).to_be_visible()
        # As duas mensagens já vêm ligadas; só a autorização é do terapeuta.
        expect(cartao.get_by_label('Lembrete de sessão')).to_be_checked()
        expect(cartao.get_by_label('Aviso de pagamento')).to_be_checked()
        autorizou = cartao.get_by_label('O paciente autorizou receber mensagens por WhatsApp')
        expect(autorizou).not_to_be_checked()
        autorizou.check()
        self.conferir_que_cabe_na_tela()
        self.foto('lembretes-na-ficha')
        cartao.get_by_role('button', name='Salvar lembretes').click()

        expect(self.pagina).to_have_url(f'{self.live_server_url}/pacientes/{self.maria.pk}/')
        expect(self.pagina.get_by_text('Lembretes deste paciente atualizados.')).to_be_visible()
        expect(self.pagina.get_by_text('Autorizado em')).to_be_visible()
        self.maria.refresh_from_db()
        self.assertEqual(self.maria.whatsapp_consentimento_em, date.today())
        self.assertTrue(self.maria.whatsapp_lembrete_sessao)
        self.assertTrue(self.maria.whatsapp_aviso_pagamento)


    def test_configuracoes_fica_no_menu_do_nome(self):
        self.entrar()
        barra = self.pagina.get_by_role('navigation', name='Navegação principal')
        expect(barra.get_by_role('link', name='Configurações')).to_have_count(0)
        self.pagina.wait_for_function('window.Alpine !== undefined')
        self.pagina.get_by_role('button', name='Conta de Ana Souza').click()
        link = self.pagina.locator('#conta-painel').get_by_role('link', name='Configurações')
        expect(link).to_be_visible()
        expect(link.locator('svg path')).to_have_count(1)   # a engrenagem
        self.pagina.wait_for_timeout(500)   # fim da animação de entrada
        self.foto('menu-da-conta')
        link.click()
        expect(self.pagina).to_have_title(re.compile('^Configurações'))

    def test_botao_do_google_agenda_no_topo_da_agenda(self):
        self.entrar()
        self.ir_pelo_menu('Agenda')
        botao = self.pagina.get_by_role('button', name='Conectar ao Google Agenda')
        expect(botao).to_be_visible()
        self.conferir_que_cabe_na_tela()
        self.pagina.wait_for_timeout(500)   # fim da animação de entrada
        self.foto('agenda-com-google')
        botao.click()
        # No teste a integração está desligada: a tela diz isso, sem fingir.
        expect(self.pagina.get_by_text('ainda não está ligada neste servidor')).to_be_visible()


class NoComputador(HubDoPaciente, TesteDeTela):
    pass


class NoCelular(HubDoPaciente, TesteDeTela):
    largura, altura = 390, 844
    celular = True
