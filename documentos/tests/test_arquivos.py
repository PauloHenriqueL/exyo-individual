"""Arquivos do paciente: o que o psicólogo fez fora do sistema e guarda aqui.

O que estes testes protegem, em ordem de gravidade: que o arquivo de um
psicólogo não alcança outro, que executável renomeado para `.pdf` não entra,
e que apagar o arquivo apaga os bytes junto.
"""

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import ProgrammingError
from django.db.models import ProtectedError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from auditoria.api import historico_de
from core.rls import PAPEL_APLICACAO, PAPEL_WEB
from documentos import guarda
from documentos.models import ArquivoDoPaciente, ConteudoDeArquivo
from pacientes.models import Paciente
from testes_integrados.test_rls import como, consultar

Psicologo = get_user_model()

PDF = b'%PDF-1.4\n% um contrato de mentira\n'
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 40
JPG = b'\xff\xd8\xff' + b'\x00' * 20


def enviado(conteudo: bytes, nome='contrato.pdf', tipo='application/pdf') -> SimpleUploadedFile:
    return SimpleUploadedFile(nome, conteudo, content_type=tipo)


class Conferencia(SimpleTestCase):
    """`guarda.conferir` é a porta: o que passa por ela vira arquivo. Não toca o banco."""

    def test_aceita_pdf_jpg_e_png_pelo_que_os_bytes_dizem(self):
        for conteudo, esperado in ((PDF, 'application/pdf'), (PNG, 'image/png'),
                                   (JPG, 'image/jpeg')):
            with self.subTest(esperado=esperado):
                self.assertEqual(guarda.conferir(enviado(conteudo)).tipo_mime, esperado)

    def test_executavel_renomeado_para_pdf_nao_entra(self):
        """O `content_type` do upload vem do cliente e é forjável; a assinatura dos bytes, não."""
        with self.assertRaises(ValidationError) as erro:
            guarda.conferir(enviado(b'MZ\x90\x00programa'))
        self.assertIn('Formato não aceito', erro.exception.messages[0])

    def test_arquivo_vazio_e_arquivo_grande_demais_sao_recusados(self):
        with self.assertRaises(ValidationError):
            guarda.conferir(enviado(b''))
        with self.assertRaises(ValidationError) as erro:
            guarda.conferir(enviado(PDF + b'\x00' * (10 * 1024 * 1024)))
        self.assertIn('10 MB', erro.exception.messages[0])

    def test_tamanho_declarado_menor_que_o_real_nao_engana(self):
        """O cabeçalho pode mentir; o que foi lido, não."""
        mentiroso = enviado(PDF + b'\x00' * (10 * 1024 * 1024))
        mentiroso.size = 10
        with self.assertRaises(ValidationError):
            guarda.conferir(mentiroso)

    def test_o_nome_perde_caminho_e_ganha_a_extensao_do_formato_real(self):
        """O nome vai para um cabeçalho de download: barra e aspas não podem passar."""
        recebido = guarda.conferir(enviado(PDF, nome='C:\\Users\\Ana\\meu "contrato".pdf'))
        self.assertEqual(recebido.nome, 'meu contrato.pdf')
        self.assertEqual(guarda.conferir(enviado(PNG, nome='foto.pdf')).nome, 'foto.png')
        self.assertEqual(guarda.conferir(enviado(PDF, nome='.pdf')).nome, 'arquivo.pdf')


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        cls.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        cls.carolina = Paciente.todos.create(psicologo=cls.ana, nome_completo='Carolina Reis')
        cls.diego = Paciente.todos.create(psicologo=cls.bruno, nome_completo='Diego Prado')

    def setUp(self):
        self.client.force_login(self.ana)

    def guardar(self, psicologo=None, paciente=None, conteudo=PDF, nome='contrato.pdf', **extra):
        opcoes = {'titulo': 'Contrato de março', 'tipo': 'contrato', **extra}
        return guarda.guardar(psicologo or self.ana, paciente or self.carolina,
                              guarda.conferir(enviado(conteudo, nome=nome)), **opcoes)

    def aba(self, paciente=None):
        return reverse('documentos_paciente', args=[(paciente or self.carolina).pk])


