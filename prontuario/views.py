from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.forms import model_to_dict
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from auditoria.api import Acao, registrar
from core import exportacao
from pacientes.models import Paciente

from . import anamneses, ia, servicos
from .documentos import TIPOS, folha_do_registro
from .forms import FormularioDeFicha, FormularioDeNovoRegistro, FormularioDeTema
from .models import FichaClinica, RegistroDeSessao, TemaDeAnamnese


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
def por_paciente(request, paciente_id):
    """PRO-03 — todos os prontuários de um paciente, datados, mais as sessões
    da agenda que já ocorreram e ainda esperam registro."""
    paciente = get_object_or_404(Paciente.objetos.do(request.user), pk=paciente_id)
    if request.method == 'POST':
        # "Escrever prontuário": abre o registro da sessão e já cai no editor.
        # Só vale sessão que ainda espera registro — o segundo clique dá 404
        # em vez de criar outro registro para a mesma sessão.
        pedida = request.POST.get('sessao', '')
        if not pedida.isdigit():
            raise Http404
        sessao = get_object_or_404(
            servicos.sessoes_a_registrar(request.user, paciente), pk=pedida)
        registro = servicos.criar_registro(
            request.user, paciente, timezone.localdate(sessao.inicio), sessao)
        return redirect('editar_registro', registro_id=registro.id)

    registros = (
        RegistroDeSessao.objetos.do(request.user)
        .filter(paciente=paciente)
        .order_by('-data_sessao', '-numero_sessao')
    )
    # `?gerar=1,2,3`: registros recém-criados com relato, para a tela pedir a
    # síntese de cada um em fila. Só entra o que é deste paciente e ainda é
    # rascunho — o que vier a mais na URL é ignorado.
    pedidos = {int(i) for i in request.GET.get('gerar', '').split(',') if i.isdigit()}
    a_gerar = [r.pk for r in registros
               if r.pk in pedidos and r.estado == RegistroDeSessao.RASCUNHO][::-1]
    return render(request, 'prontuario/por_paciente.html', {
        'menu': 'pacientes',
        'paciente': paciente,
        'registros': registros,
        'a_gerar': a_gerar if request.user.usa_ia_no_prontuario else [],
        'sessoes_a_registrar': servicos.sessoes_a_registrar(request.user, paciente),
    })


@login_required
def novo(request):
    """PRO-03 — abre um registro de sessão para um paciente.

    Com `?sessao=<id>` o registro nasce ligado àquela sessão da agenda, com a
    data dela e — no atendimento individual — o paciente já escolhidos.
    """
    sessao, inicial = None, {}
    pedida = request.GET.get('sessao', '')
    pedido_paciente = request.GET.get('paciente', '')
    if pedida.isdigit():
        sessao = get_object_or_404(servicos.sessoes_da_agenda(request.user), pk=pedida)
        inicial = {'sessao': sessao, 'data_sessao': timezone.localdate(sessao.inicio)}
        if sessao.caso.individual:
            inicial['paciente'] = sessao.caso.titular
    elif pedido_paciente.isdigit():
        paciente = get_object_or_404(
            Paciente.objetos.do(request.user), pk=pedido_paciente)
        inicial = {'paciente': paciente}

    formulario = FormularioDeNovoRegistro(
        request.POST or None, psicologo=request.user, initial=inicial)
    if request.method == 'POST' and formulario.is_valid():
        registro = servicos.criar_registro(request.user, **formulario.cleaned_data)
        return redirect('editar_registro', registro_id=registro.id)
    if formulario.is_bound:
        sessao = formulario.cleaned_data.get('sessao')
    return render(request, 'prontuario/novo.html', {
        'menu': 'prontuario',
        'formulario': formulario,
        'sessao': sessao,
    })


def _revisao(request) -> tuple[str, str]:
    return (request.POST.get('evolucao', '').strip(),
            request.POST.get('notas_privativas', '').strip())


