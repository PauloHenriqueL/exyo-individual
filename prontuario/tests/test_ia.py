"""As regras em volta da IA: o que sai da máquina, quanto se usa e quem liga.

Em ordem de gravidade: **nenhum nome de paciente conhecido vai à OpenAI**; a
síntese respeita o teto do mês; o texto que veio da IA é marcado como rascunho
a revisar; e, com a opção desligada, nada é enviado. Nada aqui chama a OpenAI.
"""

import json
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from pacientes.models import Paciente, ResponsavelLegal
from pacientes.servicos import abrir_caso
from prontuario import ia, servicos
from prontuario.models import Origem, RegistroDeSessao, VersaoProntuario

from .test_prontuario import Base


class Anonimizacao(SimpleTestCase):
    def test_tira_o_nome_inteiro_e_cada_parte_dele(self):
        texto = 'Maria Clara Souza chegou atrasada; Maria falou da mãe, e Souza é o sobrenome do pai.'
        limpo = ia.anonimizar(texto, nomes=['Maria Clara Souza'])
        for pedaco in ('Maria', 'Clara', 'Souza'):
            self.assertNotIn(pedaco, limpo)
        self.assertIn('chegou atrasada', limpo)

    def test_o_nome_inteiro_vira_um_substituto_so(self):
        """Trocar parte por parte deixaria três marcas emendadas onde havia um nome."""
        limpo = ia.anonimizar('Falei com Ana Ribeiro ontem.', nomes=['Ana Ribeiro'])
        self.assertEqual(limpo, 'Falei com [nome omitido] ontem.')

    def test_ignora_acento_porque_a_transcricao_erra_acento_o_tempo_todo(self):
        for escrito in ('Antônio', 'ANTONIO', 'Antonio'):
            with self.subTest(escrito=escrito):
                limpo = ia.anonimizar(f'o paciente {escrito} disse', nomes=['Antônio'])
                self.assertEqual(limpo, 'o paciente [nome omitido] disse')

    def test_nome_que_tambem_e_palavra_comum_so_sai_com_inicial_maiuscula(self):
        """Achado real do sistema de origem: uma paciente chamada Vitória tinha
        o relato corrompido — "contou uma vitória no trabalho" chegava ao
        modelo como "contou uma [nome omitido] no trabalho", em silêncio."""
        casos = [
            ('Vitória Campos', 'A Vitória contou uma vitória e falou dos campos do avô.',
             'A [nome omitido] contou uma vitória e falou dos campos do avô.'),
            ('Rosa Leão', 'A Rosa ganhou uma rosa e tem coração de leão.',
             'A [nome omitido] ganhou uma rosa e tem coração de leão.'),
            ('Rafael Pinto', 'O Rafael desenhou um pinto.',
             'O [nome omitido] desenhou um pinto.'),
        ]
        for nome, antes, esperado in casos:
            with self.subTest(nome=nome):
                self.assertEqual(ia.anonimizar(antes, nomes=[nome]), esperado)

    def test_o_nome_composto_sai_mesmo_em_minuscula(self):
        """"vitória campos" em sequência não é frase de ninguém."""
        self.assertEqual(
            ia.anonimizar('falei com vitória campos ontem', nomes=['Vitória Campos']),
            'falei com [nome omitido] ontem')

    def test_dobrar_acento_nao_muda_o_tamanho_do_texto(self):
        """A busca é no texto sem acento e o recorte no original: um caractere
        a mais (a ligadura "ﬁ" vira "fi") desalinharia tudo dali em diante."""
        for texto in ('ação', 'ﬁcou', 'coração ﬁel', 'Ana ﬁcou à toa'):
            with self.subTest(texto=texto):
                self.assertEqual(len(ia._sem_acento(texto)), len(texto))

    def test_o_texto_em_volta_do_nome_fica_intato_mesmo_com_ligadura(self):
        self.assertEqual(ia.anonimizar('Ana ﬁcou à toa hoje', nomes=['Ana']),
                         '[nome omitido] ﬁcou à toa hoje')

    def test_nao_come_pedaco_de_palavra_maior(self):
        limpo = ia.anonimizar('Ana trouxe ananás e falou de bananas.', nomes=['Ana'])
        self.assertEqual(limpo, '[nome omitido] trouxe ananás e falou de bananas.')

    def test_conectivo_e_pedaco_curto_ficam_de_fora(self):
        """Trocar "de" e "da" destruiria o texto e não esconderia ninguém."""
        limpo = ia.anonimizar('A paciente falou da escola e de casa.',
                              nomes=['Ana de Souza da Silva'])
        self.assertEqual(limpo, 'A paciente falou da escola e de casa.')

    def test_esconde_varios_nomes_de_uma_vez(self):
        limpo = ia.anonimizar('Bruno contou que Helena ligou.',
                              nomes=['Bruno Carvalho', 'Helena Castro'])
        self.assertEqual(limpo, '[nome omitido] contou que [nome omitido] ligou.')

    def test_o_substituto_pode_ser_outro(self):
        self.assertEqual(ia.anonimizar('Ana chegou.', nomes=['Ana'], substituto='a paciente'),
                         'a paciente chegou.')

    def test_texto_vazio_e_nome_vazio_nao_quebram(self):
        self.assertEqual(ia.anonimizar('', nomes=['Ana']), '')
        self.assertEqual(ia.anonimizar('nada a esconder', nomes=['', '  ', None]),
                         'nada a esconder')