class Guardar(Base):
    def test_guardar_grava_metadado_e_bytes_juntos_no_banco(self):
        arquivo = self.guardar()
        self.assertEqual((arquivo.tamanho, arquivo.tipo_mime, arquivo.nome_do_arquivo),
                         (len(PDF), 'application/pdf', 'contrato.pdf'))
        self.assertEqual(guarda.conteudo(arquivo), PDF)
        self.assertEqual(
            consultar('SELECT octet_length(bytes_do_arquivo), psicologo_id '
                      'FROM conteudo_de_arquivo WHERE arquivo_id = %s', [arquivo.pk]),
            [(len(PDF), self.ana.pk)])

    def test_apagar_o_arquivo_apaga_os_bytes(self):
        arquivo = self.guardar()
        arquivo.delete()
        self.assertFalse(ConteudoDeArquivo.todos.exists())

    def test_a_marca_de_somente_eu_vejo_e_guardada(self):
        arquivo = self.guardar(titulo='Protocolo', tipo='avaliacao', restrito=True)
        self.assertTrue(ArquivoDoPaciente.objetos.do(self.ana).get(pk=arquivo.pk).restrito)

    def test_paciente_com_arquivo_guardado_nao_some_em_silencio(self):
        self.guardar()
        with self.assertRaises(ProtectedError):
            self.carolina.delete()

    def test_guardar_e_baixar_entram_na_trilha_do_paciente_sem_o_conteudo(self):
        arquivo = self.guardar()
        guarda.conteudo(arquivo)
        trilha = [(r.acao, r.alvo) for r in historico_de(self.ana, self.carolina).order_by('pk')]
        self.assertEqual(trilha[-3:], [
            ('criar', 'documentos.arquivodopaciente'), ('criar', 'documentos.conteudodearquivo'),
            ('ver', 'documentos.arquivodopaciente')])


class NaoAtravessaAFronteira(Base):
    def setUp(self):
        super().setUp()
        self.do_bruno = self.guardar(self.bruno, self.diego, titulo='Do Bruno')

    def test_a_lista_de_um_nao_mostra_o_arquivo_do_outro(self):
        self.assertFalse(ArquivoDoPaciente.objetos.do(self.ana).exists())
        self.assertNotContains(self.client.get(self.aba()), 'Do Bruno')

    def test_baixar_e_apagar_arquivo_alheio_pelo_id_da_404(self):
        self.assertEqual(
            self.client.get(reverse('baixar_arquivo', args=[self.do_bruno.pk])).status_code, 404)
        self.assertEqual(
            self.client.post(reverse('apagar_arquivo', args=[self.do_bruno.pk])).status_code, 404)
        self.assertTrue(ArquivoDoPaciente.todos.filter(pk=self.do_bruno.pk).exists())

    def test_enviar_para_paciente_alheio_da_404(self):
        resposta = self.client.post(
            reverse('enviar_arquivo', args=[self.diego.pk]),
            {'titulo': 'X', 'tipo': 'contrato', 'arquivo': enviado(PDF)})
        self.assertEqual(resposta.status_code, 404)
        self.assertEqual(ArquivoDoPaciente.todos.count(), 1)

    def test_sql_cru_na_sessao_de_um_nao_le_os_bytes_do_outro(self):
        with como(PAPEL_APLICACAO, self.ana):
            for tabela in ('conteudo_de_arquivo', 'arquivo_do_paciente'):
                with self.subTest(tabela=tabela):
                    self.assertEqual(consultar(f'SELECT count(*) FROM {tabela}'), [(0,)])

    def test_e_o_dono_continua_lendo_os_proprios(self):
        """Uma policy que nega tudo também passaria no teste acima — este é o outro lado."""
        with como(PAPEL_APLICACAO, self.bruno):
            self.assertEqual(consultar('SELECT count(*) FROM conteudo_de_arquivo'), [(1,)])

    def test_papel_anonimo_nao_le_os_bytes(self):
        with self.assertRaises(ProgrammingError), como(PAPEL_WEB):
            consultar('SELECT count(*) FROM conteudo_de_arquivo')


