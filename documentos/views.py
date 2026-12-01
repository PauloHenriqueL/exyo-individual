"""Telas dos documentos clínicos, do prontuário geral e dos arquivos do paciente.

Ler, baixar e exportar entram na trilha de auditoria: é quando o conteúdo é
visto ou deixa o sistema.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import content_disposition_header
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from auditoria.api import Acao, registrar
from core import exportacao
from pacientes.models import Paciente

from . import guarda, modelos, prontuario_geral, servicos
from .forms import FormularioDeArquivo, FormularioDeDocumento
from .models import ArquivoDoPaciente, Documento, DocumentoEmitido

GRUPOS = [
    ('As modalidades da Res. CFP nº 06/2019',
     [m for m in modelos.CATALOGO if m.grupo == 'documento']),
    ('Termos de apoio', [m for m in modelos.CATALOGO if m.grupo == 'apoio']),
]


def _paciente(request, paciente_id) -> Paciente:
    """404, e não 403, quando o paciente é de outro psicólogo."""
    return get_object_or_404(Paciente.objetos.do(request.user), pk=paciente_id)


def _documento(request, documento_id) -> Documento:
    return get_object_or_404(
        Documento.objetos.do(request.user).select_related('paciente', 'psicologo'),
        pk=documento_id)


def _arquivo(request, arquivo_id) -> ArquivoDoPaciente:
    return get_object_or_404(ArquivoDoPaciente.objetos.do(request.user), pk=arquivo_id)


# ── Documentos ──────────────────────────────────────────────────────────────

@login_required
def lista(request):
    """A entrada: os modelos disponíveis e os documentos já escritos."""
    return render(request, 'documentos/lista.html', {
        'menu': 'documentos',
        'grupos': GRUPOS,
        'documentos': Documento.objetos.do(request.user).select_related('paciente'),
        'versao_da_norma': modelos.VERSAO_DA_NORMA,
        'resolucao': modelos.RESOLUCAO_06_2019,
        'manual': modelos.MANUAL_CFP,
    })


def _escrever(request, modelo, *, documento=None, paciente=None):
    """O mesmo fluxo cria e edita o rascunho."""
    inicial = documento.dados if documento else servicos.sugestoes(modelo, request.user, paciente)
    formulario = FormularioDeDocumento(
        request.POST or None, modelo=modelo, psicologo=request.user,
        initial={**inicial, 'paciente': paciente})

    if request.method == 'POST' and formulario.is_valid():
        dados = formulario.cleaned_data
        documento = servicos.salvar_rascunho(
            request.user, modelo, dados, paciente=dados['paciente'], documento=documento)
        if request.POST.get('acao') != 'emitir':
            messages.success(request, 'Rascunho salvo.')
            return redirect('editar_documento', documento_id=documento.pk)
        try:
            servicos.emitir(documento)
        except ValidationError as erro:
            # O que foi escrito não se perde, e a volta é para a tela
            # **desse** rascunho: ficar na de "novo" criaria outro a cada
            # tentativa.
            messages.error(request, f'{erro.messages[0]} O rascunho ficou salvo.')
            return redirect('editar_documento', documento_id=documento.pk)
        messages.success(
            request, 'Documento emitido. A cópia fica guardada como foi entregue.')
        return redirect('documento', documento_id=documento.pk)

    return render(request, 'documentos/formulario.html', {
        'menu': 'documentos',
        'modelo': modelo,
        'documento': documento,
        'formulario': formulario,
        'versao_da_norma': modelos.VERSAO_DA_NORMA,
        'resolucao': modelos.RESOLUCAO_06_2019,
        'manual': modelos.MANUAL_CFP,
    })


@login_required
def novo(request, codigo):
    modelo = modelos.obter(codigo)
    if modelo is None:
        raise Http404('Modelo de documento inexistente.')
    paciente = (_paciente(request, request.GET['paciente'])
                if request.GET.get('paciente', '').isdecimal() else None)
    return _escrever(request, modelo, paciente=paciente)


@login_required
def editar(request, documento_id):
    documento = _documento(request, documento_id)
    if not documento.rascunho:
        if request.method == 'POST':
            messages.error(
                request, 'Documento emitido não se altera. Crie um novo a partir dele.')
        return redirect('documento', documento_id=documento.pk)
    if request.method == 'GET':
        registrar(Acao.VER, documento)
    return _escrever(request, documento.definicao, documento=documento,
                     paciente=documento.paciente)


@login_required
def ler(request, documento_id):
    """O documento composto, como sai no papel — é daqui que se imprime."""
    documento = _documento(request, documento_id)
    registrar(Acao.VER, documento)
    return render(request, 'documentos/ler.html', {
        'menu': 'documentos',
        'documento': documento,
        'folha': servicos.folha_do_documento(documento),
        'faltando': servicos.faltando(documento) if documento.rascunho else [],
    })


@login_required
def exportar(request, documento_id, formato):
    """PDF ou DOCX, da mesma composição da tela. Rascunho sai marcado."""
    documento = _documento(request, documento_id)
    nome = slugify(f'{documento.nome} {documento.atendido}')
    resposta = exportacao.resposta(
        servicos.folha_do_documento(documento), formato,
        f'rascunho-{nome}' if documento.rascunho else nome)
    registrar(Acao.EXPORTAR, documento)
    return resposta


@login_required
@require_POST
def excluir(request, documento_id):
    documento = _documento(request, documento_id)
    paciente = documento.paciente
    try:
        documento.delete()
    except DocumentoEmitido as erro:
        messages.error(request, str(erro))
        return redirect('documento', documento_id=documento.pk)
    messages.success(request, 'Rascunho excluído.')
    if paciente is not None:
        return redirect('documentos_paciente', paciente_id=paciente.pk)
    return redirect('documentos')


@login_required
@require_POST
def duplicar(request, documento_id):
    novo_rascunho = servicos.duplicar(_documento(request, documento_id))
    messages.success(
        request, 'Rascunho criado a partir do documento. O original continua guardado.')
    return redirect('editar_documento', documento_id=novo_rascunho.pk)


# ── Na ficha do paciente ────────────────────────────────────────────────────

@login_required
def do_paciente(request, paciente_id):
    """A aba Documentos da ficha: o que foi produzido sobre o paciente e o
    que foi guardado de fora, num lugar só."""
    paciente = _paciente(request, paciente_id)
    return render(request, 'documentos/do_paciente.html', {
        'menu': 'pacientes',
        'aba': 'documentos',
        'paciente': paciente,
        'grupos': GRUPOS,
        'documentos': Documento.objetos.do(request.user).filter(paciente=paciente),
        'arquivos': ArquivoDoPaciente.objetos.do(request.user).filter(paciente=paciente),
        'formulario': FormularioDeArquivo(),
    })


@login_required
def prontuario(request, paciente_id):
    """O prontuário geral: as quatro partes da Res. CFP nº 001/2009 numa folha."""
    paciente = _paciente(request, paciente_id)
    registrar(Acao.VER, paciente)
    return render(request, 'documentos/prontuario_geral.html', {
        'menu': 'pacientes',
        'aba': 'documentos',
        'paciente': paciente,
        'folha': prontuario_geral.folha_do_prontuario(request.user, paciente),
        'sem_assinatura': prontuario_geral.sem_assinatura(request.user, paciente),
        'orientacoes': prontuario_geral.ORIENTACOES,
        'versao_da_norma': prontuario_geral.VERSAO_DA_NORMA,
        'resolucao': prontuario_geral.RESOLUCAO_01_2009,
        'manual': modelos.MANUAL_CFP,
    })


@login_required
def exportar_prontuario(request, paciente_id, formato):
    """A cópia a que a pessoa atendida tem direito, em PDF ou DOCX."""
    paciente = _paciente(request, paciente_id)
    resposta = exportacao.resposta(
        prontuario_geral.folha_do_prontuario(request.user, paciente), formato,
        slugify(f'prontuario {paciente.nome_completo}'))
    registrar(Acao.EXPORTAR, paciente)
    return resposta


# ── Arquivos do paciente ────────────────────────────────────────────────────

@login_required
@require_POST
def enviar_arquivo(request, paciente_id):
    paciente = _paciente(request, paciente_id)
    formulario = FormularioDeArquivo(request.POST, request.FILES)
    erros = [erro for lista in formulario.errors.values() for erro in lista]
    if not erros:
        dados = formulario.cleaned_data
        try:
            guarda.guardar(
                request.user, paciente, guarda.conferir(dados['arquivo']),
                titulo=dados['titulo'], tipo=dados['tipo'], restrito=dados['restrito'])
        except ValidationError as erro:
            erros = erro.messages
    for erro in erros:
        messages.error(request, erro)
    if not erros:
        messages.success(request, 'Arquivo guardado.')
    # Com ou sem erro, a volta é para a aba: é lá que o arquivo aparece.
    return redirect('documentos_paciente', paciente_id=paciente.pk)


@login_required
def baixar_arquivo(request, arquivo_id):
    arquivo = _arquivo(request, arquivo_id)
    resposta = HttpResponse(guarda.conteudo(arquivo), content_type=arquivo.tipo_mime)
    resposta['Content-Disposition'] = content_disposition_header(True, arquivo.nome_do_arquivo)
    resposta['Cache-Control'] = 'private, no-store'
    return resposta


@login_required
@require_POST
def apagar_arquivo(request, arquivo_id):
    arquivo = _arquivo(request, arquivo_id)
    paciente_id = arquivo.paciente_id
    arquivo.delete()
    messages.success(request, 'Arquivo apagado.')
    return redirect('documentos_paciente', paciente_id=paciente_id)
