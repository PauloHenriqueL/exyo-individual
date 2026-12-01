"""Despesas, outros ganhos e o fluxo de caixa.

**A ocorrência é cálculo, não registro.** A despesa mensal é uma linha; o que
ela gera em cada mês sai daqui. Gravado é só o que o psicólogo informa: a regra
e a baixa de cada mês ("paguei", "recebi").

**Dois relógios, de propósito.** A tela do mês mostra a ocorrência no mês em
que ela **vence**, paga ou não — é a lista do que há para pagar. O fluxo de
caixa, o livro caixa e a previsão do IRPF contam a baixa no mês em que o
dinheiro **andou** (`pago_em`, `recebido_em`): regime de caixa.

Despesa e ganho de fora são a mesma regra dos dois lados do caixa, então o que
é igual passa pelo mesmo caminho (`regra.baixas`).
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Sum

from core.datas import hoje

from .models import (
    BaixaDeDespesa, ContaAReceber, Despesa, Recebimento, RecebimentoExterno,
    ReceitaExterna, RegraMensal,
)

ZERO = Decimal('0.00')


@dataclass
class Ocorrencia:
    """Uma regra num mês: o que vence, quando, e se já teve baixa."""

    regra: RegraMensal
    mes: date
    vencimento: date
    baixa: BaixaDeDespesa | RecebimentoExterno | None = None

    @property
    def quitada(self) -> bool:
        return self.baixa is not None

    @property
    def valor(self) -> Decimal:
        """Com baixa, vale o que andou no caixa; em aberto, o valor cadastrado."""
        return self.baixa.valor if self.baixa else self.regra.valor

    @property
    def atrasada(self) -> bool:
        return not self.quitada and self.vencimento < hoje()


def _meses(de: date, ate: date):
    ano, mes = de.year, de.month
    while (ano, mes) <= (ate.year, ate.month):
        yield date(ano, mes, 1)
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)


def ocorrencias(regras, de: date, ate: date) -> list[Ocorrencia]:
    """As ocorrências entre o mês de `de` e o de `ate`, por vencimento.

    `regras` é a consulta já com o dono: `Despesa.objetos.do(psicologo)`.
    """
    saida = []
    for regra in regras.que_ocorrem_entre(de, ate):
        baixas = {baixa.mes: baixa for baixa in regra.baixas.all()}
        saida += [
            Ocorrencia(regra, mes, regra.vencimento_em(mes), baixas.get(mes))
            for mes in _meses(de, ate) if regra.ocorre_em(mes)
        ]
    return sorted(saida, key=lambda o: (o.vencimento, o.regra.descricao))


def ocorrencias_do_mes(regras, mes: date) -> list[Ocorrencia]:
    return ocorrencias(regras, mes, mes)


def _mes_livre(regra: RegraMensal, mes: date, quando: date) -> date:
    """Confere se cabe uma baixa e devolve o mês como é guardado."""
    mes = mes.replace(day=1)
    if not regra.ocorre_em(mes):
        raise ValidationError('Este lançamento não existe neste mês.')
    if quando > hoje():
        raise ValidationError(
            'A data não pode estar no futuro: marca-se quando o dinheiro anda.')
    if regra.baixas.filter(mes=mes).exists():
        raise ValidationError('Este mês já está marcado.')
    return mes


@transaction.atomic
def pagar(despesa: Despesa, mes: date, *, pago_em: date | None = None,
          valor: Decimal | None = None, comprovante=None) -> BaixaDeDespesa:
    """Marca a despesa daquele mês como paga. Sem data, hoje; sem valor, o cadastrado."""
    pago_em = pago_em or hoje()
    return despesa.baixas.create(
        psicologo=despesa.psicologo, mes=_mes_livre(despesa, mes, pago_em),
        pago_em=pago_em, valor=valor or despesa.valor, comprovante=comprovante)


@transaction.atomic
def lancar_despesa(despesa: Despesa, *, ja_paga: bool, comprovante=None) -> Despesa:
    """Lançar o que já foi pago é um passo só: nasce a despesa e a baixa do
    mês dela, com a data informada valendo como a do pagamento."""
    despesa.save()
    if ja_paga:
        pagar(despesa, despesa.vencimento, pago_em=despesa.vencimento,
              comprovante=comprovante)
    return despesa


@transaction.atomic
def receber(receita: ReceitaExterna, mes: date, *, recebido_em: date | None = None,
            valor: Decimal | None = None) -> RecebimentoExterno:
    """Marca o ganho daquele mês como recebido. Sem data, hoje; sem valor, o cadastrado."""
    recebido_em = recebido_em or hoje()
    return receita.baixas.create(
        psicologo=receita.psicologo, mes=_mes_livre(receita, mes, recebido_em),
        recebido_em=recebido_em, valor=valor or receita.valor)


@transaction.atomic
def desfazer(regra: RegraMensal, mes: date) -> None:
    """Marcou por engano: a baixa daquele mês sai, e a ocorrência volta a ficar em aberto."""
    baixa = regra.baixas.filter(mes=mes.replace(day=1)).first()
    if baixa is None:
        raise ValidationError('Este mês não está marcado.')
    baixa.delete()


@transaction.atomic
def encerrar(regra: RegraMensal, ultimo_mes: date) -> None:
    """A regra mensal deixa de aparecer depois de `ultimo_mes`. O que já teve baixa fica."""
    if not regra.mensal:
        raise ValidationError(
            'Só se encerra o que repete todo mês. O de um mês só se exclui.')
    regra.fim = ultimo_mes.replace(day=1)
    regra.clean()
    regra.save(update_fields=['fim', 'atualizado_em'])


@transaction.atomic
def excluir(regra: RegraMensal) -> None:
    """Cadastrada por engano. Com mês já marcado, recusa: histórico financeiro
    não some — encerra-se."""
    if regra.baixas.exists():
        raise ValidationError(
            'Já tem mês marcado, e histórico financeiro não se apaga. Para parar '
            'de aparecer, encerre; para apagar, desfaça antes as marcações.')
    regra.delete()


# ──────────────────────────────────────────────────────────────────────────
# Fluxo de caixa
# ──────────────────────────────────────────────────────────────────────────

@dataclass
class FluxoDoMes:
    """O caixa de um mês: o que andou e o que ainda se espera que ande."""

    mes: date
    de_pacientes: Decimal = ZERO
    de_outros_ganhos: Decimal = ZERO
    saidas: Decimal = ZERO
    # Previsto: contas em aberto e ocorrências sem baixa que vencem no mês.
    a_receber: Decimal = ZERO
    a_pagar: Decimal = ZERO

    @property
    def entradas(self) -> Decimal:
        return self.de_pacientes + self.de_outros_ganhos

    @property
    def saldo(self) -> Decimal:
        return self.entradas - self.saidas

    @property
    def saldo_previsto(self) -> Decimal:
        """Como o mês fecha se tudo o que está em aberto se cumprir."""
        return self.saldo + self.a_receber - self.a_pagar


def _por_mes(consulta, campo: str, ano: int, soma=Sum('valor')) -> dict[int, Decimal]:
    # `order_by()` tira a ordenação padrão do model, que entraria no GROUP BY
    # e devolveria uma linha por registro em vez de uma por mês.
    return dict(consulta.filter(**{f'{campo}__year': ano}).order_by()
                .values_list(f'{campo}__month').annotate(total=soma))


def _em_aberto_por_mes(regras, ano: int) -> dict[int, Decimal]:
    totais = defaultdict(lambda: ZERO)
    for ocorrencia in ocorrencias(regras, date(ano, 1, 1), date(ano, 12, 31)):
        if not ocorrencia.quitada:
            totais[ocorrencia.mes.month] += ocorrencia.valor
    return totais


def fluxo_do_ano(psicologo, ano: int) -> list[FluxoDoMes]:
    """Os doze meses. Sem tabela própria: tudo sai do que já está gravado."""
    pacientes = _por_mes(
        Recebimento.objetos.do(psicologo).filter(estornado_em__isnull=True), 'data', ano)
    outros = _por_mes(RecebimentoExterno.objetos.do(psicologo), 'recebido_em', ano)
    pagas = _por_mes(BaixaDeDespesa.objetos.do(psicologo), 'pago_em', ano)
    contas = _por_mes(ContaAReceber.objetos.do(psicologo).abertas(), 'vencimento', ano,
                      Sum(F('valor') - F('valor_pago')))
    ganhos = _em_aberto_por_mes(ReceitaExterna.objetos.do(psicologo), ano)
    despesas = _em_aberto_por_mes(Despesa.objetos.do(psicologo), ano)

    return [
        FluxoDoMes(
            mes=date(ano, mes, 1),
            de_pacientes=pacientes.get(mes, ZERO),
            de_outros_ganhos=outros.get(mes, ZERO),
            saidas=pagas.get(mes, ZERO),
            a_receber=contas.get(mes, ZERO) + ganhos[mes],
            a_pagar=despesas[mes],
        )
        for mes in range(1, 13)
    ]