class PelaTela(Base):
    def enviar(self, **dados):
        return self.client.post(
            reverse('enviar_arquivo', args=[self.carolina.pk]),
            {'titulo': 'Contrato assinado', 'tipo': 'contrato', 'arquivo': enviado(PDF), **dados},
            follow=True)

    def test_enviar_pela_tela_aparece_na_aba_do_paciente(self):
        resposta = self.enviar(restrito='on')
        self.assertRedirects(resposta, self.aba())
        self.assertContains(resposta, 'Arquivo guardado.')
        self.assertContains(resposta, 'Contrato assinado')
        self.assertContains(resposta, 'Somente eu vejo</span>')
        self.assertTrue(ArquivoDoPaciente.objetos.do(self.ana).get().restrito)

    def test_baixar_devolve_os_bytes_com_o_nome_limpo_e_registra_que_viu(self):
        arquivo = self.guardar(nome='a/b/contrato.pdf')
        resposta = self.client.get(reverse('baixar_arquivo', args=[arquivo.pk]))
        self.assertEqual((resposta.status_code, resposta.content), (200, PDF))
        self.assertEqual(resposta['Content-Type'], 'application/pdf')
        self.assertEqual(resposta['Content-Disposition'], 'attachment; filename="contrato.pdf"')
        self.assertEqual(resposta['Cache-Control'], 'private, no-store')
        ultimo = historico_de(self.ana, self.carolina).order_by('pk').last()
        self.assertEqual((ultimo.acao, ultimo.alvo_id), ('ver', arquivo.pk))

    def test_apagar_pela_tela_tira_da_lista_e_do_banco(self):
        arquivo = self.guardar()
        resposta = self.client.post(reverse('apagar_arquivo', args=[arquivo.pk]), follow=True)
        self.assertRedirects(resposta, self.aba())
        self.assertContains(resposta, 'Arquivo apagado.')
        self.assertFalse(ArquivoDoPaciente.todos.exists())
        self.assertFalse(ConteudoDeArquivo.todos.exists())

    def test_executavel_disfarcado_pela_tela_nao_guarda_nada_e_explica(self):
        resposta = self.enviar(arquivo=enviado(b'MZ\x90\x00', nome='contrato.pdf'))
        self.assertContains(resposta, 'Formato não aceito')
        self.assertFalse(ArquivoDoPaciente.todos.exists())

    def test_enviar_sem_arquivo_ou_sem_titulo_explica(self):
        resposta = self.client.post(
            reverse('enviar_arquivo', args=[self.carolina.pk]), {'tipo': 'contrato'}, follow=True)
        self.assertContains(resposta, 'Este campo é obrigatório')
        self.assertFalse(ArquivoDoPaciente.todos.exists())

    def test_enviar_e_apagar_so_por_post(self):
        arquivo = self.guardar()
        for nome, pk in (('enviar_arquivo', self.carolina.pk), ('apagar_arquivo', arquivo.pk)):
            with self.subTest(rota=nome):
                self.assertEqual(self.client.get(reverse(nome, args=[pk])).status_code, 405)

    def test_a_aba_sem_nada_guardado_ensina_o_que_cabe_ali(self):
        resposta = self.client.get(self.aba())
        self.assertContains(resposta, 'contrato terapêutico')
        self.assertContains(resposta, 'Nada guardado ainda.')

    def test_sem_login_nao_baixa(self):
        arquivo = self.guardar()
        self.client.logout()
        self.assertEqual(
            self.client.get(reverse('baixar_arquivo', args=[arquivo.pk])).status_code, 302)
