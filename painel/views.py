"""Painel — a tela de abertura.

Este app existe para compor dados de vários domínios sem que nenhum deles
precise conhecer os outros (P23). Ele importa; ninguém importa ele.
"""

from datetime import date, datetime, time, timedelta

from django.core.paginator import Paginator
from django.db.models import Count, Q

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST
from django.utils import timezone

from agenda.models import Sessao
from core.datas import hoje, inicio_da_semana
from financeiro import servicos as financeiro
from financeiro.models import ContaAReceber
from pacientes.models import Paciente

from . import notificacoes


def _dia_do_parametro(request) -> date:
    bruto = request.GET.get('dia')
    if bruto:
        try:
            return date.fromisoformat(bruto)
        except ValueError:
            pass
    return hoje()


def _limites_do_dia(dia: date):
    fuso = timezone.get_current_timezone()
    return (timezone.make_aware(datetime.combine(dia, time.min), fuso),
            timezone.make_aware(datetime.combine(dia, time.max), fuso))


@login_required
def painel(request):
    """SES-01 — as sessões do dia, mais o que precisa de atenção."""
    dia = _dia_do_parametro(request)
    comeco, fim = _limites_do_dia(dia)

    sessoes = (Sessao.objetos.do(request.user).ativas().entre(comeco, fim)
               .select_related('paciente').order_by('inicio'))

    return render(request, 'painel/painel.html', {
        'menu': 'painel',
        'dia': dia,
        'dia_anterior': dia - timedelta(days=1),
        'dia_seguinte': dia + timedelta(days=1),
        'e_hoje': dia == hoje(),
        'sessoes': sessoes,
        # NOT-02: a tela de abertura mostra tudo, inclusive o que foi
        # dispensado. Dispensar silencia o sino; não resolve a pendência.
        'pendencias': notificacoes.coletar(request.user),
    })


@login_required
def relatorios(request):
    """DASH-03 — ocupação, evolução e ticket médio."""
    segunda = inicio_da_semana(hoje())
    linhas = financeiro.evolucao(request.user)
    teto = max((max(l['faturado'], l['recebido']) for l in linhas), default=0) or 1

    # A altura da barra é calculada aqui: número dentro de `style` no template
    # sairia localizado com vírgula e o CSS descartaria a regra.
    for linha in linhas:
        linha['altura_faturado'] = f"{float(linha['faturado']) / float(teto) * 100:.1f}"
        linha['altura_recebido'] = f"{float(linha['recebido']) / float(teto) * 100:.1f}"

    return render(request, 'painel/relatorios.html', {
        'menu': 'relatorios',
        'resumo': financeiro.resumo_do_mes(request.user),
        'evolucao': linhas,
        'ocupacao': financeiro.ocupacao_da_semana(request.user, segunda),
        'ticket_medio': financeiro.ticket_medio(request.user),
        'semana': segunda,
    })


# ── Ficha do paciente (SES-03 e SES-04) ─────────────────────────────────────
#
# Mora aqui, e não em `pacientes`, porque agrega os três domínios. Em
# `pacientes` o import de `financeiro` fecharia o ciclo
# pacientes → financeiro → agenda → pacientes.

def _paciente_do_psicologo(request, paciente_id):
    """404, e não 403: 403 confirmaria que o paciente existe."""
    from django.shortcuts import get_object_or_404
    return get_object_or_404(Paciente.objetos.do(request.user), pk=paciente_id)


@login_required
def ficha(request, paciente_id):
    """SES-04 — a ficha do paciente com indicadores e situação financeira."""
    paciente = _paciente_do_psicologo(request, paciente_id)

    # Uma consulta agregada, não uma contagem por status.
    contagem = (Sessao.objetos.do(request.user)
                .filter(paciente=paciente)
                .aggregate(
                    realizadas=Count('pk', filter=Q(status='realizada')),
                    faltas=Count('pk', filter=Q(status='falta')),
                    canceladas=Count('pk', filter=Q(status='cancelada')),
                    agendadas=Count('pk', filter=Q(status='agendada')),
                    total=Count('pk')))

    agora = timezone.now()
    proxima = (Sessao.objetos.do(request.user).ativas()
               .filter(paciente=paciente, inicio__gte=agora)
               .order_by('inicio').first())

    # Sessão que já passou e continua agendada é sessão que ninguém pontuou.
    a_pontuar = (Sessao.objetos.do(request.user)
                 .filter(paciente=paciente, status='agendada', inicio__lt=agora)
                 .count())

    contas = ContaAReceber.objetos.do(request.user).filter(paciente=paciente)

    pontuadas = contagem['realizadas'] + contagem['faltas']

    return render(request, 'pacientes/ficha.html', {
        'menu': 'pacientes',
        'aba': 'ficha',
        'paciente': paciente,
        'contagem': contagem,
        'a_pontuar': a_pontuar,
        'proxima': proxima,
        'taxa_falta': round(contagem['faltas'] / pontuadas * 100) if pontuadas else 0,
        'saldo_devedor': contas.saldo_devedor(),
        'total_faturado': contas.exclude(situacao='cancelada').total(),
        'responsaveis': paciente.responsaveis.all(),
    })


@login_required
def historico(request, paciente_id):
    """SES-03 — a linha do tempo de sessões."""
    paciente = _paciente_do_psicologo(request, paciente_id)
    futuras_primeiro = request.GET.get('ordem', 'futuras') == 'futuras'

    sessoes = (Sessao.objetos.do(request.user)
               .filter(paciente=paciente)
               .select_related('conta')
               .order_by('-inicio' if futuras_primeiro else 'inicio'))

    # Paginar acima de 50: um paciente de anos tem centenas de sessões.
    pagina = Paginator(sessoes, 50).get_page(request.GET.get('pagina'))

    return render(request, 'pacientes/historico.html', {
        'menu': 'pacientes',
        'aba': 'historico',
        'paciente': paciente,
        'pagina': pagina,
        'futuras_primeiro': futuras_primeiro,
    })


@login_required
def notificacoes_json(request):
    """NOT-03 — o que o sino mostra, buscado quando a página carrega.

    Por `fetch`, e não por context processor: um context processor rodaria estas
    consultas em **toda** página do sistema, inclusive nas telas que já têm o
    número de queries vigiado por teste.
    """
    itens = notificacoes.pendentes(request.user)
    return JsonResponse({
        'total': len(itens),
        'itens': [
            {'chave': n.chave, 'tipo': n.tipo, 'texto': n.texto,
             'url': n.url, 'urgente': n.urgente}
            for n in itens
        ],
    })


@login_required
@require_POST
def dispensar_notificacao(request):
    """NOT-03 — silenciar um aviso no estado atual."""
    chave = request.POST.get('chave', '')
    if not notificacoes.dispensar(request.user, chave):
        # Já resolvido, ou chave que não pertence a este psicólogo.
        return JsonResponse({'ok': False}, status=404)
    return JsonResponse({'ok': True, 'total': len(notificacoes.pendentes(request.user))})
