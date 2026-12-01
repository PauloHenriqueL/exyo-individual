"""Da folha composta ao arquivo: PDF e DOCX.

Um gerador só, para o registro de sessão (`prontuario`) e para os documentos
clínicos e o prontuário geral (`documentos`). Mora em `core` porque não conhece
nenhum dos dois: recebe uma `Folha` e devolve bytes. Quem compõe a folha é o
app dono do conteúdo.

Forma, conforme a Res. CFP nº 06/2019: título centralizado, texto justificado,
no atestado o espaço que sobra é fechado com traços (Art. 10, §5º),
encerramento com local, data, nome e CRP, e **laudas numeradas** no rodapé
("1/3"). Rascunho sai marcado: arquivo solto não pode se passar por documento
emitido. A margem esquerda é de 3 cm, para encadernação.

O texto de cada bloco aceita a marcação leve que a síntese por IA devolve
(título com `##`, item com `-`, negrito com `**`); o resto é parágrafo.

O PDF usa as fontes-padrão do formato (Times), que cobrem o português inteiro.
Caractere fora delas — um emoji colado no texto — vira "?" em vez de derrubar
a geração.
"""

import io
import re
from dataclasses import dataclass
from xml.sax.saxutils import escape

from django.http import Http404, HttpResponse
from django.utils.http import content_disposition_header
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
    TableStyle,
)

TITULO, SUBTITULO, ITEM, PARAGRAFO = 'titulo', 'subtitulo', 'item', 'paragrafo'

# Em grupos: um bloco único de traços não cabe no resto da linha, e o editor o
# joga inteiro para a linha de baixo, deixando o buraco que os traços fechariam.
TRACOS = ' '.join(['----'] * 28)
AVISO_DE_RASCUNHO = 'RASCUNHO — documento ainda não emitido'


@dataclass
class Linha:
    tipo: str
    texto: str


@dataclass
class Folha:
    titulo: str
    # (título do item, texto). Título vazio é texto corrido, sem item.
    blocos: list
    # Cabeçalho: a primeira linha é o nome de quem assina.
    timbre: tuple = ()
    subtitulo: str = ''
    aviso: str = ''
    local_e_data: str = ''
    # Cada assinatura são as linhas embaixo do traço. Vazio: folha sem assinatura.
    assinaturas: tuple = ()
    tracos: bool = False
    rascunho: bool = False

    def itens(self) -> list:
        """Os blocos com o texto já analisado: é o que a tela, o PDF e o DOCX
        percorrem, para os três saírem iguais."""
        itens = [(titulo, analisar(texto)) for titulo, texto in self.blocos]
        if self.tracos and itens and itens[-1][1]:
            itens[-1][1][-1].texto += f' {TRACOS}'
        return itens


def timbre_de(psicologo) -> tuple:
    identificacao = ' · '.join(
        p for p in [psicologo.crp_formatado, psicologo.abordagem_descrita] if p)
    return tuple(linha for linha in [
        psicologo.nome_completo, identificacao, psicologo.endereco_em_uma_linha] if linha)


def assinatura_de(psicologo) -> tuple:
    return tuple(linha for linha in [psicologo.nome_completo, psicologo.crp_formatado] if linha)


# ── Marcação leve ───────────────────────────────────────────────────────────

_CABECALHO = re.compile(r'^(#{1,6})\s+(.+)$')
# Só o asterisco colado à palavra abre ou fecha ênfase: "F41.1*" e "p < 0,05*"
# são notas do texto, e continuam como foram escritos.
_NEGRITO = re.compile(r'\*\*(?=\S)(.+?)(?<=\S)\*\*')
_ITALICO = re.compile(r'(?<![*\w])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![*\w])')


def _sem_enfase(texto: str) -> str:
    return _ITALICO.sub(r'\1', _NEGRITO.sub(r'\1', texto)).strip()


def analisar(texto: str) -> list[Linha]:
    linhas = []
    for bruta in (texto or '').splitlines():
        crua = bruta.strip()
        if not crua or crua == '---':
            continue
        cabecalho = _CABECALHO.match(crua)
        if cabecalho:
            tipo = SUBTITULO if len(cabecalho.group(1)) > 3 else TITULO
            linhas.append(Linha(tipo, _sem_enfase(cabecalho.group(2))))
        elif crua.startswith(('- ', '* ', '• ')):
            linhas.append(Linha(ITEM, _sem_enfase(crua[2:])))
        elif _NEGRITO.fullmatch(crua):
            linhas.append(Linha(SUBTITULO, _sem_enfase(crua)))
        else:
            linhas.append(Linha(PARAGRAFO, _sem_enfase(crua)))
    return linhas


