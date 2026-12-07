"""PRO-02: modelos do prontuário, isolamento entre psicólogos (FUND-05).

Sem tocar na OpenAI: aqui o alvo é o contrato do domínio — escopo por dono,
unicidade da numeração e a guarda por URL. Versões, ficha, anamnese e as
regras da IA têm arquivo próprio ao lado.
"""

from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from pacientes.models import Paciente
from prontuario import ia, servicos
from prontuario.models import (
    NUMEROS_DE_PERGUNTA, PERGUNTAS, RegistroDeSessao, RespostaPosSessao,
)

Psicologo = get_user_model()


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        # A escrita assistida nasce ligada; a Bia a desligou e escreve à mão.
        cls.ana = Psicologo.objects.create_user(
            'ana@exemplo.com', password='x-longa-123', nome_completo='Ana',
            usa_ia_no_prontuario=True)
        cls.bia = Psicologo.objects.create_user(
            'bia@exemplo.com', password='x-longa-123', nome_completo='Bia',
            usa_ia_no_prontuario=False)
        cls.paciente_ana = Paciente.todos.create(
            psicologo=cls.ana, nome_completo='Paciente da Ana')
        cls.paciente_bia = Paciente.todos.create(
            psicologo=cls.bia, nome_completo='Paciente da Bia')


class ModeloDoRegistro(Base):
    def test_numeracao_unica_por_paciente(self):
        RegistroDeSessao.todos.create(
            psicologo=self.ana, paciente=self.paciente_ana,
            numero_sessao=1, data_sessao=date.today())
        with self.assertRaises(IntegrityError):
            RegistroDeSessao.todos.create(
                psicologo=self.ana, paciente=self.paciente_ana,
                numero_sessao=1, data_sessao=date.today())

    def test_sao_cinco_perguntas_e_a_quinta_e_privativa(self):
        self.assertEqual(NUMEROS_DE_PERGUNTA, [1, 2, 3, 4, 5])
        self.assertTrue(PERGUNTAS[4]['privativa'])
        self.assertFalse(any(p['privativa'] for p in PERGUNTAS[:4]))


class Isolamento(Base):
    """FUND-05: o registro de um psicólogo é invisível ao outro."""

    def test_manager_escopa_por_dono(self):
        RegistroDeSessao.todos.create(
            psicologo=self.ana, paciente=self.paciente_ana,
            numero_sessao=1, data_sessao=date.today())
        self.assertEqual(RegistroDeSessao.objetos.do(self.ana).count(), 1)
        self.assertEqual(RegistroDeSessao.objetos.do(self.bia).count(), 0)

    def test_lista_so_mostra_os_proprios(self):
        RegistroDeSessao.todos.create(
            psicologo=self.ana, paciente=self.paciente_ana,
            numero_sessao=1, data_sessao=date.today())
        self.client.force_login(self.bia)
        resposta = self.client.get(reverse('prontuario'))
        self.assertEqual(resposta.status_code, 200)
        self.assertNotContains(resposta, 'Paciente da Ana')

    def test_editar_registro_de_outro_da_404(self):
        registro = RegistroDeSessao.todos.create(
            psicologo=self.ana, paciente=self.paciente_ana,
            numero_sessao=1, data_sessao=date.today())
        self.client.force_login(self.bia)
        resposta = self.client.get(
            reverse('editar_registro', args=[registro.id]))
        self.assertEqual(resposta.status_code, 404)