class ComCasal(Base):
    """A Vitória (que usa o nome social Vivi) faz terapia individual e de
    casal com o Rafael; a mãe dela é a responsável legal."""

    RELATO = ('Vitória Campos Lima chegou atrasada. A Vivi contou uma vitória no '
              'trabalho e falou do Rafael; a mãe, Helena Castro, ligou depois. '
              'vitoria campos lima pediu para remarcar.')
    NOMES = ('Vitória Campos', 'Vivi', 'Rafael', 'Helena', 'Castro', 'Lima',
             'vitoria campos lima')

    def setUp(self):
        self.vitoria = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Vitória Campos Lima',
            nome_social='Vivi', usa_nome_social=True)
        self.rafael = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Rafael Pinto Lima')
        abrir_caso(self.ana, [self.vitoria, self.rafael], tipo='casal')
        ResponsavelLegal.todos.create(
            psicologo=self.ana, paciente=self.vitoria, nome='Helena Castro')
        self.registro = servicos.criar_registro(self.ana, self.vitoria, date.today())
        servicos.salvar_relato(self.registro, self.RELATO + ' Supervisão: Rafael.')
        servicos.salvar_ficha(self.ana, self.vitoria, demanda_inicial='Vitória busca terapia.',
                              objetivos='', encerramento='')


class NomesAEsconder(ComCasal):
    def test_o_paciente_quem_divide_atendimento_com_ele_e_os_responsaveis(self):
        self.assertEqual(
            set(servicos.nomes_a_esconder(self.ana, self.vitoria)),
            {'Vitória Campos Lima', 'Vivi', 'Rafael Pinto Lima', 'Helena Castro'})

    def test_paciente_sem_atendimento_em_comum_fica_de_fora(self):
        self.assertEqual(servicos.nomes_a_esconder(self.ana, self.paciente_ana),
                         ['Paciente da Ana'])