# ── PDF (reportlab) ─────────────────────────────────────────────────────────

def _marcado(texto: str) -> str:
    """As fontes-padrão do PDF vão até o Windows-1252."""
    return escape(texto.encode('cp1252', 'replace').decode('cp1252'))


class _LaudasNumeradas(canvas.Canvas):
    """Numera "1/3" no rodapé. O total só se sabe no fim, então as páginas são
    guardadas e fechadas juntas."""

    rascunho = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._laudas = []

    def showPage(self):
        self._laudas.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._laudas)
        for estado in self._laudas:
            self.__dict__.update(estado)
            self._fechar_lauda(total)
            super().showPage()
        super().save()

    def _fechar_lauda(self, total: int) -> None:
        largura, altura = A4
        self.setFont('Times-Roman', 9)
        self.drawCentredString(largura / 2, 1.2 * cm, f'{self._pageNumber}/{total}')
        if self.rascunho:
            self.saveState()
            self.setFont('Helvetica-Bold', 84)
            self.setFillColorRGB(0.78, 0.16, 0.16, alpha=0.12)
            self.translate(largura / 2, altura / 2)
            self.rotate(30)
            self.drawCentredString(0, 0, 'RASCUNHO')
            self.restoreState()


def _tabela_de_assinaturas(assinaturas, estilo) -> Table:
    """Cada traço tem o tamanho de uma assinatura, e não a largura da folha.
    Entre duas, uma coluna vazia separa os traços."""
    celulas, larguras, tracos = [], [], []
    for linhas in assinaturas:
        if celulas:
            celulas.append('')
            larguras.append(1.2 * cm)
        tracos.append(len(celulas))
        celulas.append(Paragraph('<br/>'.join(_marcado(l) for l in linhas), estilo))
        larguras.append(7 * cm)
    tabela = Table([celulas], colWidths=larguras, hAlign='CENTER')
    tabela.setStyle(TableStyle(
        [('TOPPADDING', (0, 0), (-1, 0), 4), ('VALIGN', (0, 0), (-1, 0), 'TOP')]
        + [('LINEABOVE', (coluna, 0), (coluna, 0), 0.7, '#111111') for coluna in tracos]))
    return tabela