class Fluxo(Base):
    """PRO-03: criar, responder, parar e retomar."""

    def setUp(self):
        self.client.force_login(self.ana)

    def test_criar_numera_na_sequencia_do_paciente(self):
        r1 = servicos.criar_registro(self.ana, self.paciente_ana, date.today())
        r2 = servicos.criar_registro(self.ana, self.paciente_ana, date.today())
        self.assertEqual(r1.numero_sessao, 1)
        self.assertEqual(r2.numero_sessao, 2)
        # O relato é uma caixa só: uma resposta vazia nasce com o registro.
        self.assertEqual(r1.respostas.count(), 1)

    def test_novo_pela_view_cria_e_redireciona(self):
        resposta = self.client.post(reverse('novo_registro'), {
            'paciente': self.paciente_ana.id,
            'data_sessao': date.today().isoformat(),
        })
        self.assertEqual(resposta.status_code, 302)
        registro = RegistroDeSessao.objetos.do(self.ana).get()
        self.assertIn(str(registro.id), resposta.url)

    def test_salvar_o_relato_persiste_e_retoma(self):
        registro = servicos.criar_registro(self.ana, self.paciente_ana, date.today())
        self.client.post(reverse('editar_registro', args=[registro.id]), {
            'relato': 'Trabalhamos a ansiedade.'})
        self.assertEqual(servicos.relato_de(registro), 'Trabalhamos a ansiedade.')
        # Retomar: a tela devolve o que já foi digitado.
        resposta = self.client.get(reverse('editar_registro', args=[registro.id]))
        self.assertContains(resposta, 'Trabalhamos a ansiedade.')

    def test_registro_assinado_so_muda_por_correcao(self):
        registro = servicos.criar_registro(self.ana, self.paciente_ana, date.today())
        servicos.salvar_revisao(registro, 'Evolução assinada.', '')
        servicos.assinar(registro)
        url = reverse('editar_registro', args=[registro.id])
        self.client.post(url, {'relato': 'tentativa de editar'})
        self.client.post(url, {'acao': 'salvar_revisao', 'evolucao': 'Adulterada.'})
        registro.refresh_from_db()
        self.assertEqual(registro.respostas.get(numero=1).texto, '')
        self.assertEqual(registro.evolucao, 'Evolução assinada.')


class Sintese(Base):
    """PRO-04: a IA propõe; evolução e notas nascem separadas."""

    def setUp(self):
        self.client.force_login(self.ana)
        self.registro = servicos.criar_registro(
            self.ana, self.paciente_ana, date.today())

    def test_sintetizar_preenche_e_separa_as_secoes(self):
        self.client.post(reverse('editar_registro', args=[self.registro.id]), {
            'acao': 'sintetizar',
            'relato': 'Ansiedade no trabalho. Hipótese: TAG. Levar à supervisão.',
        })
        self.registro.refresh_from_db()
        self.assertEqual(self.registro.estado, RegistroDeSessao.SINTETIZADO)
        self.assertIn('REGISTRO DE EVOLUÇÃO', self.registro.evolucao)
        self.assertIn('NOTAS CLÍNICAS PRIVATIVAS', self.registro.notas_privativas)
        # A evolução oficial NUNCA carrega as notas privativas junto.
        self.assertNotIn('NOTAS CLÍNICAS PRIVATIVAS', self.registro.evolucao)
        self.assertTrue(self.registro.modelo_usado)

    def test_falha_da_ia_deixa_o_rascunho_intacto(self):
        servicos.salvar_relato(self.registro, 'texto do rascunho')

        class ClienteQuebrado(ia.ClienteFalso):
            def sintetizar(self, contexto):
                raise ia.ErroDeIA('boom')

        with patch('prontuario.ia.obter_cliente', return_value=ClienteQuebrado()):
            resposta = self.client.post(
                reverse('editar_registro', args=[self.registro.id]),
                {'acao': 'sintetizar', 'relato': 'texto do rascunho'})
        self.registro.refresh_from_db()
        self.assertEqual(self.registro.estado, RegistroDeSessao.RASCUNHO)
        self.assertEqual(self.registro.evolucao, '')
        self.assertEqual(self.registro.respostas.get(numero=1).texto, 'texto do rascunho')


