"""O que acontece com uma assinatura hoje: começar o teste, ativar e — só fora
de produção — o pagamento simulado."""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import DIAS_DE_TESTE, Assinatura


class TesteJaUsado(Exception):
    """O teste grátis é um por conta."""


class CobrancaIndisponivel(Exception):
    """Não há gateway ligado, e fora de `DEBUG` também não há simulação."""


def comecar_teste(psicologo, agora=None) -> Assinatura:
    if Assinatura.objetos.do(psicologo).exists():
        raise TesteJaUsado('Esta conta já escolheu como começar.')
    return Assinatura.todos.create(
        psicologo=psicologo, estado=Assinatura.Estado.TESTE,
        teste_termina_em=(agora or timezone.now()) + timedelta(days=DIAS_DE_TESTE))


def ativar(psicologo, meio, *, id_no_gateway='', agora=None) -> Assinatura:
    """O pagamento foi confirmado. Vale para quem assina de cara, no meio do
    teste ou depois de ele acabar."""
    assinatura, _ = Assinatura.todos.update_or_create(psicologo=psicologo, defaults={
        'estado': Assinatura.Estado.ATIVA, 'ativa_desde': agora or timezone.now(),
        'meio': meio, 'id_no_gateway': id_no_gateway})
    return assinatura


def simular_pagamento(psicologo, meio) -> Assinatura:
    """Faz o papel do aviso de "pagamento confirmado" enquanto não há gateway.

    `ASSINATURA_SIMULADA` nasce de `DEBUG` em `config/settings.py`, então não
    há `.env` que a ligue no ar: ativar a assinatura sem cobrar não pode
    existir em produção.
    """
    if not settings.ASSINATURA_SIMULADA:
        raise CobrancaIndisponivel('A cobrança da assinatura ainda não está ligada.')
    return ativar(psicologo, meio, id_no_gateway='simulado')