def gerar_pdf(folha: Folha) -> bytes:
    base = ParagraphStyle('base', fontName='Times-Roman', fontSize=12, leading=18)

    def estilo(nome, **mudancas):
        return ParagraphStyle(nome, parent=base, **mudancas)

    estilos = {
        'timbre_nome': estilo('timbre_nome', fontName='Times-Bold', alignment=TA_CENTER, leading=15),
        'timbre': estilo('timbre', fontSize=10, leading=13, alignment=TA_CENTER,
                         textColor='#444444'),
        'titulo_da_folha': estilo('titulo_da_folha', fontName='Times-Bold', fontSize=13,
                                  alignment=TA_CENTER),
        'subtitulo_da_folha': estilo('subtitulo_da_folha', fontName='Times-Italic',
                                     alignment=TA_CENTER),
        'aviso': estilo('aviso', fontName='Times-Italic', fontSize=9, leading=12,
                        alignment=TA_CENTER, textColor='#555555', spaceBefore=4),
        'bloco': estilo('bloco', fontName='Times-Bold', fontSize=11.5, spaceBefore=14,
                        spaceAfter=2),
        TITULO: estilo(TITULO, fontName='Times-Bold', spaceBefore=8, spaceAfter=2),
        SUBTITULO: estilo(SUBTITULO, fontName='Times-Bold', fontSize=11, spaceBefore=4),
        ITEM: estilo(ITEM, alignment=TA_JUSTIFY, leftIndent=14, spaceAfter=2),
        PARAGRAFO: estilo(PARAGRAFO, alignment=TA_JUSTIFY, spaceAfter=6),
        'local': estilo('local', alignment=TA_RIGHT, spaceBefore=26),
        'assinatura': estilo('assinatura', alignment=TA_CENTER, leading=15),
    }
    historia = []

    if folha.timbre:
        nome, *resto = folha.timbre
        historia.append(Paragraph(_marcado(nome), estilos['timbre_nome']))
        historia += [Paragraph(_marcado(linha), estilos['timbre']) for linha in resto]
        historia += [Spacer(1, 4), HRFlowable(width='100%', thickness=0.6, color='#999999'),
                     Spacer(1, 18)]

    historia.append(Paragraph(_marcado(folha.titulo), estilos['titulo_da_folha']))
    if folha.subtitulo:
        historia.append(Paragraph(_marcado(folha.subtitulo), estilos['subtitulo_da_folha']))
    if folha.aviso:
        historia.append(Paragraph(_marcado(folha.aviso), estilos['aviso']))
    historia.append(Spacer(1, 16))

    for titulo, linhas in folha.itens():
        if titulo:
            historia.append(Paragraph(_marcado(titulo.upper()), estilos['bloco']))
            historia.append(HRFlowable(width='100%', thickness=0.4, color='#bbbbbb', spaceAfter=4))
        for linha in linhas:
            marca = '•&nbsp;&nbsp;' if linha.tipo == ITEM else ''
            historia.append(Paragraph(marca + _marcado(linha.texto), estilos[linha.tipo]))

    fecho = []
    if folha.local_e_data:
        fecho.append(Paragraph(_marcado(folha.local_e_data) + '.', estilos['local']))
    if folha.assinaturas:
        fecho += [Spacer(1, 46),
                  _tabela_de_assinaturas(folha.assinaturas, estilos['assinatura'])]
        # A assinatura não fica sozinha numa lauda: o último parágrafo vai
        # junto com ela. Folha só com assinatura é o que permite trocar o
        # conteúdo que veio antes.
        if isinstance(historia[-1], Paragraph):
            fecho.insert(0, historia.pop())
            # Se era o único parágrafo do item, o título do item vem junto.
            if len(historia) >= 2 and isinstance(historia[-1], HRFlowable):
                fecho[0:0] = historia[-2:]
                del historia[-2:]
    if fecho:
        historia.append(KeepTogether(fecho))

    saida = io.BytesIO()
    documento = SimpleDocTemplate(
        saida, pagesize=A4, leftMargin=3 * cm, rightMargin=2.5 * cm,
        topMargin=2.5 * cm, bottomMargin=2.3 * cm,
        title=folha.titulo.encode('cp1252', 'replace').decode('cp1252'))
    tela = type('Laudas', (_LaudasNumeradas,), {'rascunho': folha.rascunho})
    documento.build(historia, canvasmaker=tela)
    return saida.getvalue()


# ── DOCX (python-docx) ──────────────────────────────────────────────────────

def _linha_embaixo(paragrafo, cor: str) -> None:
    borda = OxmlElement('w:pBdr')
    linha = OxmlElement('w:bottom')
    for atributo, valor in (('w:val', 'single'), ('w:sz', '6'), ('w:space', '2'), ('w:color', cor)):
        linha.set(qn(atributo), valor)
    borda.append(linha)
    paragrafo._p.get_or_add_pPr().append(borda)


def _campo_do_word(paragrafo, instrucao: str) -> None:
    """Um campo calculado pelo Word — `PAGE`, `NUMPAGES` —, que é como o
    rodapé sabe o número da lauda."""
    for tipo, texto in (('begin', None), (None, instrucao), ('end', None)):
        corrida = paragrafo.add_run()
        if tipo:
            marca = OxmlElement('w:fldChar')
            marca.set(qn('w:fldCharType'), tipo)
        else:
            marca = OxmlElement('w:instrText')
            marca.set(qn('xml:space'), 'preserve')
            marca.text = texto
        corrida._r.append(marca)


def _escrever(paragrafo, texto: str, alinhamento=None, cor=None, **fonte):
    corrida = paragrafo.add_run(texto)
    for atributo, valor in fonte.items():
        setattr(corrida.font, atributo, valor)
    if cor:
        corrida.font.color.rgb = RGBColor.from_string(cor)
    if alinhamento is not None:
        paragrafo.alignment = alinhamento
    return paragrafo