class Transcricao(Base):
    """PRO-01: o áudio vira texto e é descartado — nunca persiste."""

    def test_o_modelo_nao_tem_campo_de_audio(self):
        campos = {f.name for f in RespostaPosSessao._meta.get_fields()}
        self.assertNotIn('audio', campos)

    def test_upload_transcreve_e_preenche(self):
        self.client.force_login(self.ana)
        audio = SimpleUploadedFile('x.webm', b'bytes-de-audio', content_type='audio/webm')
        resposta = self.client.post(reverse('transcrever_audio'), {'audio': audio})
        self.assertEqual(resposta.status_code, 200)
        # O texto volta para a tela; nada é gravado até o psicólogo salvar.
        self.assertTrue(resposta.json()['texto'])
        self.assertFalse(RegistroDeSessao.todos.exists())

    def test_registro_antigo_das_cinco_perguntas_vira_um_relato_so(self):
        registro = servicos.criar_registro(self.ana, self.paciente_ana, date.today(),
                                           relato='Ansiedade.')
        RespostaPosSessao.todos.create(
            psicologo=self.ana, registro=registro, numero=5, texto='Hipótese: TAG.')
        self.assertEqual(
            servicos.relato_de(registro),
            'Ansiedade.\n\nNotas de supervisão e hipóteses: Hipótese: TAG.')
        servicos.salvar_relato(registro, 'Texto único.')
        self.assertEqual(servicos.relato_de(RegistroDeSessao.todos.get()), 'Texto único.')


class ClienteOpenAIReal(TestCase):
    """O caminho real (com chave), com a OpenAI mockada — nunca toca a rede.

    Prova que transcrição e síntese usam o modelo configurado (F-v) e que o
    áudio entra como bytes em memória, sem persistir.
    """

    def _fake_openai(self):
        from unittest.mock import MagicMock
        cliente = MagicMock()
        cliente.audio.transcriptions.create.return_value = MagicMock(text='olá mundo')
        msg = MagicMock()
        msg.message.content = (
            '### PRONTUÁRIO PSICOLÓGICO - REGISTRO DE EVOLUÇÃO\ncorpo\n'
            '### NOTAS CLÍNICAS PRIVATIVAS\nsupervisão')
        resposta = MagicMock(choices=[msg])
        resposta.model = 'gpt-5.6-high-luna'
        cliente.chat.completions.create.return_value = resposta
        return cliente

    def test_transcrever_usa_modelo_e_devolve_texto(self):
        from prontuario.ia import ClienteOpenAI
        with patch('openai.OpenAI', return_value=self._fake_openai()) as fabrica:
            cli = ClienteOpenAI('chave', 'gpt-5.6-high-luna', 'whisper-1')
            texto = cli.transcrever(b'bytes-de-audio', 'a.webm')
        self.assertEqual(texto, 'olá mundo')
        chamada = cli._client.audio.transcriptions.create.call_args
        self.assertEqual(chamada.kwargs['model'], 'whisper-1')
        self.assertEqual(chamada.kwargs['language'], 'pt')

    def test_sintetizar_usa_o_modelo_configurado_e_separa(self):
        from prontuario.ia import ClienteOpenAI
        with patch('openai.OpenAI', return_value=self._fake_openai()):
            cli = ClienteOpenAI('chave', 'gpt-5.6-high-luna', 'whisper-1')
            resultado = cli.sintetizar({'relato': 'x'})
        chamada = cli._client.chat.completions.create.call_args
        self.assertEqual(chamada.kwargs['model'], 'gpt-5.6-high-luna')
        self.assertIn('REGISTRO DE EVOLUÇÃO', resultado.evolucao)
        self.assertIn('NOTAS CLÍNICAS PRIVATIVAS', resultado.notas_privativas)
        self.assertNotIn('NOTAS CLÍNICAS PRIVATIVAS', resultado.evolucao)


