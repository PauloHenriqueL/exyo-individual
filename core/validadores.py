"""Validadores compartilhados. Sem dependência de app."""

import re

from django.core.exceptions import ValidationError


def apenas_digitos(valor: str) -> str:
    return re.sub(r'\D', '', valor or '')


def _digito(numeros: list[int], peso_inicial: int) -> int:
    soma = sum(n * p for n, p in zip(numeros, range(peso_inicial, 1, -1)))
    resto = (soma * 10) % 11
    return 0 if resto == 10 else resto


def validar_cpf(valor: str) -> None:
    """Valida os dígitos verificadores, não só o formato.

    CPF com formato certo e dígito errado é erro de digitação comum, e passa
    despercebido até virar recibo com dado inválido.
    """
    if not valor:
        return

    digitos = apenas_digitos(valor)

    if len(digitos) != 11:
        raise ValidationError('O CPF deve ter 11 dígitos.', code='cpf_tamanho')

    # 111.111.111-11 e afins passam no cálculo, mas não existem.
    if digitos == digitos[0] * 11:
        raise ValidationError('CPF inválido.', code='cpf_repetido')

    numeros = [int(d) for d in digitos]
    if _digito(numeros[:9], 10) != numeros[9] or _digito(numeros[:10], 11) != numeros[10]:
        raise ValidationError('CPF inválido.', code='cpf_digito')


def formatar_cpf(valor: str) -> str:
    d = apenas_digitos(valor)
    if len(d) != 11:
        return valor or ''
    return f'{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}'