def _agir_no_registro(request, registro, acao) -> None:
    """Uma ação da tela do registro. A resposta ao psicólogo sai por mensagem."""
    if acao == 'corrigir':
        if registro.assinado:
            servicos.corrigir(registro)
            messages.success(request, 'Correção aberta. A versão assinada continua '
                             'guardada; assine de novo para gravar a nova.')
        return
    if registro.assinado:
        messages.error(request, 'Registro assinado não se edita. Use "Corrigir".')
        return

    if acao == 'descartar_correcao':
        if registro.versao_vigente is not None:
            servicos.descartar_correcao(registro)
            messages.success(request, 'Correção descartada.')
    elif acao in ('salvar', 'sintetizar'):
        servicos.salvar_relato(registro, request.POST.get('relato', '').strip())
        if acao == 'salvar':
            messages.success(request, 'Relato salvo.')
            return
        try:
            servicos.sintetizar(registro)
        except (ia.ErroDeIA, servicos.IANaoPermitida) as erro:
            messages.error(request, str(erro))
            return
        if settings.OPENAI_ATIVO:
            messages.success(request, f'Prontuário sintetizado ({registro.modelo_usado}).')
        else:
            messages.info(request, 'Síntese gerada em modo demonstrativo (sem '
                          'OPENAI_API_KEY): o texto é simulado.')
    elif acao == 'salvar_revisao':
        servicos.salvar_revisao(registro, *_revisao(request))
        messages.success(request, 'Rascunho salvo.')
    elif acao == 'assinar':
        servicos.salvar_revisao(registro, *_revisao(request))
        try:
            servicos.assinar(registro)
        except ValidationError as erro:
            messages.error(request, erro.messages[0])
            return
        messages.success(request, 'Registro assinado.')


@login_required
def editar(request, registro_id):
    """PRO-03/04 — escrever (ou responder e sintetizar), revisar e assinar."""
    registro = _obter(request, registro_id)

    if request.method == 'POST':
        _agir_no_registro(request, registro, request.POST.get('acao', 'salvar'))
        return redirect('editar_registro', registro_id=registro.id)

    registrar(Acao.VER, registro)
    usa_ia = request.user.usa_ia_no_prontuario
    versoes = list(registro.versoes.all())
    return render(request, 'prontuario/editar.html', {
        'menu': 'prontuario',
        'registro': registro,
        'relato': servicos.relato_de(registro),
        'usa_ia': usa_ia,
        'teto': settings.IA_SINTESES_POR_MES,
        'passou_do_teto': usa_ia and servicos.passou_do_teto(request.user),
        'versoes': versoes[::-1],
        'em_correcao': bool(versoes) and not registro.assinado,
    })


@login_required
@require_POST
def sintetizar(request, registro_id):
    """PRO-04 em JSON — para gerar em fila os prontuários de várias consultas
    registradas de uma vez, uma chamada por registro, sem estourar o tempo de
    uma requisição só."""
    registro = _obter(request, registro_id)
    if registro.assinado or registro.estado != RegistroDeSessao.RASCUNHO:
        return JsonResponse({'erro': 'Este registro já tem prontuário.'}, status=400)
    try:
        servicos.sintetizar(registro)
    except servicos.IANaoPermitida as erro:
        return JsonResponse({'erro': str(erro)}, status=400)
    except ia.ErroDeIA as erro:
        return JsonResponse({'erro': str(erro)}, status=502)
    return JsonResponse({'ok': True})


@login_required
@require_POST
def transcrever(request):
    """PRO-01 — recebe o áudio, transcreve pela OpenAI e o descarta.

    Só bytes em memória; nada é gravado, nem o texto: ele volta em JSON para a
    tela juntar ao que já está na caixa do relato.
    """
    arquivo = request.FILES.get('audio')
    if not arquivo:
        return JsonResponse({'erro': 'Nenhum áudio enviado.'}, status=400)
    if arquivo.size > settings.PRONTUARIO_AUDIO_MAX_BYTES:
        return JsonResponse({'erro': 'Áudio acima do limite permitido.'}, status=400)
    try:
        # Nome do arquivo do cliente é descartado (PRO-03); usamos um fixo.
        texto = servicos.transcrever_audio(request.user, arquivo.read(), 'audio.webm')
    except servicos.IANaoPermitida as erro:
        return JsonResponse({'erro': str(erro)}, status=400)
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
    if tipo not in TIPOS:
        raise Http404('Documento desconhecido.')
    resposta = exportacao.resposta(
        folha_do_registro(registro, tipo), formato,
        f'{tipo}_sessao_{registro.numero_sessao}')
    registrar(Acao.EXPORTAR, registro)
    return resposta