class Exportacao(Base):
    """PRO-05: PDF e DOCX, montados do texto salvo; notas separadas."""

    def setUp(self):
        self.client.force_login(self.ana)
        self.registro = servicos.criar_registro(
            self.ana, self.paciente_ana, date.today())
        servicos.sintetizar(self.registro)

    def test_baixa_evolucao_pdf(self):
        r = self.client.get(reverse('baixar_documento',
                                    args=[self.registro.id, 'evolucao', 'pdf']))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'application/pdf')
        self.assertIn('attachment', r['Content-Disposition'])
        self.assertEqual(r['Cache-Control'], 'private, no-store')
        self.assertTrue(r.content.startswith(b'%PDF'))

    def test_baixa_notas_docx(self):
        r = self.client.get(reverse('baixar_documento',
                                    args=[self.registro.id, 'notas', 'docx']))
        self.assertEqual(r.status_code, 200)
        self.assertIn('wordprocessingml', r['Content-Type'])
        # DOCX é um zip: começa com 'PK'.
        self.assertTrue(r.content.startswith(b'PK'))

    def test_tipo_desconhecido_da_404(self):
        r = self.client.get(reverse('baixar_documento',
                                    args=[self.registro.id, 'sei-la', 'pdf']))
        self.assertEqual(r.status_code, 404)


class ProntuariosDoPaciente(Base):
    """A tela por paciente (PRO-03): lista os registros dele e nega os alheios."""

    def test_lista_so_os_registros_do_paciente(self):
        self.client.force_login(self.ana)
        servicos.criar_registro(self.ana, self.paciente_ana, date.today())
        resposta = self.client.get(
            reverse('prontuarios_do_paciente', args=[self.paciente_ana.pk]))
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(len(resposta.context['registros']), 1)

    def test_paciente_de_outro_psicologo_da_404(self):
        self.client.force_login(self.ana)
        resposta = self.client.get(
            reverse('prontuarios_do_paciente', args=[self.paciente_bia.pk]))
        self.assertEqual(resposta.status_code, 404)


class EscreverProntuarioDaSessao(Base):
    """O botão "Escrever prontuário": um POST abre o registro da sessão."""

    def setUp(self):
        self.client.force_login(self.ana)
        self.url = reverse('prontuarios_do_paciente', args=[self.paciente_ana.pk])

    def sessao(self, paciente, dias):
        Sessao = RegistroDeSessao._meta.get_field('sessao').related_model
        return Sessao.todos.create(
            psicologo=paciente.psicologo, caso=paciente.caso_individual,
            inicio=timezone.now() + timedelta(days=dias), valor=100)

    def test_abre_o_registro_ligado_a_sessao_e_vai_ao_editor(self):
        sessao = self.sessao(self.paciente_ana, -1)
        resposta = self.client.post(self.url, {'sessao': sessao.pk})
        registro = RegistroDeSessao.objetos.do(self.ana).get()
        self.assertRedirects(resposta, reverse('editar_registro', args=[registro.pk]))
        self.assertEqual(registro.sessao_id, sessao.pk)
        self.assertEqual(registro.data_sessao, timezone.localdate(sessao.inicio))

    def test_a_tela_so_lista_sessao_passada_e_sem_registro(self):
        passada = self.sessao(self.paciente_ana, -1)
        self.sessao(self.paciente_ana, 2)
        cancelada = self.sessao(self.paciente_ana, -3)
        cancelada.status = 'cancelada_paciente'
        cancelada.save()
        self.assertEqual(
            list(self.client.get(self.url).context['sessoes_a_registrar']), [passada])
        self.client.post(self.url, {'sessao': passada.pk})
        self.assertEqual(
            list(self.client.get(self.url).context['sessoes_a_registrar']), [])

    def test_segundo_clique_nao_cria_outro_registro(self):
        sessao = self.sessao(self.paciente_ana, -1)
        self.client.post(self.url, {'sessao': sessao.pk})
        self.assertEqual(self.client.post(self.url, {'sessao': sessao.pk}).status_code, 404)
        self.assertEqual(RegistroDeSessao.objetos.do(self.ana).count(), 1)

    def test_sessao_futura_alheia_ou_invalida_da_404(self):
        futura = self.sessao(self.paciente_ana, 2)
        da_bia = self.sessao(self.paciente_bia, -1)
        for valor in [futura.pk, da_bia.pk, 'abc', '']:
            with self.subTest(sessao=valor):
                self.assertEqual(
                    self.client.post(self.url, {'sessao': valor}).status_code, 404)
        self.assertFalse(RegistroDeSessao.todos.exists())
