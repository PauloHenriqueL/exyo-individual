from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.datas import hoje, inicio_da_semana

from . import servicos
from .calendarios import link_do_google
from .emails import enviar_confirmacao
from .google import ErroDoGoogleAgenda
from core.redirecionamento import destino_seguro
from pacientes.models import Caso

from .forms import (
    FormularioDeBloqueio, FormularioDeDesfecho, FormularioDeRecorrencia,
    FormularioDeSessao,
)
from .models import CANCELAMENTOS, Bloqueio, Recorrencia, Sessao


def _semana_do_parametro(request) -> date:
    bruto = request.GET.get('semana')
    if bruto:
        try:
            return inicio_da_semana(date.fromisoformat(bruto))
        except ValueError:
            pass
    return inicio_da_semana(hoje())


@login_required
def semana(request):
    """AGD-01 — a grade semanal."""
    segunda = _semana_do_parametro(request)
    grade = servicos.montar_semana(request.user, segunda)

    return render(request, 'agenda/semana.html', {
        'menu': 'agenda',
        'semana': segunda,
        'semana_anterior': segunda - timedelta(days=7),
        'semana_seguinte': segunda + timedelta(days=7),
        'e_semana_atual': segunda == inicio_da_semana(hoje()),
        'grade': grade,
        'hoje': hoje(),
    })


def _voltar_para_a_semana(momento) -> str:
    """A semana no fuso do consultório, não em UTC.

    `momento.date()` devolveria a data em UTC: domingo 22h em São Paulo é
    segunda 01h em UTC, e o usuário voltaria para a semana seguinte.
    """
    dia = timezone.localtime(momento).date()
    return f"/agenda/?semana={inicio_da_semana(dia).isoformat()}"


@login_required
@require_POST
def conectar_google(request):
    """O botão "Conectar ao Google Agenda" da agenda: cria o calendário desta
    conta e manda o convite, sem esperar o cron (GCAL-01). Quem já tem recebe o
    convite de novo — é a mesma chamada, idempotente.

    Com a integração desligada no servidor o cliente seria o falso, que
    "criaria" um calendário de mentira: melhor dizer que ainda não dá.
    """
    if not settings.GOOGLE_AGENDA_ATIVO:
        messages.error(request, 'A conexão com o Google Agenda ainda não está '
                       'ligada neste servidor. Sua agenda aqui funciona normalmente.')
        return redirect('agenda')
    try:
        servicos.provisionar_calendario(request.user)
    except ErroDoGoogleAgenda as erro:
        messages.error(request, f'Não foi possível conectar ao Google Agenda: {erro}')
    else:
        messages.success(
            request, f'Convite do calendário enviado para {request.user.email}. '
            'Aceite-o no e-mail para as consultas aparecerem no seu Google Agenda.')
    return redirect('agenda')


@login_required
def valor_do_caso(request):
    """O valor que a sessão terá para um caso (o combinado do paciente ou o
    padrão do consultório), para preencher o campo ao escolher o paciente sem
    recarregar a página (AGD-02)."""
    bruto = request.GET.get('caso', '')
    if not bruto.isdigit():
        raise Http404
    caso = get_object_or_404(Caso.objetos.do(request.user), pk=bruto)
    return JsonResponse({'valor': f'{caso.valor_da_sessao():.2f}'})


@login_required
def nova_sessao(request):
    """AGD-02 — agendar."""
    inicial = {}
    if request.GET.get('dia'):
        inicial['data'] = request.GET['dia']
    if request.GET.get('hora'):
        inicial['hora'] = request.GET['hora']
    if request.GET.get('caso'):
        inicial['caso'] = request.GET['caso']

    formulario = FormularioDeSessao(
        request.POST or None, psicologo=request.user, initial=inicial)

    if request.method == 'POST' and formulario.is_valid():
        sessao = formulario.save()
        # Espelho e aviso são efeitos, não requisitos: se qualquer um falhar, a
        # sessão continua marcada. Nenhum dos dois levanta.
        servicos.espelhar_sessao(sessao)
        enviar_confirmacao(sessao)
        messages.success(
            request,
            f'Sessão de {sessao.caso.nome_de_tratamento} marcada.')
        for aviso in formulario.avisos:
            messages.warning(request, aviso)
        return redirect(_voltar_para_a_semana(sessao.inicio))

    return render(request, 'agenda/formulario_sessao.html', {
        'menu': 'agenda',
        'formulario': formulario,
        'sessao': None,
    })


@login_required
def editar_sessao(request, sessao_id):
    sessao = get_object_or_404(Sessao.objetos.do(request.user), pk=sessao_id)
    formulario = FormularioDeSessao(
        request.POST or None, instance=sessao, psicologo=request.user)

    if request.method == 'POST' and formulario.is_valid():
        salva = formulario.save()
        servicos.espelhar_sessao(salva)
        enviar_confirmacao(salva)
        messages.success(request, 'Sessão atualizada.')
        for aviso in formulario.avisos:
            messages.warning(request, aviso)
        return redirect(_voltar_para_a_semana(salva.inicio))

    return render(request, 'agenda/formulario_sessao.html', {
        'menu': 'agenda',
        'formulario': formulario,
        'sessao': sessao,
        # CAL-01: link montado na hora, sem OAuth e sem estado. Serve o
        # psicólogo que quer a consulta na agenda pessoal dele — o paciente
        # recebe `.ics`, que é o único caminho que propaga remarcação.
        'link_google': link_do_google(
            sessao, titulo=servicos.titulo_do_evento(sessao)),
    })


