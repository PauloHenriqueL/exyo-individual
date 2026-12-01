"""A folha em arquivo: PDF e DOCX. Sem banco — `core.exportacao` só recebe uma `Folha`."""

import io
from dataclasses import replace
from types import SimpleNamespace

from django.http import Http404
from django.test import SimpleTestCase
from docx import Document

from core import exportacao
from core.exportacao import ITEM, PARAGRAFO, SUBTITULO, TITULO, Folha, Linha

FOLHA = Folha(
    titulo='DECLARAÇÃO',
    blocos=[('', 'Declara-se, para fins de comprovação, que Marcos Tela compareceu '
                 'a atendimento psicológico.')],
    timbre=('Ana Souza', 'CRP 04/12345 · TCC', 'Rua das Flores, 10 · Centro · Belo Horizonte - MG'),
    local_e_data='Belo Horizonte, 18 de setembro de 2026',
    assinaturas=(('Ana Souza', 'CRP 04/12345'),),
)


def texto_do_docx(conteudo: bytes) -> str:
    documento = Document(io.BytesIO(conteudo))
    partes = [p.text for p in documento.paragraphs]
    for tabela in documento.tables:
        partes += [celula.text for linha in tabela.rows for celula in linha.cells]
    for secao in documento.sections:
        partes += [p.text for p in secao.header.paragraphs]
    return '\n'.join(partes)


class Formatos(SimpleTestCase):
    def test_so_pdf_e_docx(self):
        self.assertEqual(set(exportacao.GERADORES), {'pdf', 'docx'})

    def test_pdf_e_um_pdf(self):
        conteudo = exportacao.gerar_pdf(FOLHA)
        self.assertTrue(conteudo.startswith(b'%PDF'))
        self.assertGreater(len(conteudo), 1000)

    def test_docx_traz_timbre_titulo_texto_data_e_assinatura(self):
        texto = texto_do_docx(exportacao.gerar_docx(FOLHA))
        for trecho in ['Rua das Flores, 10', 'DECLARAÇÃO', 'compareceu a atendimento',
                       '18 de setembro de 2026', 'Ana Souza', 'CRP 04/12345']:
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)

    def test_documento_em_itens_leva_o_titulo_de_cada_bloco(self):
        folha = replace(FOLHA, titulo='LAUDO PSICOLÓGICO', blocos=[
            ('Identificação', 'Nome: Marcos Tela'), ('Análise', 'Texto da análise.')])
        texto = texto_do_docx(exportacao.gerar_docx(folha))
        self.assertIn('ANÁLISE', texto)
        self.assertIn('Texto da análise.', texto)
        self.assertTrue(exportacao.gerar_pdf(folha).startswith(b'%PDF'))

    def test_a_resposta_e_um_anexo_que_o_navegador_nao_guarda(self):
        resposta = exportacao.resposta(FOLHA, 'pdf', 'declaracao-marcos-tela')
        self.assertEqual(resposta['Content-Type'], 'application/pdf')
        self.assertEqual(resposta['Content-Disposition'],
                         'attachment; filename="declaracao-marcos-tela.pdf"')
        self.assertEqual(resposta['Cache-Control'], 'private, no-store')

    def test_formato_desconhecido_responde_404(self):
        with self.assertRaises(Http404):
            exportacao.resposta(FOLHA, 'exe', 'declaracao')


class MarcacaoLeve(SimpleTestCase):
    """O texto da síntese por IA chega com títulos, itens e negrito."""

    def test_separa_titulo_subtitulo_item_e_paragrafo(self):
        texto = ('### REGISTRO DE EVOLUÇÃO\n**1. IDENTIFICAÇÃO**\n- **Paciente:** Marcos\n\n'
                 '---\n#### Observação\nTexto *corrido* da sessão.')
        self.assertEqual(exportacao.analisar(texto), [
            Linha(TITULO, 'REGISTRO DE EVOLUÇÃO'), Linha(SUBTITULO, '1. IDENTIFICAÇÃO'),
            Linha(ITEM, 'Paciente: Marcos'), Linha(SUBTITULO, 'Observação'),
            Linha(PARAGRAFO, 'Texto corrido da sessão.')])

    def test_asterisco_de_nota_nao_e_enfase(self):
        """Documento emitido sai como foi escrito: só some o asterisco que marca ênfase."""
        [linha] = exportacao.analisar('Escore dentro da média (p < 0,05*) e CID F41.1*.')
        self.assertEqual(linha.texto, 'Escore dentro da média (p < 0,05*) e CID F41.1*.')

    def test_o_docx_nao_leva_a_marcacao(self):
        folha = replace(FOLHA, blocos=[('', '### Evolução\n- **Humor:** estável')])
        texto = texto_do_docx(exportacao.gerar_docx(folha))
        self.assertIn('Humor: estável', texto)
        self.assertNotIn('#', texto)
        self.assertNotIn('**', texto)


