"""Painel — a tela de abertura.

Este app existe para compor dados de vários domínios sem que nenhum deles
precise conhecer os outros (P23). Ele importa; ninguém importa ele.
"""

from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import Count, Q

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from django.utils import timezone

from agenda.models import CANCELAMENTOS, Sessao
from assinaturas.models import DIAS_DE_TESTE, PrecoDaAssinatura
from auditoria.api import Acao, registrar
from core import exportacao
from core.datas import hoje, inicio_da_semana
from core.templatetags.exyo import moeda
from financeiro import servicos as financeiro
from financeiro.models import ContaAReceber
from pacientes.models import Caso, Paciente

from . import notificacoes


def inicio(request):
    """Visitante anônimo vê a landing; quem está logado entra direto na lista
    de pacientes — a tela de trabalho do dia a dia (a agenda e o resto ficam
    no menu do topo)."""
    if request.user.is_authenticated:
        return redirect('pacientes')
    return render(request, 'painel/landing.html', {
        'dias_de_teste': DIAS_DE_TESTE,
        'valor_mensal': PrecoDaAssinatura.atual(),
        'contato': settings.CONTATO_EMAIL,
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


@login_required
def exportar_relatorio(request, formato):
    """O relatório da clínica em PDF ou DOCX: os mesmos números da tela."""
    psicologo = request.user
    segunda = inicio_da_semana(hoje())
    ocupacao = financeiro.ocupacao_da_semana(psicologo, segunda)
    resumo = financeiro.resumo_do_mes(psicologo)
    indicadores = '\n'.join([
        f"- Ocupação desta semana: {ocupacao['percentual']}% "
        f"({ocupacao['ocupados']} de {ocupacao['disponiveis']} min)",
        f'- Ticket médio mensal: R$ {moeda(financeiro.ticket_medio(psicologo))}',
        f"- Taxa de faltas no mês: {resumo['taxa_falta']}%",
    ])
    meses = '\n'.join(
        f"- {l['competencia']:%m/%Y}: faturado R$ {moeda(l['faturado'])} · "
        f"recebido R$ {moeda(l['recebido'])}"
        for l in financeiro.evolucao(psicologo))
    folha = exportacao.Folha(
        titulo='RELATÓRIO DA CLÍNICA',
        subtitulo=f'Emitido em {hoje():%d/%m/%Y}',
        timbre=exportacao.timbre_de(psicologo),
        blocos=[('Indicadores', indicadores), ('Faturamento nos últimos 12 meses', meses)])
    return exportacao.resposta(folha, formato, f'relatorio-da-clinica-{hoje():%Y-%m-%d}')


# ── Ficha do paciente (SES-03 e SES-04) ─────────────────────────────────────
#
# Mora aqui, e não em `pacientes`, porque agrega os três domínios. Em
# `pacientes` o import de `financeiro` fecharia o ciclo
# pacientes → financeiro → agenda → pacientes.

def _paciente_do_psicologo(request, paciente_id):
    """404, e não 403: 403 confirmaria que o paciente existe."""
    from django.shortcuts import get_object_or_404
    return get_object_or_404(Paciente.objetos.do(request.user), pk=paciente_id)


def _frequencia_e_financeiro(sessoes, contas) -> dict:
    """Os indicadores de uma ficha — do paciente ou do atendimento coletivo."""
    # Uma consulta agregada, não uma contagem por status.
    contagem = sessoes.aggregate(
        realizadas=Count('pk', filter=Q(status='realizada')),
        faltas=Count('pk', filter=Q(status='falta')),
        canceladas=Count('pk', filter=Q(status__in=CANCELAMENTOS)),
        agendadas=Count('pk', filter=Q(status='agendada')),
        total=Count('pk'))

    agora = timezone.now()
    pontuadas = contagem['realizadas'] + contagem['faltas']
    return {
        'contagem': contagem,
        # Sessão que já passou e continua agendada é sessão que ninguém pontuou.
        'a_pontuar': sessoes.filter(status='agendada', inicio__lt=agora).count(),
        'proxima': sessoes.ativas().filter(inicio__gte=agora).order_by('inicio').first(),
        'taxa_falta': round(contagem['faltas'] / pontuadas * 100) if pontuadas else 0,
        'saldo_devedor': contas.saldo_devedor(),
        'total_faturado': contas.exclude(situacao='cancelada').total(),
    }


@login_required
def ficha(request, paciente_id):
    """SES-04 — a ficha do paciente com indicadores e situação financeira."""
    paciente = _paciente_do_psicologo(request, paciente_id)
    caso = (Caso.objetos.do(request.user)
            .prefetch_related('condicoes', 'desfechos', 'participacoes__paciente')
            .get(tipo='individual', participacoes__paciente=paciente))

    registrar(Acao.VER, paciente)
    return render(request, 'pacientes/ficha.html', {
        'menu': 'pacientes',
        'aba': 'ficha',
        'paciente': paciente,
        'caso': caso,
        'condicao': caso.condicao_em(),
        'coletivos': (Caso.objetos.do(request.user).coletivos()
                      .do_paciente(paciente).com_participantes()),
        'responsaveis': paciente.responsaveis.all(),
        'contatos': paciente.contatos_de_emergencia.all(),
        **_frequencia_e_financeiro(
            Sessao.objetos.do(request.user).do_paciente(paciente),
            ContaAReceber.objetos.do(request.user).do_paciente(paciente)),
    })


@login_required
def ficha_caso(request, caso_id):
    """A ficha de um atendimento de casal, família ou grupo.

    A frequência aqui é a do **atendimento**: a sessão do casal é uma só, e é
    pontuada uma vez.
    """
    from django.shortcuts import get_object_or_404
    caso = get_object_or_404(
        Caso.objetos.do(request.user).coletivos()
        .prefetch_related('condicoes', 'desfechos', 'participacoes__paciente'),
        pk=caso_id)

    sessoes = Sessao.objetos.do(request.user).filter(caso=caso)
    pagina = Paginator(
        sessoes.select_related('conta').order_by('-inicio'), 50,
    ).get_page(request.GET.get('pagina'))

    registrar(Acao.VER, caso)
    return render(request, 'pacientes/ficha_caso.html', {
        'menu': 'pacientes',
        'caso': caso,
        'condicao': caso.condicao_em(),
        'pagina': pagina,
        **_frequencia_e_financeiro(
            sessoes, ContaAReceber.objetos.do(request.user).filter(caso=caso)),
    })


@login_required
def historico(request, paciente_id):
    """SES-03 — a linha do tempo de sessões."""
    paciente = _paciente_do_psicologo(request, paciente_id)
    futuras_primeiro = request.GET.get('ordem', 'futuras') == 'futuras'

    sessoes = (Sessao.objetos.do(request.user)
               .do_paciente(paciente)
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
