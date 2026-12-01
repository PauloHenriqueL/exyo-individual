"""Livro caixa e previsão do carnê-leão — regime PF.

**O que este módulo é e o que não é.** Ele *estima* o que o psicólogo vai
recolher, para ele reservar o dinheiro e não esquecer o prazo. Ele **não** é
consultoria tributária, não emite nada e não substitui o contador — e a tela
diz isso, porque categorizar como dedutível o que não é transfere para nós a
culpa por um prejuízo que é dele (`complicacoes.md` C7).

Três regras oficiais que moldam o desenho:

1. **Regime de caixa.** O que importa é o rendimento *recebido* no mês, não o
   faturado. Por isso a receita vem de `Recebimento`, nunca de
   `ContaAReceber` — usar a segunda cobraria imposto sobre dinheiro que não
   entrou. Vale igual para a despesa: deduz a que foi **paga**, no mês do
   pagamento (`BaixaDeDespesa`), e não a que vence.

2. **O livro caixa é limitado ao rendimento do mês, e o excedente é
   transportado para os meses seguintes até dezembro** — sem passar para o ano
   seguinte. É a regra menos conhecida daqui, e a razão pela qual a apuração de
   um mês **não pode** ser calculada isolada: ela depende de todos os meses
   anteriores do mesmo ano.

3. **O INSS próprio não entra no livro caixa.** Ele deduz da base por conta
   própria; somar nos dois lugares é dedução em dobro.

Fonte: Receita Federal, "Carnê-leão — Deduções".
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Sum

from .models import (
    BaixaDeDespesa, FaixaIRPF, Recebimento, RecebimentoExterno, TabelaIRPF,
)

ZERO = Decimal('0.00')
CENTAVO = Decimal('0.01')

# Vencimento do carnê-leão: último dia útil do mês seguinte, código 0190.
CODIGO_DARF = '0190'

# Feriados nacionais de data fixa. Os móveis (Carnaval, Sexta-feira Santa,
# Corpus Christi) ficam de fora porque não caem em fim de mês — mas a tela
# avisa para não deixar para o último dia, que é a defesa que não depende
# de manter calendário de feriado atualizado para sempre.
FERIADOS_FIXOS = {(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15),
                  (11, 20), (12, 25)}


def _centavos(valor: Decimal) -> Decimal:
    return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)


@dataclass
class Apuracao:
    """O mês fechado. Tudo em reais, já arredondado."""

    ano: int
    mes: int
    receita: Decimal = ZERO
    despesas_dedutiveis: Decimal = ZERO
    # Quanto do livro caixa a lei deixou usar neste mês.
    livro_caixa_usado: Decimal = ZERO
    # O que passou do rendimento do mês e foi empurrado para o mês seguinte.
    livro_caixa_transportado: Decimal = ZERO
    saldo_anterior: Decimal = ZERO
    deducao_dependentes: Decimal = ZERO
    inss: Decimal = ZERO
    pensao: Decimal = ZERO
    base: Decimal = ZERO
    aliquota: Decimal = ZERO
    imposto: Decimal = ZERO
    redutor: Decimal = ZERO
    imposto_final: Decimal = ZERO
    vencimento: date | None = None
    avisos: list[str] = field(default_factory=list)

    @property
    def isento(self) -> bool:
        return self.imposto_final <= ZERO

    @property
    def aliquota_efetiva(self) -> Decimal:
        if not self.receita:
            return ZERO
        return _centavos(self.imposto_final / self.receita * Decimal('100'))


def ultimo_dia_util(ano: int, mes: int) -> date:
    """Último dia útil do mês — o vencimento do DARF é o do mês seguinte.

    Feriado que cai no último dia útil antecipa o prazo, então errar para
    frente aqui faria o cliente pagar em atraso. Por isso descontamos fim de
    semana e feriado fixo, e a tela ainda pede para não deixar para o último
    dia (`complicacoes.md` C6).
    """
    dia = date(ano, mes, monthrange(ano, mes)[1])
    while dia.weekday() >= 5 or (dia.month, dia.day) in FERIADOS_FIXOS:
        dia -= timedelta(days=1)
    return dia


def vencimento_do_darf(ano: int, mes: int) -> date:
    """Último dia útil do **mês seguinte** ao do recebimento."""
    seguinte_ano = ano + (1 if mes == 12 else 0)
    seguinte_mes = 1 if mes == 12 else mes + 1
    return ultimo_dia_util(seguinte_ano, seguinte_mes)


def tabela_do_ano(ano: int) -> TabelaIRPF | None:
    """A tabela vigente, ou a mais recente anterior.

    Cair na do ano passado é melhor que não calcular nada — mas o chamador
    recebe um aviso, porque tabela velha dá número errado e o silêncio aqui
    seria pior que a imprecisão.
    """
    exata = TabelaIRPF.objects.filter(ano=ano).first()
    if exata:
        return exata
    return TabelaIRPF.objects.filter(ano__lt=ano).order_by('-ano').first()


def _imposto_pela_tabela(base: Decimal, tabela: TabelaIRPF) -> tuple[Decimal, Decimal]:
    """Devolve (imposto, alíquota da faixa). Base negativa é isenta."""
    if base <= ZERO:
        return ZERO, ZERO

    for faixa in tabela.faixas.all():
        if faixa.limite is None or base <= faixa.limite:
            imposto = base * faixa.aliquota / Decimal('100') - faixa.parcela_deduzir
            return max(ZERO, _centavos(imposto)), faixa.aliquota
    return ZERO, ZERO


def _redutor(receita: Decimal, imposto: Decimal, tabela: TabelaIRPF) -> Decimal:
    """Redutor da Lei 15.270/2025, se a tabela do ano disser que se aplica.

    **Por que nasce desligado.** As fontes divergem sobre o redutor valer para
    o carnê-leão: umas dizem que zera o imposto de quem recebe até R$ 5.000
    mensais, outras que ele é exclusivo do IRRF de quem tem vínculo
    empregatício, e que o autônomo usa só a tabela progressiva.

    Enquanto isso não estiver confirmado com contador, o padrão é o lado
    seguro: **não** aplicar. Supor que vale e estar errado faz o cliente
    recolher a menos e pagar multa; supor que não vale e estar errado faz ele
    reservar dinheiro a mais, que é aborrecido e não custa nada. Ligar é mudar
    um campo da tabela do ano, sem tocar em código.

    Detalhe que gera erro em ferramenta genérica: o redutor incide sobre o
    **rendimento bruto**, não sobre a base já deduzida.
    """
    if not tabela.redutor_ativo or imposto <= ZERO:
        return ZERO

    if tabela.redutor_isencao_ate and receita <= tabela.redutor_isencao_ate:
        return imposto  # zera

    if tabela.redutor_teto and receita > tabela.redutor_teto:
        return ZERO

    if tabela.redutor_constante is None or tabela.redutor_coeficiente is None:
        return ZERO

    bruto = tabela.redutor_constante - (tabela.redutor_coeficiente * receita)
    # Nunca deixa o imposto negativo: no máximo zera.
    return min(imposto, max(ZERO, _centavos(bruto)))


def _receita_do_mes(psicologo, ano: int, mes: int) -> Decimal:
    """Regime de caixa: o que entrou, sem os estornos.

    Soma os pacientes e os ganhos de fora que o psicólogo marcou como renda de
    autônomo. O que já vem tributado na fonte (CLT) fica de fora: entrar aqui
    seria pagar imposto duas vezes sobre o mesmo salário.
    """
    pacientes = (
        Recebimento.objetos.do(psicologo)
        .filter(data__year=ano, data__month=mes, estornado_em__isnull=True)
        .aggregate(t=Sum('valor'))['t'] or ZERO
    )
    de_fora = (
        RecebimentoExterno.objetos.do(psicologo)
        .filter(recebido_em__year=ano, recebido_em__month=mes,
                receita__entra_no_carne_leao=True)
        .aggregate(t=Sum('valor'))['t'] or ZERO
    )
    return pacientes + de_fora


def _despesas_dedutiveis_do_mes(psicologo, ano: int, mes: int) -> Decimal:
    """O que foi pago no mês, só das categorias marcadas como dedutíveis.

    Quem marca é o usuário: o sistema **sugere**, ele confirma (C7). Deduzir
    errado é risco fiscal dele, e o produto não pode dar a impressão de estar
    decidindo isso.
    """
    return (
        BaixaDeDespesa.objetos.do(psicologo)
        .filter(pago_em__year=ano, pago_em__month=mes,
                despesa__categoria__dedutivel=True)
        .aggregate(t=Sum('valor'))['t'] or ZERO
    )


def apurar_ano(psicologo, ano: int) -> list[Apuracao]:
    """Os doze meses, em ordem.

    O ano inteiro é a unidade de cálculo porque o excedente do livro caixa
    **transporta** de um mês para o seguinte até dezembro. Apurar março sozinho
    ignoraria a sobra de janeiro e fevereiro e cobraria imposto a mais.
    """
    tabela = tabela_do_ano(ano)
    aviso_tabela = []
    if tabela is None:
        aviso_tabela.append(
            f'Não há tabela do IRPF cadastrada para {ano}: sem ela não dá para '
            f'estimar o imposto.')
    elif tabela.ano != ano:
        aviso_tabela.append(
            f'Usando a tabela de {tabela.ano}, porque a de {ano} ainda não foi '
            f'cadastrada. As faixas mudam por ano — confirme antes de recolher.')

    apuracoes: list[Apuracao] = []
    saldo = ZERO  # excedente de livro caixa vindo dos meses anteriores

    for mes in range(1, 13):
        apuracao = Apuracao(ano=ano, mes=mes, avisos=list(aviso_tabela))
        apuracao.receita = _centavos(_receita_do_mes(psicologo, ano, mes))
        apuracao.despesas_dedutiveis = _centavos(
            _despesas_dedutiveis_do_mes(psicologo, ano, mes))
        apuracao.saldo_anterior = saldo
        apuracao.vencimento = vencimento_do_darf(ano, mes)

        perfil = psicologo.perfil_fiscal_em(date(ano, mes, 1))
        if perfil is None:
            apuracao.avisos.append(
                'Sem perfil fiscal nesta competência: as deduções pessoais não '
                'foram consideradas.')
        elif perfil.regime != 'PF':
            apuracao.avisos.append(
                'Nesta competência a conta era PJ. O carnê-leão é do regime '
                'pessoa física.')

        disponivel = apuracao.despesas_dedutiveis + saldo

        # A regra que quase ninguém implementa: o livro caixa não pode passar
        # do rendimento do mês, e o que sobra vai para o mês seguinte.
        apuracao.livro_caixa_usado = min(disponivel, apuracao.receita)
        apuracao.livro_caixa_transportado = disponivel - apuracao.livro_caixa_usado
        saldo = apuracao.livro_caixa_transportado

        if apuracao.livro_caixa_transportado > ZERO:
            apuracao.avisos.append(
                f'R$ {apuracao.livro_caixa_transportado} de despesa passou do '
                f'rendimento do mês e foi transportado para o mês seguinte.')

        if perfil is not None and tabela is not None:
            apuracao.deducao_dependentes = _centavos(
                Decimal(perfil.dependentes) * tabela.deducao_por_dependente)
            apuracao.inss = perfil.inss_mensal
            apuracao.pensao = perfil.pensao_mensal

        apuracao.base = max(ZERO, _centavos(
            apuracao.receita
            - apuracao.livro_caixa_usado
            - apuracao.deducao_dependentes
            - apuracao.inss
            - apuracao.pensao
        ))

        if tabela is not None:
            apuracao.imposto, apuracao.aliquota = _imposto_pela_tabela(
                apuracao.base, tabela)
            apuracao.redutor = _redutor(apuracao.receita, apuracao.imposto, tabela)
            apuracao.imposto_final = max(ZERO, apuracao.imposto - apuracao.redutor)

        apuracoes.append(apuracao)

    # Dezembro encerra o ano: o que sobrou de livro caixa não passa para o ano
    # seguinte, e é melhor dizer isso do que deixar o número desaparecer.
    if saldo > ZERO:
        apuracoes[-1].avisos.append(
            f'R$ {saldo} de despesa dedutível não caberá em {ano} e **não** '
            f'passa para o ano seguinte.')

    return apuracoes


def apurar_mes(psicologo, ano: int, mes: int) -> Apuracao:
    """Um mês, com o transporte do livro caixa já considerado."""
    return apurar_ano(psicologo, ano)[mes - 1]


def resumo_do_ano(psicologo, ano: int) -> dict:
    """Os totais que a tela mostra no topo."""
    meses = apurar_ano(psicologo, ano)
    return {
        'ano': ano,
        'meses': meses,
        'receita': sum((m.receita for m in meses), ZERO),
        'dedutiveis': sum((m.livro_caixa_usado for m in meses), ZERO),
        'imposto': sum((m.imposto_final for m in meses), ZERO),
        'meses_com_imposto': [m for m in meses if not m.isento],
    }