class OQueSaiDaMaquina(ComCasal):
    def test_o_contexto_da_sintese_nao_leva_nome_de_paciente(self):
        contexto = servicos._contexto_da_sintese(self.registro)
        enviado = json.dumps(contexto, ensure_ascii=False)
        for nome in self.NOMES:
            self.assertNotIn(nome, enviado)
        self.assertEqual(contexto['paciente_nome'], servicos.MARCA_DO_PACIENTE)
        self.assertEqual(contexto['demanda_inicial'], '[nome omitido] busca terapia.')
        # O que não é nome fica: o relato chega inteiro ao modelo.
        self.assertIn('contou uma vitória no trabalho', contexto['relato'])

    def test_a_mensagem_enviada_a_openai_nao_leva_nome_de_paciente(self):
        """O caminho real, com a OpenAI trocada por um objeto que só anota."""
        openai = MagicMock()
        escolha = MagicMock()
        escolha.message.content = (
            '### PRONTUÁRIO PSICOLÓGICO - REGISTRO DE EVOLUÇÃO\n'
            '- **Paciente:** [PACIENTE]\ncorpo\n'
            '### NOTAS CLÍNICAS PRIVATIVAS\nsupervisão')
        openai.chat.completions.create.return_value = MagicMock(
            choices=[escolha], model='modelo-de-teste')
        with patch('openai.OpenAI', return_value=openai):
            cliente = ia.ClienteOpenAI('chave', 'modelo-de-teste', 'transcritor')
        with patch('prontuario.ia.obter_cliente', return_value=cliente):
            servicos.sintetizar(self.registro)

        enviado = json.dumps(
            openai.chat.completions.create.call_args.kwargs['messages'], ensure_ascii=False)
        for nome in self.NOMES:
            self.assertNotIn(nome, enviado)
        self.assertIn('[nome omitido]', enviado)
        self.assertIn('Nome do Paciente: [PACIENTE]', enviado)

        # O nome volta por código, no texto que fica aqui dentro.
        self.registro.refresh_from_db()
        self.assertIn('- **Paciente:** Vivi', self.registro.evolucao)
        self.assertNotIn('[PACIENTE]', self.registro.evolucao)

    def test_o_que_fica_no_banco_nao_e_anonimizado(self):
        """A anonimização é do que sai: a resposta guardada continua como o
        psicólogo a escreveu."""
        servicos.sintetizar(self.registro)
        self.assertEqual(servicos.relato_de(self.registro), self.RELATO + ' Supervisão: Rafael.')


class ComRegistroDaAna(Base):
    def setUp(self):
        self.client.force_login(self.ana)
        self.registro = servicos.criar_registro(self.ana, self.paciente_ana, date.today())
        self.url = reverse('editar_registro', args=[self.registro.id])

    def sintetizar_outro(self, psicologo=None, paciente=None):
        registro = servicos.criar_registro(
            psicologo or self.ana, paciente or self.paciente_ana, date.today())
        return servicos.sintetizar(registro)


@override_settings(IA_SINTESES_POR_MES=2)
class TetoDoMes(ComRegistroDaAna):
    def test_conta_os_registros_sintetizados_neste_mes_por_esta_conta(self):
        self.bia.usa_ia_no_prontuario = True
        self.sintetizar_outro()
        antigo = self.sintetizar_outro()
        RegistroDeSessao.todos.filter(pk=antigo.pk).update(
            sintetizado_em=timezone.now() - timedelta(days=40))
        self.sintetizar_outro(self.bia, self.paciente_bia)
        self.assertEqual(servicos.sinteses_no_mes(self.ana), 1)
        self.assertFalse(servicos.passou_do_teto(self.ana))

    def test_passou_do_teto_a_tela_avisa_e_a_sintese_nao_roda(self):
        self.sintetizar_outro()
        self.sintetizar_outro()
        self.assertTrue(servicos.passou_do_teto(self.ana))

        self.assertContains(self.client.get(self.url), 'limite de 2 sínteses')
        with patch('prontuario.ia.obter_cliente') as cliente:
            resposta = self.client.post(
                self.url, {'acao': 'sintetizar', 'relato': 'Relato.'}, follow=True)
        cliente.assert_not_called()
        self.assertContains(resposta, 'limite de 2 sínteses')
        self.registro.refresh_from_db()
        self.assertEqual((self.registro.estado, self.registro.evolucao),
                         (RegistroDeSessao.RASCUNHO, ''))
        # O que foi digitado não se perde.
        self.assertEqual(servicos.relato_de(self.registro), 'Relato.')

    def test_escrever_a_mao_continua_depois_do_teto(self):
        self.sintetizar_outro()
        self.sintetizar_outro()
        self.client.post(self.url, {'acao': 'assinar', 'evolucao': 'Escrita à mão.'})
        versao = VersaoProntuario.objetos.do(self.ana).get()
        self.assertEqual((versao.evolucao, versao.origem), ('Escrita à mão.', Origem.MAO))

    def test_abaixo_do_teto_a_tela_nao_avisa(self):
        self.sintetizar_outro()
        self.assertNotContains(self.client.get(self.url), 'limite de 2 sínteses')

    @override_settings(IA_SINTESES_POR_MES=0)
    def test_zero_desliga_o_teto(self):
        for _ in range(3):
            self.sintetizar_outro()
        self.assertFalse(servicos.passou_do_teto(self.ana))