# ── Ficha clínica e anamnese: o que é do paciente, e não de uma sessão ──────

def _paciente(request, paciente_id) -> Paciente:
    return get_object_or_404(Paciente.objetos.do(request.user), pk=paciente_id)


@login_required
def ficha_clinica(request, paciente_id):
    """Demanda, objetivos e encerramento. Salvar grava uma ficha nova; as
    anteriores ficam no histórico."""
    paciente = _paciente(request, paciente_id)
    fichas = list(FichaClinica.objetos.do(request.user).filter(paciente=paciente))
    vigente = fichas[0] if fichas else None
    formulario = FormularioDeFicha(
        request.POST or None, initial=model_to_dict(vigente) if vigente else None)

    if request.method == 'POST' and formulario.is_valid():
        if servicos.salvar_ficha(request.user, paciente, **formulario.cleaned_data):
            messages.success(request, 'Ficha clínica salva.')
        else:
            messages.info(request, 'Nada mudou na ficha clínica.')
        return redirect('ficha_clinica', paciente_id=paciente.pk)

    if vigente is not None:
        registrar(Acao.VER, vigente)
    return render(request, 'prontuario/ficha_clinica.html', {
        'menu': 'pacientes',
        'aba': 'ficha_clinica',
        'paciente': paciente,
        'formulario': formulario,
        'vigente': vigente,
        'anteriores': fichas[1:],
    })


@login_required
def anamnese(request, paciente_id):
    """A anamnese do paciente, pelos temas do roteiro do psicólogo."""
    paciente = _paciente(request, paciente_id)
    da_pessoa = anamneses.anamnese_de(request.user, paciente)
    blocos = anamneses.blocos(request.user, da_pessoa)

    if request.method == 'POST':
        # Só o que veio no envio: tema criado depois de a tela abrir não tem
        # campo nela, e não pode ser lido como "apagado".
        textos = {tema.pk: request.POST[f'tema_{tema.pk}']
                  for tema, _ in blocos if f'tema_{tema.pk}' in request.POST}
        if anamneses.salvar(request.user, paciente, textos) is None:
            messages.info(request, 'Nada escrito ainda — a anamnese continua em branco.')
        else:
            messages.success(request, 'Anamnese salva.')
        return redirect('anamnese_paciente', paciente_id=paciente.pk)

    if da_pessoa is not None:
        registrar(Acao.VER, da_pessoa)
    return render(request, 'prontuario/anamnese.html', {
        'menu': 'pacientes',
        'aba': 'anamnese',
        'paciente': paciente,
        'anamnese': da_pessoa,
        'blocos': blocos,
        'preenchidos': sum(1 for _, texto in blocos if texto),
    })


@login_required
def roteiro(request):
    """O roteiro de anamnese do psicólogo: acrescentar e organizar os temas."""
    formulario = FormularioDeTema(request.POST or None, psicologo=request.user)
    if request.method == 'POST' and formulario.is_valid():
        tema = anamneses.criar_tema(request.user, **formulario.cleaned_data)
        messages.success(request, f'Tema "{tema.titulo}" acrescentado ao seu roteiro.')
        return redirect('roteiro_de_anamnese')

    temas = list(anamneses.roteiro(request.user, com_arquivados=True))
    return render(request, 'prontuario/roteiro.html', {
        'menu': 'prontuario',
        'formulario': formulario,
        'temas': [t for t in temas if not t.arquivado],
        'arquivados': [t for t in temas if t.arquivado],
    })


@login_required
@require_POST
def editar_tema(request, tema_id):
    """Renomear, mover, arquivar ou trazer de volta um tema do roteiro."""
    tema = get_object_or_404(TemaDeAnamnese.objetos.do(request.user), pk=tema_id)
    acao = request.POST.get('acao')
    if acao == 'renomear':
        formulario = FormularioDeTema(request.POST, instance=tema, psicologo=request.user)
        if formulario.is_valid():
            formulario.save()
        else:
            messages.error(request, ' '.join(
                erro for erros in formulario.errors.values() for erro in erros))
    elif acao in ('subir', 'descer'):
        anamneses.mover(tema, para_cima=acao == 'subir')
    elif acao in ('arquivar', 'restaurar'):
        anamneses.arquivar(tema, arquivado=acao == 'arquivar')
    return redirect('roteiro_de_anamnese')
