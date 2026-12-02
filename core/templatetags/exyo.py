"""Filtros de template do projeto."""

from django import template

register = template.Library()


@register.filter
def moeda(valor) -> str:
    """1234 -> "1.234,00" — formato brasileiro, sem depender de locale do SO."""
    try:
        n = float(valor)
    except (TypeError, ValueError):
        return '0,00'
    inteiro, centavos = f'{n:.2f}'.split('.')
    negativo = inteiro.startswith('-')
    inteiro = inteiro.lstrip('-')
    partes = []
    while len(inteiro) > 3:
        partes.insert(0, inteiro[-3:])
        inteiro = inteiro[:-3]
    partes.insert(0, inteiro)
    return ('-' if negativo else '') + '.'.join(partes) + ',' + centavos


@register.filter
def dois_digitos(valor) -> str:
    """5 -> "05" — usado nos contadores dos indicadores."""
    try:
        return f'{int(valor):02d}'
    except (TypeError, ValueError):
        return '00'


@register.filter
def idade(nascimento) -> str:
    """date(1996, 3, 26) -> "30 anos e 5 meses" """
    from ..datas import idade as calcular
    if not nascimento:
        return ''
    return calcular(nascimento)


@register.filter
def split(valor: str, separador: str = ',') -> list[str]:
    """Permite iterar sobre uma lista curta escrita no próprio template."""
    return valor.split(separador)


@register.filter
def soma(itens, atributo):
    """sessoes|soma:'valor' — total de um atributo numa lista."""
    return sum(getattr(i, atributo) for i in itens)