@login_required
def cancelar_sessao(request, sessao_id):
    sessao = get_object_or_404(Sessao.objetos.do(request.user), pk=sessao_id)
    if request.method == 'POST':
        # Nunca apaga (P21): cancelar é mudar o status, e o histórico fica.
        # Quem cancelou entra no relatório da clínica; sem dizer, foi o paciente.
        quem = request.POST.get('quem')
        sessao.status = quem if quem in CANCELAMENTOS else 'cancelada_paciente'
        sessao.cobrada = False
        sessao.save(update_fields=['status', 'cobrada', 'atualizado_em'])
        # Some do Google e da agenda do paciente; a sessão e a conta a receber
        # continuam aqui (G11).
        servicos.espelhar_sessao(sessao)
        enviar_confirmacao(sessao, cancelada=True)
        messages.success(request, 'Sessão cancelada. O registro continua no histórico.')
    return redirect(_voltar_para_a_semana(sessao.inicio))


@login_required
def novo_bloqueio(request):
    """AGD-05 — bloquear tempo."""
    inicial = {'data': request.GET.get('dia')} if request.GET.get('dia') else {}
    formulario = FormularioDeBloqueio(
        request.POST or None, psicologo=request.user, initial=inicial)

    if request.method == 'POST' and formulario.is_valid():
        bloqueio = formulario.save()
        messages.success(request, f'"{bloqueio.titulo}" bloqueado na agenda.')
        return redirect(_voltar_para_a_semana(bloqueio.inicio))

    return render(request, 'agenda/formulario_bloqueio.html', {
        'menu': 'agenda',
        'formulario': formulario,
    })


@login_required
def remover_bloqueio(request, bloqueio_id):
    bloqueio = get_object_or_404(Bloqueio.objetos.do(request.user), pk=bloqueio_id)
    quando = bloqueio.inicio
    if request.method == 'POST':
        bloqueio.delete()
        messages.success(request, 'Bloqueio removido.')
    return redirect(_voltar_para_a_semana(quando))


# ── Recorrência (AGD-03) ────────────────────────────────────────────────────

@login_required
def recorrencias(request):
    return render(request, 'agenda/recorrencias.html', {
        'menu': 'agenda',
        'recorrencias': (Recorrencia.objetos.do(request.user)
                         .select_related('caso')
                         .prefetch_related('caso__participacoes__paciente')),
    })


@login_required
def nova_recorrencia(request):
    formulario = FormularioDeRecorrencia(request.POST or None, psicologo=request.user)

    if request.method == 'POST' and formulario.is_valid():
        recorrencia = formulario.save()
        criadas = servicos.materializar(recorrencia)
        messages.success(
            request,
            f'Horário fixo criado. {criadas} sessões foram marcadas nas '
            f'próximas semanas.')
        return redirect('recorrencias')

    return render(request, 'agenda/formulario_recorrencia.html', {
        'menu': 'agenda',
        'formulario': formulario,
    })


@login_required
def encerrar_recorrencia(request, recorrencia_id):
    recorrencia = get_object_or_404(
        Recorrencia.objetos.do(request.user), pk=recorrencia_id)
    if request.method == 'POST':
        apagadas = servicos.encerrar(recorrencia)
        messages.success(
            request,
            f'Horário fixo encerrado. {apagadas} sessões futuras foram '
            f'desmarcadas; o passado e o que você remarcou à mão continuam lá.')
    return redirect('recorrencias')


# ── Encerramento e retomada do atendimento ──────────────────────────────────

def _caso_do_psicologo(request, caso_id) -> Caso:
    return get_object_or_404(
        Caso.objetos.do(request.user).com_participantes(), pk=caso_id)


@login_required
def encerrar_caso(request, caso_id):
    """Registra o desfecho. Ninguém apaga (P21): o histórico fica."""
    caso = _caso_do_psicologo(request, caso_id)
    if caso.encerrado:
        return redirect(caso.get_absolute_url())

    formulario = FormularioDeDesfecho(request.POST or None)
    if request.method == 'POST' and formulario.is_valid():
        servicos.encerrar_caso(caso, **formulario.cleaned_data)
        messages.success(
            request,
            f'Atendimento de {caso.nome_de_tratamento} encerrado. '
            'O histórico continua aqui, e dá para retomar depois.')
        return redirect(caso.get_absolute_url())

    return render(request, 'agenda/encerrar_caso.html', {
        'menu': 'pacientes',
        'caso': caso,
        'formulario': formulario,
    })


@login_required
def retomar_caso(request, caso_id):
    caso = _caso_do_psicologo(request, caso_id)
    if request.method == 'POST' and servicos.retomar_caso(caso):
        messages.success(request, f'{caso.nome_de_tratamento} voltou a ser atendido.')
    return redirect(destino_seguro(
        request, request.POST.get('proximo'), caso.get_absolute_url()))


@login_required
def reenviar_convite_google(request):
    """GCAL-02 — reenviar o convite do calendário compartilhado.

    Esta view vive em `agenda` e não em `contas` porque `contas` está acima na
    cadeia da P2 e não pode importar daqui. O template do consultório só lê
    `user.google_calendar_id`, que é coluna — ler não cria dependência.

    Um botão só serve aos dois casos da G21 e da G24 — "nunca aceitei o
    convite" e "removi o calendário sem querer" — porque não temos como
    distinguir um do outro: não lemos a `CalendarList` dele.
    """
    if request.method != 'POST':
        return redirect('configuracao')

    try:
        servicos.compartilhar_calendario(request.user)
    except ErroDoGoogleAgenda as erro:
        messages.error(request, f'Não foi possível reenviar o convite: {erro}')
    else:
        messages.success(
            request,
            f'Convite reenviado para {request.user.email}. '
            'Aceite-o para o calendário aparecer na sua lista.')
    return redirect('configuracao')