class RodapeDeIA(ComRegistroDaAna):
    """A marca de "rascunho gerado com apoio de IA" fica na tela, e não no
    texto: o que se assina e se entrega não pode sair pedindo revisão."""

    MARCA = 'Rascunho gerado com apoio de IA'

    def test_o_rascunho_sintetizado_mostra_a_marca_na_tela_e_nao_no_texto(self):
        self.client.post(self.url, {'acao': 'sintetizar', 'relato': 'Relato.'})
        tela = self.client.get(self.url)
        self.assertContains(tela, self.MARCA)
        self.assertContains(tela, 'Revise antes de assinar.')
        self.registro.refresh_from_db()
        self.assertEqual(self.registro.origem, Origem.IA)
        for texto in (self.registro.evolucao, self.registro.notas_privativas):
            self.assertNotIn('apoio de IA', texto)

    def test_editar_o_rascunho_nao_tira_a_marca(self):
        self.client.post(self.url, {'acao': 'sintetizar', 'relato': 'Relato.'})
        self.client.post(self.url, {'acao': 'salvar_revisao', 'evolucao': 'Revisto.'})
        self.assertContains(self.client.get(self.url), self.MARCA)

    def test_assinado_a_marca_some_e_a_versao_guarda_a_origem(self):
        self.client.post(self.url, {'acao': 'sintetizar', 'relato': 'Relato.'})
        self.client.post(self.url, {'acao': 'assinar', 'evolucao': 'Revisto e assinado.'})
        tela = self.client.get(self.url)
        self.assertNotContains(tela, self.MARCA)
        self.assertContains(tela, 'Gerado com apoio de IA')  # no histórico de versões
        versao = VersaoProntuario.objetos.do(self.ana).get()
        self.assertEqual((versao.evolucao, versao.origem), ('Revisto e assinado.', Origem.IA))

    def test_texto_escrito_a_mao_nao_leva_a_marca(self):
        self.client.post(self.url, {'acao': 'salvar_revisao', 'evolucao': 'À mão.'})
        self.assertNotContains(self.client.get(self.url), self.MARCA)