def gerar_docx(folha: Folha) -> bytes:
    documento = Document()
    secao = documento.sections[0]
    secao.page_width, secao.page_height = Cm(21), Cm(29.7)
    secao.left_margin, secao.right_margin = Cm(3), Cm(2.5)
    secao.top_margin, secao.bottom_margin = Cm(2.5), Cm(2.3)

    normal = documento.styles['Normal']
    normal.font.name, normal.font.size = 'Times New Roman', Pt(12)
    normal.element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman')
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(6)

    centro, justo = WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.JUSTIFY

    rodape = secao.footer.paragraphs[0]
    rodape.alignment = centro
    _campo_do_word(rodape, 'PAGE')
    rodape.add_run('/')
    _campo_do_word(rodape, 'NUMPAGES')
    if folha.rascunho:
        _escrever(secao.header.paragraphs[0], AVISO_DE_RASCUNHO, centro, cor='B02828',
                  bold=True, size=Pt(10))

    if folha.timbre:
        nome, *resto = folha.timbre
        cabecalho = _escrever(documento.add_paragraph(), nome, centro, bold=True)
        cabecalho.paragraph_format.line_spacing = 1.1
        for linha in resto:
            cabecalho.add_run().add_break()
            _escrever(cabecalho, linha, cor='444444', size=Pt(10))
        _linha_embaixo(cabecalho, '999999')
        cabecalho.paragraph_format.space_after = Pt(18)

    _escrever(documento.add_paragraph(), folha.titulo, centro, bold=True, size=Pt(13))
    if folha.subtitulo:
        _escrever(documento.add_paragraph(), folha.subtitulo, centro, italic=True)
    if folha.aviso:
        _escrever(documento.add_paragraph(), folha.aviso, centro, cor='555555',
                  italic=True, size=Pt(9))

    for titulo, linhas in folha.itens():
        if titulo:
            item = _escrever(documento.add_paragraph(), titulo.upper(), bold=True, size=Pt(11.5))
            item.paragraph_format.space_before = Pt(14)
            item.paragraph_format.keep_with_next = True
            _linha_embaixo(item, 'BBBBBB')
        for linha in linhas:
            if linha.tipo == ITEM:
                _escrever(documento.add_paragraph(style='List Bullet'), linha.texto, justo)
            elif linha.tipo == PARAGRAFO:
                _escrever(documento.add_paragraph(), linha.texto, justo)
            else:
                cabeca = _escrever(documento.add_paragraph(), linha.texto, bold=True,
                                   size=Pt(12 if linha.tipo == TITULO else 11))
                cabeca.paragraph_format.keep_with_next = True

    if folha.local_e_data:
        local = _escrever(documento.add_paragraph(), folha.local_e_data + '.',
                          WD_ALIGN_PARAGRAPH.RIGHT)
        local.paragraph_format.space_before = Pt(26)
        local.paragraph_format.keep_with_next = True

    if folha.assinaturas:
        tabela = documento.add_table(rows=1, cols=len(folha.assinaturas))
        for celula, linhas in zip(tabela.rows[0].cells, folha.assinaturas):
            paragrafo = celula.paragraphs[0]
            paragrafo.paragraph_format.space_before = Pt(44)
            paragrafo.paragraph_format.line_spacing = 1.15
            # Cabe na célula de meia folha, quando são duas assinaturas lado a lado.
            _escrever(paragrafo, '_' * 30, centro)
            for linha in linhas:
                paragrafo.add_run().add_break()
                _escrever(paragrafo, linha)

    saida = io.BytesIO()
    documento.save(saida)
    return saida.getvalue()


GERADORES = {
    'pdf': (gerar_pdf, 'application/pdf'),
    'docx': (gerar_docx,
             'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
}


def resposta(folha: Folha, formato: str, nome: str) -> HttpResponse:
    """A folha como download. Formato desconhecido responde 404."""
    if formato not in GERADORES:
        raise Http404('Formato desconhecido.')
    gerar, tipo = GERADORES[formato]
    saida = HttpResponse(gerar(folha), content_type=tipo)
    saida['Content-Disposition'] = content_disposition_header(True, f'{nome}.{formato}')
    saida['Cache-Control'] = 'private, no-store'
    return saida
