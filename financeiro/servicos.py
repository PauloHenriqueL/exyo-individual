"""Regras do financeiro.

**Este é o único escritor de `ContaAReceber.valor_pago`.** O campo é
desnormalizado para a listagem não somar recebimentos a cada linha; o preço
disso é ter um dono único. Se a view puder escrever, um dia ela escreve — e o
saldo passa a mentir sem ninguém perceber.

Toda função que mexe em dinheiro roda dentro de `transaction.atomic()`.
"""

from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from agenda.models import Sessao
from core.datas import hoje
from pacientes.models import Caso

from .models import (
    CENTAVO, AplicacaoDeRecebimento, BaixaDeDespesa, ContaAReceber, Recebimento,
)

ZERO = Decimal('0.00')


def _primeiro_dia(dia: date) -> date:
    return dia.replace(day=1)


@transaction.atomic
def faturar_sessao(sessao: Sessao) -> ContaAReceber | None:
    """Gera a conta de uma sessão pontuada (P17 e P18).

    Gera conta a sessão que **entra na cobrança** (`sessao.cobrada`, decidido
    ao pontuar). Sessão agendada ainda não é dívida.

    Idempotente: repontuar não cria uma segunda conta. Mensalista não gera
    conta por sessão — a cobrança dele é mensal (FIN-03).
    """
    psicologo = sessao.psicologo
    caso = sessao.caso
    local = timezone.localtime(sessao.inicio).date()

    if not sessao.cobrada or caso.e_mensalista(local):
        _desfazer_faturamento(sessao)
        return None

    if sessao.conta_id:
        # Do banco, e não de `sessao.conta`: o objeto em memória pode ter sido
        # carregado antes de um recebimento e mostrar `valor_pago` desatualizado.
        conta = ContaAReceber.todos.get(pk=sessao.conta_id)
        # Repontuar de "realizada" para "falta" não muda o valor combinado,
        # mas a conta pode ter sido cancelada antes; reabrimos.
        if conta.situacao == 'cancelada':
            conta.situacao = 'quitada' if conta.valor_pago >= conta.valor else 'aberta'
            conta.save(update_fields=['situacao', 'atualizado_em'])
        return conta

    conta = ContaAReceber.todos.create(
        psicologo=psicologo,
        caso=caso,
        competencia=_primeiro_dia(local),
        origem='sessao',
        descricao=f'Sessão de {local:%d/%m/%Y}',
        valor=sessao.valor,
        vencimento=caso.vencimento_para(local),
    )
    sessao.conta = conta
    sessao.save(update_fields=['conta', 'atualizado_em'])
    return conta


def _desfazer_faturamento(sessao: Sessao) -> None:
    """Sessão que deixou de ser cobrável cancela a conta — se ninguém pagou.

    Conta com pagamento em cima nunca é apagada: o dinheiro entrou, e apagar o
    registro faria o recebimento apontar para o vazio.
    """
    if not sessao.conta_id:
        return

    # Recarregar é obrigatório: `sessao.conta` guarda o estado de quando foi
    # lido, e cancelar uma conta que já recebeu pagamento faria o recebimento
    # apontar para uma conta morta.
    conta = ContaAReceber.todos.get(pk=sessao.conta_id)
    if conta.valor_pago > ZERO:
        return

    conta.situacao = 'cancelada'
    conta.save(update_fields=['situacao', 'atualizado_em'])


def cobra_por_padrao_do(psicologo, status: str) -> bool:
    """Se uma sessão entra na cobrança quando ninguém escolhe (P17).

    Realizada cobra; falta segue o padrão do consultório; cancelamento e
    remarcação não cobram.
    """
    return status == 'realizada' or (status == 'falta' and psicologo.cobrar_falta)


@transaction.atomic
def pontuar_frequencia(sessao: Sessao, status: str,
                       cobrar: bool | None = None) -> ContaAReceber | None:
    """SES-02 — a costura entre agenda e financeiro.

    Muda o status da sessão e acerta a conta correspondente, sempre juntos.
    `cobrar` só é ouvido no cancelamento pelo paciente — o caso do aviso em
    cima da hora; nos demais a cobrança decorre do status.
    """
    sessao.status = status
    sessao.cobrada = (
        bool(cobrar) if status == 'cancelada_paciente' and cobrar is not None
        else cobra_por_padrao_do(sessao.psicologo, status))
    sessao.save(update_fields=['status', 'cobrada', 'atualizado_em'])
    return faturar_sessao(sessao)


