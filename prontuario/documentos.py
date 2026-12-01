"""Exportação do prontuário em PDF e DOCX (PRO-05).

O documento é montado a cada download, a partir do texto salvo, para sair com as
edições da tela. A evolução (prontuário oficial) leva timbre, CRP e campo de
assinatura; as notas privativas baixam **separadas**, marcadas como registro
privativo e **sem** assinatura — nunca existe um arquivo com as duas (Manual
Orientativo do CFP; PRO-05).

O layout segue o `documents.py` do Exyo (A4, margem esquerda de 3 cm para
encadernação), reescrito aqui.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from io import BytesIO


@dataclass
class MetaDocumento:
    profissional: str
    crp: str
    abordagem: str
    paciente: str
    numero_sessao: int
    data_sessao: str
    titulo: str
    com_assinatura: bool


# ── Parsing leve do texto (Markdown que a síntese devolve) ──────────────────

@dataclass
class Bloco:
    tipo: str   # 'h2' | 'h3' | 'bullet' | 'para'
    texto: str


def _limpar_inline(texto: str) -> str:
    """Tira marcadores de ênfase, deixando texto puro para o corpo."""
    texto = re.sub(r'\*\*(.+?)\*\*', r'\1', texto)
    texto = re.sub(r'(?<!\*)\*(?!\*)(.+?)\*', r'\1', texto)
    return texto.strip()


def analisar(texto: str) -> list[Bloco]:
    blocos: list[Bloco] = []
    for linha in (texto or '').splitlines():
        crua = linha.strip()
        if not crua or crua == '---':
            continue
        if crua.startswith('### '):
            blocos.append(Bloco('h2', _limpar_inline(crua[4:])))
        elif crua.startswith('## '):
            blocos.append(Bloco('h2', _limpar_inline(crua[3:])))
        elif crua.startswith('#### '):
            blocos.append(Bloco('h3', _limpar_inline(crua[5:])))
        elif crua.startswith(('- ', '* ', '• ')):
            blocos.append(Bloco('bullet', _limpar_inline(crua[2:])))
        elif crua.startswith('**') and crua.endswith('**') and len(crua) > 4:
            blocos.append(Bloco('h3', _limpar_inline(crua)))
        else:
            blocos.append(Bloco('para', _limpar_inline(crua)))
    return blocos


# ── PDF (reportlab) ─────────────────────────────────────────────────────────

def montar_pdf(texto: str, meta: MetaDocumento) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        HRFlowable, Paragraph, SimpleDocTemplate, Spacer,
    )
    from xml.sax.saxutils import escape

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        leftMargin=3 * cm, rightMargin=2.5 * cm,
        topMargin=2.5 * cm, bottomMargin=2.5 * cm,
        title=meta.titulo,
    )
    e = ParagraphStyle
    estilos = {
        'nome': e('nome', fontName='Helvetica-Bold', fontSize=15, leading=18),
        'ident': e('ident', fontName='Helvetica', fontSize=8.5, leading=12,
                   textColor='#555555'),
        'titulo': e('titulo', fontName='Helvetica-Bold', fontSize=13, leading=16,
                    spaceBefore=12),
        'sub': e('sub', fontName='Helvetica', fontSize=8.5, leading=12,
                 textColor='#555555', spaceAfter=6),
        'h2': e('h2', fontName='Helvetica-Bold', fontSize=11.5, leading=15,
                spaceBefore=12, spaceAfter=2),
        'h3': e('h3', fontName='Helvetica-Bold', fontSize=10.5, leading=14,
                spaceBefore=8),
        'para': e('para', fontName='Helvetica', fontSize=10, leading=15,
                  spaceAfter=4),
        'bullet': e('bullet', fontName='Helvetica', fontSize=10, leading=15,
                    leftIndent=12, spaceAfter=2),
        'legal': e('legal', fontName='Helvetica-Oblique', fontSize=7, leading=10,
                   textColor='#777777'),
        'sig': e('sig', fontName='Helvetica-Bold', fontSize=9.5, leading=12,
                 alignment=1),
        'sigmeta': e('sigmeta', fontName='Helvetica', fontSize=8.5, leading=11,
                     alignment=1, textColor='#555555'),
    }

    story = [
        Paragraph(escape(meta.profissional), estilos['nome']),
        Paragraph(
            f'Inscrição profissional: {escape(meta.crp)} &nbsp;•&nbsp; '
            f'{escape(meta.abordagem or "Psicologia Clínica")}', estilos['ident']),
        Spacer(1, 6),
        HRFlowable(width='100%', thickness=0.6, color='#cccccc'),
        Paragraph(escape(meta.titulo), estilos['titulo']),
        Paragraph(
            f'Paciente: {escape(meta.paciente)} &nbsp;|&nbsp; Sessão nº '
            f'{meta.numero_sessao} &nbsp;|&nbsp; {escape(meta.data_sessao)}',
            estilos['sub']),
    ]
    if not meta.com_assinatura:
        story.append(Paragraph(
            'REGISTRO PRIVATIVO DE SUPERVISÃO — de guarda exclusiva do '
            'profissional; não integra o documento de acesso do paciente.',
            estilos['legal']))
        story.append(Spacer(1, 6))

    for bloco in analisar(texto):
        conteudo = escape(bloco.texto)
        if bloco.tipo == 'h2':
            story.append(Paragraph(conteudo, estilos['h2']))
        elif bloco.tipo == 'h3':
            story.append(Paragraph(conteudo, estilos['h3']))
        elif bloco.tipo == 'bullet':
            story.append(Paragraph(f'•&nbsp;&nbsp;{conteudo}', estilos['bullet']))
        else:
            story.append(Paragraph(conteudo, estilos['para']))

    if meta.com_assinatura:
        story.append(Spacer(1, 48))
        story.append(HRFlowable(width='60%', thickness=0.6, color='#333333',
                                hAlign='CENTER'))
        story.append(Paragraph(escape(meta.profissional), estilos['sig']))
        story.append(Paragraph(
            f'{escape(meta.crp)}', estilos['sigmeta']))
        story.append(Paragraph('Assinatura e carimbo', estilos['sigmeta']))

    doc.build(story)
    return buffer.getvalue()


# ── DOCX (python-docx) ──────────────────────────────────────────────────────

def montar_docx(texto: str, meta: MetaDocumento) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = Cm(2.5)
    sec.bottom_margin = Cm(2.5)
    sec.left_margin = Cm(3.0)
    sec.right_margin = Cm(2.5)

    cinza = RGBColor(0x55, 0x55, 0x55)

    p = doc.add_paragraph()
    run = p.add_run(meta.profissional)
    run.bold = True
    run.font.size = Pt(15)
    ident = doc.add_paragraph()
    r = ident.add_run(f'Inscrição profissional: {meta.crp}  •  '
                      f'{meta.abordagem or "Psicologia Clínica"}')
    r.font.size = Pt(8.5)
    r.font.color.rgb = cinza

    titulo = doc.add_paragraph()
    tr = titulo.add_run(meta.titulo)
    tr.bold = True
    tr.font.size = Pt(13)
    sub = doc.add_paragraph()
    sr = sub.add_run(f'Paciente: {meta.paciente}  |  Sessão nº '
                     f'{meta.numero_sessao}  |  {meta.data_sessao}')
    sr.font.size = Pt(8.5)
    sr.font.color.rgb = cinza

    if not meta.com_assinatura:
        aviso = doc.add_paragraph()
        ar = aviso.add_run(
            'REGISTRO PRIVATIVO DE SUPERVISÃO — de guarda exclusiva do '
            'profissional; não integra o documento de acesso do paciente.')
        ar.italic = True
        ar.font.size = Pt(7.5)
        ar.font.color.rgb = cinza

    for bloco in analisar(texto):
        if bloco.tipo in ('h2', 'h3'):
            par = doc.add_paragraph()
            run = par.add_run(bloco.texto)
            run.bold = True
            run.font.size = Pt(11.5 if bloco.tipo == 'h2' else 10.5)
        elif bloco.tipo == 'bullet':
            doc.add_paragraph(bloco.texto, style='List Bullet')
        else:
            doc.add_paragraph(bloco.texto)

    if meta.com_assinatura:
        doc.add_paragraph()
        doc.add_paragraph()
        linha = doc.add_paragraph('_________________________________')
        linha.alignment = WD_ALIGN_PARAGRAPH.CENTER
        assinatura = doc.add_paragraph()
        assinatura.alignment = WD_ALIGN_PARAGRAPH.CENTER
        ar = assinatura.add_run(f'{meta.profissional}\n{meta.crp}\nAssinatura e carimbo')
        ar.font.size = Pt(9)

    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
