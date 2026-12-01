"""O que acontece com uma assinatura: começar o teste, assinar pelo Asaas,
receber o aviso dele, cancelar — e, só fora de produção e sem chave do Asaas,
o pagamento simulado."""

import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from core import db

from . import asaas
from .models import DIAS_DE_TESTE, Assinatura, CobrancaDaAssinatura, PrecoDaAssinatura

registro = logging.getLogger(__name__)

# No cartão, o Asaas só manda `PAYMENT_RECEIVED` ~30 dias depois do
# `PAYMENT_CONFIRMED`: esperar o "recebido" trancaria o assinante por um mês
# depois de pagar. No PIX vem direto o `RECEIVED`.
EVENTOS_DE_PAGAMENTO = {'PAYMENT_CONFIRMED', 'PAYMENT_RECEIVED'}
EVENTOS_DE_CANCELAMENTO = {'SUBSCRIPTION_DELETED', 'SUBSCRIPTION_INACTIVATED'}


class TesteJaUsado(Exception):
    """O teste grátis é um por conta."""


class CobrancaIndisponivel(Exception):
    """Não há como cobrar: sem chave do Asaas (e sem simulação) ou sem preço."""


class CadastroSemCpf(Exception):
    """O Asaas só cria cliente com CPF."""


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
        'meio': meio, 'id_no_gateway': id_no_gateway, 'cancelada_em': None})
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


def assinar_pelo_asaas(psicologo, meio, agora=None) -> str:
    """Cria (ou reaproveita) a assinatura no Asaas e devolve o link da fatura.

    Não ativa nada: quem ativa é o aviso de pagamento confirmado. Voltar à tela
    e clicar de novo reaproveita a cobrança em aberto do mesmo meio e preço, em
    vez de abrir outra assinatura no Asaas.
    """
    valor = PrecoDaAssinatura.atual()
    if not valor:
        raise CobrancaIndisponivel('O preço da assinatura ainda não foi definido.')
    if not psicologo.cpf:
        raise CadastroSemCpf('Para assinar, preencha o seu CPF nas Configurações: o Asaas exige.')

    pendentes = list(CobrancaDaAssinatura.objetos.do(psicologo))
    for pendente in pendentes:
        if pendente.meio == meio and pendente.valor == valor:
            return pendente.link
    id_do_cliente = pendentes[0].id_do_cliente if pendentes else asaas.criar_cliente(
        nome=psicologo.nome_completo or psicologo.email, cpf=psicologo.cpf,
        email=psicologo.email, referencia=str(psicologo.pk))
    for pendente in pendentes:
        _cancelar_no_asaas(pendente.id_da_assinatura)
        pendente.delete()

    remota = asaas.criar_assinatura(
        cliente=id_do_cliente, meio=meio, valor=valor,
        vencimento=timezone.localdate(agora or timezone.now()),
        referencia=str(psicologo.pk), descricao='Assinatura mensal do Exyo individual')
    link = asaas.primeira_cobranca(remota['id'])['invoiceUrl']
    CobrancaDaAssinatura.todos.create(
        psicologo=psicologo, meio=meio, id_do_cliente=id_do_cliente,
        id_da_assinatura=remota['id'], link=link, valor=valor)
    return link


def _cancelar_no_asaas(id_da_assinatura: str) -> None:
    try:
        asaas.cancelar_assinatura(id_da_assinatura)
    except asaas.ErroDoAsaas:
        # A cobrança abandonada vence sozinha; não é motivo para travar a nova.
        registro.warning('Não deu para cancelar no Asaas a assinatura %s', id_da_assinatura)


def receber_aviso(evento: dict, agora=None) -> str:
    """Trata um aviso (webhook) do Asaas e diz o que foi feito.

    O corpo do aviso não é levado ao pé da letra: a assinatura é relida na API,
    com a nossa chave, e é a `externalReference` que nós mesmos gravamos lá que
    diz de quem ela é. Só então a requisição, que chega anônima, assume o
    escopo daquele psicólogo (`core.db.no_escopo_de`), como o cron dos
    lembretes.
    """
    tipo = evento.get('event', '')
    if tipo in EVENTOS_DE_PAGAMENTO:
        id_da_assinatura = (evento.get('payment') or {}).get('subscription')
    elif tipo in EVENTOS_DE_CANCELAMENTO:
        id_da_assinatura = (evento.get('subscription') or {}).get('id')
    else:
        return 'ignorado'
    if not id_da_assinatura:
        return 'ignorado'

    remota = asaas.buscar_assinatura(id_da_assinatura)
    referencia = str(remota.get('externalReference') or '')
    if not referencia.isdigit():
        return 'desconhecida'

    with db.no_escopo_de(int(referencia)):
        psicologo = get_user_model().objects.filter(pk=int(referencia)).first()
        if psicologo is None:
            return 'desconhecida'
        assinatura = Assinatura.objetos.do(psicologo).first()
        if tipo in EVENTOS_DE_CANCELAMENTO:
            if assinatura is None or assinatura.id_no_gateway != id_da_assinatura:
                return 'ignorado'
            assinatura.estado = Assinatura.Estado.CANCELADA
            assinatura.cancelada_em = agora or timezone.now()
            assinatura.save(update_fields=['estado', 'cancelada_em'])
            return 'cancelada'

        if (assinatura and assinatura.estado == Assinatura.Estado.ATIVA
                and assinatura.id_no_gateway == id_da_assinatura):
            return 'ja_ativa'  # a mensalidade de todo mês também avisa
        cobranca = CobrancaDaAssinatura.objetos.do(psicologo).filter(
            id_da_assinatura=id_da_assinatura).first()
        if cobranca is None:
            return 'desconhecida'
        ativar(psicologo, cobranca.meio, id_no_gateway=id_da_assinatura, agora=agora)
        CobrancaDaAssinatura.objetos.do(psicologo).delete()
        return 'ativada'


def cancelar(psicologo, agora=None) -> Assinatura:
    """O psicólogo cancela. O dado fica; a porta fecha na hora."""
    assinatura = Assinatura.objetos.do(psicologo).get(estado=Assinatura.Estado.ATIVA)
    if assinatura.id_no_gateway and assinatura.id_no_gateway != 'simulado':
        asaas.cancelar_assinatura(assinatura.id_no_gateway)  # erro sobe: a tela avisa
    assinatura.estado = Assinatura.Estado.CANCELADA
    assinatura.cancelada_em = agora or timezone.now()
    assinatura.save(update_fields=['estado', 'cancelada_em'])
    return assinatura