@transaction.atomic
def gerar_mensalidades(psicologo=None, referencia: date | None = None) -> dict:
    """FIN-03 — a conta mensal dos atendimentos cobrados por mensalidade.

    Idempotente pela competência: rodar duas vezes no mesmo mês não duplica.
    Fica de fora o atendimento encerrado e o de paciente fora de atendimento
    (em espera ou inativo).
    """
    ref = _primeiro_dia(referencia or hoje())
    casos = (Caso.todos.filter(condicoes__modelo='mensalidade').distinct()
             .select_related('psicologo')
             .prefetch_related('condicoes', 'desfechos', 'participacoes__paciente'))
    if psicologo is not None:
        casos = casos.filter(psicologo=psicologo)

    mensalistas = [
        caso for caso in casos
        if caso.e_mensalista(ref) and not caso.encerrado
        and all(p.status == 'ativo' for p in caso.pacientes)
    ]

    criadas = 0
    for caso in mensalistas:
        ja_existe = ContaAReceber.todos.filter(
            psicologo=caso.psicologo, caso=caso,
            competencia=ref, origem='mensalidade',
        ).exists()
        if ja_existe:
            continue

        ContaAReceber.todos.create(
            psicologo=caso.psicologo,
            caso=caso,
            competencia=ref,
            origem='mensalidade',
            descricao=f'Mensalidade de {ref:%m/%Y}',
            valor=caso.valor_da_sessao(ref),
            vencimento=caso.vencimento_para(ref),
        )
        criadas += 1

    return {'mensalistas': len(mensalistas), 'contas_criadas': criadas}


@transaction.atomic
def registrar_recebimento(*, psicologo, caso, valor: Decimal, data: date,
                          forma: str, observacao: str = '',
                          contas=None) -> Recebimento:
    """FIN-02 — registra o que entrou e abate nas contas abertas.

    Sem `contas`, abate nas mais antigas primeiro — que é como se cobra na
    prática. Pagamento parcial deixa a conta aberta com o saldo certo; sobra
    fica registrada no recebimento sem conta correspondente.
    """
    recebimento = Recebimento.todos.create(
        psicologo=psicologo, caso=caso, valor=valor,
        data=data, forma=forma, observacao=observacao)

    alvos = contas if contas is not None else (
        ContaAReceber.objetos.do(psicologo)
        .abertas().filter(caso=caso).order_by('vencimento', 'pk')
    )

    restante = Decimal(valor)
    for conta in alvos:
        if restante <= ZERO:
            break
        aplicado = min(restante, conta.saldo)
        if aplicado <= ZERO:
            continue

        AplicacaoDeRecebimento.todos.create(
            psicologo=psicologo, recebimento=recebimento,
            conta=conta, valor_aplicado=aplicado)
        restante -= aplicado
        _recalcular(conta)

    return recebimento


@transaction.atomic
def estornar_recebimento(recebimento: Recebimento) -> None:
    """Desfaz o recebimento sem apagá-lo: o histórico precisa mostrar o erro."""
    if recebimento.estornado:
        return

    contas = [a.conta for a in recebimento.aplicacoes.select_related('conta')]
    recebimento.aplicacoes.all().delete()
    recebimento.estornado_em = timezone.now()
    recebimento.save(update_fields=['estornado_em', 'atualizado_em'])

    for conta in contas:
        _recalcular(conta)


@transaction.atomic
def isentar(conta: ContaAReceber, motivo: str) -> None:
    """Perdão pontual (P17). A conta permanece, com o motivo registrado."""
    conta.situacao = 'isenta'
    conta.motivo_isencao = motivo
    conta.save(update_fields=['situacao', 'motivo_isencao', 'atualizado_em'])


def _recalcular(conta: ContaAReceber) -> None:
    """Refaz `valor_pago` a partir das aplicações. **O único escritor.**

    Somar em vez de incrementar: incremento acumula erro quando algo falha no
    meio, e a soma sempre bate com o que está registrado.
    """
    total = conta.aplicacoes.aggregate(t=Sum('valor_aplicado'))['t'] or ZERO
    conta.valor_pago = Decimal(total).quantize(CENTAVO)

    if conta.situacao not in ('isenta', 'cancelada'):
        conta.situacao = 'quitada' if conta.valor_pago >= conta.valor else 'aberta'

    conta.save(update_fields=['valor_pago', 'situacao', 'atualizado_em'])


