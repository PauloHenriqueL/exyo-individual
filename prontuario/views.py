from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from auditoria.api import Acao, registrar

from . import ia, servicos
from .documentos import MetaDocumento, montar_docx, montar_pdf
from .forms import FormularioDeNovoRegistro
from .models import PERGUNTAS, RegistroDeSessao


def _obter(request, registro_id) -> RegistroDeSessao:
    """404, e não 403, quando o registro é de outro psicólogo (FUND-05)."""
    return get_object_or_404(
        RegistroDeSessao.objetos.do(request.user), pk=registro_id)


@login_required
def lista(request):
    """PRO-03 — porta de entrada do prontuário: os registros do psicólogo."""
    registros = (
        RegistroDeSessao.objetos.do(request.user)
        .select_related('paciente')
    )
    return render(request, 'prontuario/lista.html', {
        'menu': 'prontuario',
        'registros': registros,
    })


@login_required
def novo(request):
    """PRO-03 — abre um registro de sessão para um paciente."""
    formulario = FormularioDeNovoRegistro(request.POST or None, psicologo=request.user)
    if request.method == 'POST' and formulario.is_valid():
        registro = servicos.criar_registro(
            request.user,
            formulario.cleaned_data['paciente'],
            formulario.cleaned_data['data_sessao'],
        )
        return redirect('editar_registro', registro_id=registro.id)
    return render(request, 'prontuario/novo.html', {
        'menu': 'prontuario',
        'formulario': formulario,
    })


def _coletar_respostas(request) -> dict:
    return {
        p['numero']: request.POST.get(f'pergunta_{p["numero"]}', '').strip()
        for p in PERGUNTAS
    }


@login_required
def editar(request, registro_id):
    """PRO-03/04 — responder as perguntas, sintetizar, revisar e assinar."""
    registro = _obter(request, registro_id)

    if request.method == 'POST':
        if registro.assinado:
            messages.error(request, 'Registro assinado não pode ser editado.')
            return redirect('editar_registro', registro_id=registro.id)
        acao = request.POST.get('acao', 'salvar')

        if acao in ('salvar', 'sintetizar'):
            servicos.salvar_respostas(registro, _coletar_respostas(request))
            if acao == 'sintetizar':
                try:
                    servicos.sintetizar(registro)
                except ia.ErroDeIA as erro:
                    messages.error(request, str(erro))
                    return redirect('editar_registro', registro_id=registro.id)
                if settings.OPENAI_ATIVO:
                    messages.success(
                        request, f'Prontuário sintetizado ({registro.modelo_usado}).')
                else:
                    messages.info(
                        request, 'Síntese gerada em modo demonstrativo (sem '
                        'OPENAI_API_KEY): o texto é simulado.')
            else:
                messages.success(request, 'Respostas salvas.')

        elif acao == 'salvar_revisao':
            servicos.salvar_revisao(
                registro,
                request.POST.get('evolucao', '').strip(),
                request.POST.get('notas_privativas', '').strip())
            messages.success(request, 'Revisão salva.')

        elif acao == 'assinar':
            servicos.salvar_revisao(
                registro,
                request.POST.get('evolucao', '').strip(),
                request.POST.get('notas_privativas', '').strip())
            servicos.assinar(registro)
            messages.success(request, 'Registro assinado.')

        return redirect('editar_registro', registro_id=registro.id)

    registrar(Acao.VER, registro)
    respostas = {r.numero: r.texto for r in registro.respostas.all()}
    perguntas = [{**p, 'texto': respostas.get(p['numero'], '')} for p in PERGUNTAS]
    return render(request, 'prontuario/editar.html', {
        'menu': 'prontuario',
        'registro': registro,
        'perguntas': perguntas,
    })


@login_required
def transcrever(request, registro_id, numero):
    """PRO-01 — recebe o áudio, transcreve pela OpenAI e o descarta.

    Só bytes em memória; nada é gravado. Resposta JSON para a tela preencher o
    campo sem recarregar.
    """
    registro = _obter(request, registro_id)
    if request.method != 'POST':
        return JsonResponse({'erro': 'Método inválido.'}, status=405)
    if registro.assinado:
        return JsonResponse({'erro': 'Registro assinado.'}, status=400)
    if int(numero) not in [p['numero'] for p in PERGUNTAS]:
        return JsonResponse({'erro': 'Pergunta inválida.'}, status=400)

    arquivo = request.FILES.get('audio')
    if not arquivo:
        return JsonResponse({'erro': 'Nenhum áudio enviado.'}, status=400)
    if arquivo.size > settings.PRONTUARIO_AUDIO_MAX_BYTES:
        return JsonResponse({'erro': 'Áudio acima do limite permitido.'}, status=400)

    # Nome do arquivo do cliente é descartado (PRO-03); usamos um fixo.
    conteudo = arquivo.read()
    try:
        texto = servicos.transcrever_audio(registro, int(numero), conteudo, 'audio.webm')
    except ia.ErroDeIA as erro:
        return JsonResponse({'erro': str(erro)}, status=502)
    return JsonResponse({'texto': texto, 'demonstrativo': not settings.OPENAI_ATIVO})


@login_required
def baixar(request, registro_id, tipo, formato):
    """PRO-05 — monta o documento a cada download, do texto salvo.

    Evolução e notas privativas nunca convivem no mesmo arquivo: cada download é
    um ou o outro. Só a evolução leva assinatura.
    """
    registro = _obter(request, registro_id)
    if tipo not in ('evolucao', 'notas') or formato not in ('pdf', 'docx'):
        raise Http404('Documento desconhecido.')

    registrar(Acao.EXPORTAR, registro)
    com_assinatura = tipo == 'evolucao'
    texto = registro.evolucao if com_assinatura else registro.notas_privativas
    titulo = ('Prontuário Psicológico — Registro de Evolução' if com_assinatura
              else 'Notas Privativas de Supervisão')
    meta = MetaDocumento(
        profissional=registro.psicologo.nome_completo,
        crp=registro.psicologo.crp or 'CRP não informado',
        abordagem=getattr(registro.psicologo, 'abordagem', ''),
        paciente=str(registro.paciente),
        numero_sessao=registro.numero_sessao,
        data_sessao=registro.data_sessao.strftime('%d/%m/%Y'),
        titulo=titulo,
        com_assinatura=com_assinatura,
    )
    if formato == 'pdf':
        conteudo = montar_pdf(texto, meta)
        content_type = 'application/pdf'
    else:
        conteudo = montar_docx(texto, meta)
        content_type = ('application/vnd.openxmlformats-officedocument'
                        '.wordprocessingml.document')

    nome = f'{tipo}_sessao_{registro.numero_sessao}.{formato}'
    resposta = HttpResponse(conteudo, content_type=content_type)
    resposta['Content-Disposition'] = f'attachment; filename="{nome}"'
    resposta['Cache-Control'] = 'private, no-store'
    return resposta
