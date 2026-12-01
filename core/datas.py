"""Auxiliares de data com formatação em português.

Diferente do protótipo em Next, aqui usamos `datetime.date` de verdade: o
problema de fuso entre servidor e navegador que obrigava strings civis lá não
existe numa renderização feita inteiramente no servidor.
"""

from datetime import date, timedelta

DIAS = [
    'Segunda-feira', 'Terça-feira', 'Quarta-feira', 'Quinta-feira',
    'Sexta-feira', 'Sábado', 'Domingo',
]
DIAS_CURTOS = ['seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom']
MESES = [
    'janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho',
    'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro',
]


def hoje() -> date:
    return date.today()


def inicio_da_semana(d: date) -> date:
    """Segunda-feira da semana que contém `d`."""
    return d - timedelta(days=d.weekday())


def nome_do_dia(d: date) -> str:
    return DIAS[d.weekday()]


def dia_curto(d: date) -> str:
    return DIAS_CURTOS[d.weekday()]


def por_extenso(d: date) -> str:
    """03/09/2026 (Quinta-feira)"""
    return f'{d.strftime("%d/%m/%Y")} ({nome_do_dia(d)})'


def data_longa(d: date) -> str:
    """3 de setembro de 2026"""
    return f'{d.day} de {MESES[d.month - 1]} de {d.year}'


def cabecalho_dia(d: date) -> str:
    """qui 03/09"""
    return f'{dia_curto(d)} {d.strftime("%d/%m")}'


def idade(nascimento: date, referencia: date | None = None) -> str:
    """"30 anos e 5 meses" """
    ref = referencia or hoje()
    anos = ref.year - nascimento.year
    meses = ref.month - nascimento.month
    if ref.day < nascimento.day:
        meses -= 1
    if meses < 0:
        anos -= 1
        meses += 12
    parte_anos = f'{anos} {"ano" if anos == 1 else "anos"}'
    if meses == 0:
        return parte_anos
    return f'{parte_anos} e {meses} {"mês" if meses == 1 else "meses"}'


def minutos_do_dia(hora: str) -> int:
    """"09:30" -> 570. Usado para posicionar eventos na grade da agenda."""
    h, m = (int(p) for p in hora.split(':'))
    return h * 60 + m


def somar_minutos(hora: str, minutos: int) -> str:
    total = minutos_do_dia(hora) + minutos
    return f'{total // 60:02d}:{total % 60:02d}'


def idade_em_anos(nascimento: date, referencia: date | None = None) -> int:
    ref = referencia or hoje()
    anos = ref.year - nascimento.year
    if (ref.month, ref.day) < (nascimento.month, nascimento.day):
        anos -= 1
    return anos