def resumo_do_mes(psicologo, referencia: date | None = None) -> dict:
    """DASH-01 — os números do mês.

    "A receber" vem das contas; "previsto" vem das sessões futuras. São
    grandezas diferentes e **nunca são somadas** (P18).
    """
    from agenda.models import Sessao as S

    ref = referencia or hoje()
    contas = ContaAReceber.objetos.do(psicologo).na_competencia(ref.year, ref.month)

    recebido = (Recebimento.objetos.do(psicologo)
                .filter(data__year=ref.year, data__month=ref.month,
                        estornado_em__isnull=True)
                .aggregate(t=Sum('valor'))['t'] or ZERO)

    sessoes = S.objetos.do(psicologo).ativas().filter(
        inicio__year=ref.year, inicio__month=ref.month)
    realizadas = sessoes.filter(status='realizada').count()
    faltas = sessoes.filter(status='falta').count()
    pontuadas = realizadas + faltas

    despesas = _total_de_despesas(psicologo, ref)

    return {
        'faturado': contas.exclude(situacao='cancelada').total(),
        'recebido': recebido,
        'a_receber': contas.saldo_devedor(),
        'vencido': contas.vencidas().saldo_devedor(),
        'despesas': despesas,
        'resultado': recebido - despesas,
        'sessoes_no_mes': sessoes.count(),
        'realizadas': realizadas,
        'faltas': faltas,
        'taxa_falta': round(faltas / pontuadas * 100) if pontuadas else 0,
    }


def _total_de_despesas(psicologo, ref: date) -> Decimal:
    """O que **saiu** no mês, pela data do pagamento — despesa a pagar não é
    gasto ainda, e a paga com atraso pesa no mês em que o dinheiro saiu."""
    return (BaixaDeDespesa.objetos.do(psicologo)
            .filter(pago_em__year=ref.year, pago_em__month=ref.month)
            .aggregate(t=Sum('valor'))['t'] or ZERO)


def evolucao(psicologo, meses: int = 12) -> list[dict]:
    """DASH-03 — faturamento e recebimento dos últimos meses."""
    ref = _primeiro_dia(hoje())
    linhas = []

    for atras in range(meses - 1, -1, -1):
        ano = ref.year
        mes = ref.month - atras
        while mes <= 0:
            mes += 12
            ano -= 1
        competencia = date(ano, mes, 1)

        contas = ContaAReceber.objetos.do(psicologo).na_competencia(ano, mes)
        recebido = (Recebimento.objetos.do(psicologo)
                    .filter(data__year=ano, data__month=mes,
                            estornado_em__isnull=True)
                    .aggregate(t=Sum('valor'))['t'] or ZERO)

        linhas.append({
            'competencia': competencia,
            'faturado': contas.exclude(situacao='cancelada').total(),
            'recebido': recebido,
        })

    return linhas


def ocupacao_da_semana(psicologo, segunda: date) -> dict:
    """DASH-03 — quanto das horas disponíveis foi ocupado."""
    from datetime import datetime, time as _time, timedelta as _td

    from django.utils import timezone as _tz

    from agenda.models import Sessao as S
    from contas.models import HorarioAtendimento

    horarios = list(HorarioAtendimento.objetos.do(psicologo))
    minutos_disponiveis = sum(
        (datetime.combine(date.min, h.fim) - datetime.combine(date.min, h.inicio))
        .total_seconds() / 60
        for h in horarios)

    fuso = _tz.get_current_timezone()
    comeco = _tz.make_aware(datetime.combine(segunda, _time.min), fuso)
    fim = _tz.make_aware(datetime.combine(segunda + _td(days=6), _time.max), fuso)

    ocupados = sum(
        s.duracao_min for s in
        S.objetos.do(psicologo).ativas().entre(comeco, fim))

    return {
        'disponiveis': int(minutos_disponiveis),
        'ocupados': ocupados,
        'percentual': round(ocupados / minutos_disponiveis * 100)
                      if minutos_disponiveis else 0,
    }


def ticket_medio(psicologo, meses: int = 6) -> Decimal:
    """Quanto cada atendimento rende, em média, por mês."""
    ref = _primeiro_dia(hoje())
    ano = ref.year
    mes = ref.month - (meses - 1)
    while mes <= 0:
        mes += 12
        ano -= 1

    contas = (ContaAReceber.objetos.do(psicologo)
              .exclude(situacao='cancelada')
              .filter(competencia__gte=date(ano, mes, 1)))

    pacientes = contas.values('caso').distinct().count()
    if not pacientes:
        return ZERO
    return (contas.total() / pacientes / meses).quantize(CENTAVO)