class MarcasDaFolha(SimpleTestCase):
    def test_rascunho_sai_marcado_como_rascunho(self):
        self.assertIn('RASCUNHO', texto_do_docx(exportacao.gerar_docx(replace(FOLHA, rascunho=True))))
        self.assertNotIn('RASCUNHO', texto_do_docx(exportacao.gerar_docx(FOLHA)))
        self.assertTrue(exportacao.gerar_pdf(replace(FOLHA, rascunho=True)).startswith(b'%PDF'))

    def test_atestado_fecha_o_espaco_com_tracos(self):
        self.assertIn('----', texto_do_docx(exportacao.gerar_docx(replace(FOLHA, tracos=True))))
        self.assertNotIn('----', texto_do_docx(exportacao.gerar_docx(FOLHA)))
        self.assertTrue(replace(FOLHA, tracos=True).itens()[-1][1][-1].texto.endswith('----'))

    def test_segunda_assinatura_vem_junto(self):
        folha = replace(FOLHA, assinaturas=(
            ('Assinatura de quem recebeu o documento',), ('Ana Souza', 'CRP 04/12345')))
        self.assertIn('Assinatura de quem recebeu o documento',
                      texto_do_docx(exportacao.gerar_docx(folha)))
        self.assertTrue(exportacao.gerar_pdf(folha).startswith(b'%PDF'))

    def test_folha_sem_assinatura_leva_o_aviso_e_nenhum_traco_para_assinar(self):
        """As notas privativas: marcadas, e sem campo de assinatura."""
        folha = replace(FOLHA, assinaturas=(), aviso='REGISTRO PRIVATIVO DE SUPERVISÃO')
        documento = Document(io.BytesIO(exportacao.gerar_docx(folha)))
        self.assertEqual(documento.tables, [])
        self.assertIn('REGISTRO PRIVATIVO', texto_do_docx(exportacao.gerar_docx(folha)))
        self.assertTrue(exportacao.gerar_pdf(folha).startswith(b'%PDF'))

    def test_folha_sem_timbre_sem_data_e_sem_texto_nao_quebra(self):
        folha = Folha(titulo='PARECER', blocos=[('', '')], assinaturas=(('Ana',),))
        self.assertTrue(exportacao.gerar_pdf(folha).startswith(b'%PDF'))
        self.assertIn('PARECER', texto_do_docx(exportacao.gerar_docx(folha)))

    def test_caractere_fora_do_latim_nao_derruba_o_pdf(self):
        folha = replace(FOLHA, blocos=[('', 'Seta → e emoji 🙂 no meio do texto.')])
        self.assertTrue(exportacao.gerar_pdf(folha).startswith(b'%PDF'))

    def test_texto_longo_ganha_mais_de_uma_lauda(self):
        folha = replace(FOLHA, blocos=[('Análise', '\n'.join(['Parágrafo da análise. ' * 30] * 12))])
        self.assertGreater(exportacao.gerar_pdf(folha).count(b'/Type /Page\n'), 1)


class Timbre(SimpleTestCase):
    def test_timbre_e_assinatura_vem_do_perfil(self):
        perfil = SimpleNamespace(
            nome_completo='Ana Souza', crp_formatado='CRP 04/12345', abordagem_descrita='TCC',
            endereco_em_uma_linha='Rua das Flores, 10 · Centro · Belo Horizonte - MG')
        self.assertEqual(exportacao.timbre_de(perfil), FOLHA.timbre)
        self.assertEqual(exportacao.assinatura_de(perfil), ('Ana Souza', 'CRP 04/12345'))

    def test_perfil_incompleto_nao_deixa_linha_vazia(self):
        perfil = SimpleNamespace(nome_completo='Ana Souza', crp_formatado='',
                                 abordagem_descrita='', endereco_em_uma_linha='')
        self.assertEqual(exportacao.timbre_de(perfil), ('Ana Souza',))
        self.assertEqual(exportacao.assinatura_de(perfil), ('Ana Souza',))
