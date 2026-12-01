"""Endereço: o que depende do país mora aqui.

O formato de telefone e de CEP é o do **país**. No Brasil valem DDD mais
número e CEP de oito números; fora dele nada disso existe, e exigir seria
impedir o cadastro de quem mora fora — justamente quem o atendimento online
alcança. Lá fora só se recusa o absurdo.
"""

import re

from django.core.exceptions import ValidationError

from .validadores import apenas_digitos

UFS = [
    ('AC', 'Acre'), ('AL', 'Alagoas'), ('AP', 'Amapá'), ('AM', 'Amazonas'),
    ('BA', 'Bahia'), ('CE', 'Ceará'), ('DF', 'Distrito Federal'),
    ('ES', 'Espírito Santo'), ('GO', 'Goiás'), ('MA', 'Maranhão'),
    ('MT', 'Mato Grosso'), ('MS', 'Mato Grosso do Sul'), ('MG', 'Minas Gerais'),
    ('PA', 'Pará'), ('PB', 'Paraíba'), ('PR', 'Paraná'), ('PE', 'Pernambuco'),
    ('PI', 'Piauí'), ('RJ', 'Rio de Janeiro'), ('RN', 'Rio Grande do Norte'),
    ('RS', 'Rio Grande do Sul'), ('RO', 'Rondônia'), ('RR', 'Roraima'),
    ('SC', 'Santa Catarina'), ('SP', 'São Paulo'), ('SE', 'Sergipe'),
    ('TO', 'Tocantins'),
]


def no_brasil(pais: str) -> bool:
    """País em branco conta como Brasil: é o padrão do cadastro."""
    return (pais or '').strip().lower() in ('', 'brasil', 'brazil', 'br')


def validar_telefone(valor: str, pais: str) -> None:
    """Confere quantos números há; a máscara fica como foi digitada."""
    if not valor:
        return
    numeros = len(apenas_digitos(valor))
    if no_brasil(pais):
        if numeros not in (10, 11):
            raise ValidationError(
                'Telefone com DDD: 10 ou 11 números.', code='telefone_brasil')
    # 15 é o teto do padrão internacional (E.164).
    elif not 6 <= numeros <= 15:
        raise ValidationError(
            'Telefone: de 6 a 15 números, com o código do país.', code='telefone_exterior')


def validar_cep(valor: str, pais: str) -> None:
    if not valor:
        return
    if no_brasil(pais):
        if not re.fullmatch(r'\d{5}-?\d{3}', valor):
            raise ValidationError('O CEP tem 8 números.', code='cep_brasil')
    # O código postal de fora pode ter letra e espaço.
    elif not re.fullmatch(r'[A-Za-z0-9 \-]{1,12}', valor):
        raise ValidationError(
            'Código postal: até 12 letras e números.', code='cep_exterior')


def formatar_cep(valor: str) -> str:
    return f'{valor[:5]}-{valor[5:]}' if re.fullmatch(r'\d{8}', valor or '') else valor or ''