class OpcaoDeIA(Base):
    """`usa_ia_no_prontuario`: a Ana ligou; a Bia, não."""

    def abrir(self, psicologo, paciente):
        self.client.force_login(psicologo)
        registro = servicos.criar_registro(psicologo, paciente, date.today())
        return registro, reverse('editar_registro', args=[registro.id])

    def test_ligada_a_tela_oferece_audio_e_sintese(self):
        _, url = self.abrir(self.ana, self.paciente_ana)
        tela = self.client.get(url)
        for trecho in ('Gravar áudio', 'Gerar prontuário com IA', 'name="relato"', 'name="evolucao"'):
            self.assertContains(tela, trecho)

    def test_desligada_a_tela_so_tem_a_evolucao_para_escrever(self):
        _, url = self.abrir(self.bia, self.paciente_bia)
        tela = self.client.get(url)
        for trecho in ('Gravar áudio', 'Gerar prontuário com IA', 'name="relato"'):
            self.assertNotContains(tela, trecho)
        self.assertContains(tela, 'name="evolucao"')
        self.assertContains(tela, 'Assinar')

    def test_desligada_escreve_a_mao_e_assina(self):
        registro, url = self.abrir(self.bia, self.paciente_bia)
        self.client.post(url, {'acao': 'assinar', 'evolucao': 'Evolução escrita à mão.'})
        versao = registro.versoes.get()
        self.assertEqual((versao.evolucao, versao.origem), ('Evolução escrita à mão.', Origem.MAO))

    def test_desligada_o_servidor_nao_manda_nada_a_ia(self):
        """A recusa é do serviço, e não só da tela que esconde o botão."""
        registro, url = self.abrir(self.bia, self.paciente_bia)
        audio = SimpleUploadedFile('x.webm', b'bytes-de-audio', content_type='audio/webm')
        with patch('prontuario.ia.obter_cliente') as cliente:
            sintese = self.client.post(url, {'acao': 'sintetizar', 'relato': 'Relato.'},
                                       follow=True)
            transcricao = self.client.post(reverse('transcrever_audio'), {'audio': audio})
        cliente.assert_not_called()
        self.assertContains(sintese, 'escrita assistida está desligada')
        self.assertEqual(transcricao.status_code, 400)
        registro.refresh_from_db()
        self.assertEqual((registro.estado, registro.evolucao, registro.origem),
                         (RegistroDeSessao.RASCUNHO, '', Origem.MAO))


class EstadoTrabalhando(ComRegistroDaAna):
    def test_os_botoes_demorados_avisam_que_estao_trabalhando(self):
        """O comportamento é do navegador; aqui fica garantido que a tela leva
        a trava contra o segundo clique e o texto de espera."""
        tela = self.client.get(self.url)
        for trecho in ('Gerando… pode levar até 2 minutos', 'Transcrevendo…',
                       'if (trabalhando || transcrevendo) { $event.preventDefault(); return }',
                       ':aria-busy="trabalhando === \'sintetizar\'"'):
            self.assertContains(tela, trecho)


class FidelidadeAoRelato(SimpleTestCase):
    """A síntese organiza o que o psicólogo relatou; o que ficou em branco
    não pode virar conteúdo clínico inventado."""

    VAZIO = {'psicologo_nome': 'Ana', 'crp': '04/1', 'paciente_nome': '[PACIENTE]',
             'numero_sessao': 2, 'data_sessao': '02/12/2026', 'modalidade': 'Online'}

    def test_o_pedido_nao_leva_conteudo_generico_no_lugar_do_que_faltou(self):
        pedido = ia._montar_conteudo_do_usuario({**self.VAZIO, 'relato': 'Medo de audiência.'})
        self.assertIn('Medo de audiência.', pedido)
        for generico in ['Psicologia Clínica', 'Acompanhamento clínico',
                         'Promover saúde mental']:
            with self.subTest(generico=generico):
                self.assertNotIn(generico, pedido)
        self.assertNotIn('Não informado', pedido)
        self.assertIn('Não informado', ia._montar_conteudo_do_usuario(self.VAZIO))

    def test_a_instrucao_proibe_inventar_e_nao_deixa_campo_sem_dado(self):
        self.assertIn('NUNCA invente', ia.SYSTEM_PROMPT)
        self.assertIn(ia.NAO_REGISTRADO, ia.SYSTEM_PROMPT)
        self.assertNotIn('[Frequência]', ia.SYSTEM_PROMPT)

    def test_o_cliente_falso_tambem_nao_inventa(self):
        resultado = ia.ClienteFalso().sintetizar({**self.VAZIO, 'relato': 'Medo de audiência.'})
        self.assertIn('Medo de audiência.', resultado.evolucao)
        self.assertIn(ia.NAO_REGISTRADO, ia.ClienteFalso().sintetizar(self.VAZIO).evolucao)
        self.assertIn(ia.NAO_REGISTRADO, resultado.notas_privativas)
        self.assertNotIn('engajamento', resultado.evolucao)
