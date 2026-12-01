"""As telas da assinatura (como começar ou em que pé está, o pagamento, o
cancelamento) e o aviso de pagamento do Asaas.

As telas leem `request.assinatura`, que o `AssinaturaMiddleware` já deixou
pronta: uma consulta por requisição.
"""

import hmac
import json
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import asaas, servicos
from .forms import FormularioDePagamento
from .models import DIAS_DE_TESTE, Assinatura, CobrancaDaAssinatura, PrecoDaAssinatura

registro = logging.getLogger(__name__)


def _contexto(request, **extra) -> dict:
    return {'menu': 'configuracao', 'assinatura': request.assinatura,
            'dias_de_teste': DIAS_DE_TESTE, 'valor_mensal': PrecoDaAssinatura.atual(),
            'cobranca_pendente': CobrancaDaAssinatura.objetos.do(request.user).first(),
            **extra}


@login_required
def assinatura(request):
    """Quem ainda não escolheu decide aqui como começar; quem já escolheu vê em
    que pé está. O POST começa o teste grátis."""
    if request.method == 'POST':
        try:
            servicos.comecar_teste(request.user)
        except servicos.TesteJaUsado:
            messages.error(request, 'O teste grátis desta conta já foi usado.')
            return redirect('assinatura')
        messages.success(request, f'Seu teste grátis de {DIAS_DE_TESTE} dias começou.')
        return redirect('painel')
    return render(request, 'assinaturas/assinatura.html', _contexto(request))


@login_required
def pagar(request):
    """A escolha do meio de pagamento.

    Com o Asaas ligado, o POST cria a assinatura lá e leva à fatura dele, onde
    o cartão ou o PIX é pago; quem ativa é o aviso de pagamento confirmado.
    Sem o Asaas, só com DEBUG, o POST simula esse aviso.
    """
    if request.assinatura and request.assinatura.estado == Assinatura.Estado.ATIVA:
        return redirect('assinatura')

    formulario = FormularioDePagamento(request.POST or None)
    if request.method == 'POST' and formulario.is_valid():
        meio = formulario.cleaned_data['meio']
        if asaas.ligado():
            try:
                return redirect(servicos.assinar_pelo_asaas(request.user, meio))
            except (servicos.CobrancaIndisponivel, servicos.CadastroSemCpf, asaas.ErroDoAsaas) as erro:
                messages.error(request, str(erro))
        else:
            try:
                servicos.simular_pagamento(request.user, meio)
            except servicos.CobrancaIndisponivel as erro:
                raise Http404(erro)
            messages.success(request, 'Pagamento confirmado (simulação). Sua assinatura está ativa.')
            return redirect('painel')

    return render(request, 'assinaturas/pagamento.html', _contexto(
        request, formulario=formulario, asaas_ligado=asaas.ligado(),
        simulado=settings.ASSINATURA_SIMULADA))


@login_required
@require_POST
def cancelar(request):
    if not (request.assinatura and request.assinatura.estado == Assinatura.Estado.ATIVA):
        return redirect('assinatura')
    try:
        servicos.cancelar(request.user)
    except asaas.ErroDoAsaas as erro:
        messages.error(request, str(erro))
        return redirect('assinatura')
    messages.success(request, 'Sua assinatura foi cancelada. Seus registros continuam guardados.')
    return redirect('assinatura')


@csrf_exempt
@require_POST
def aviso_do_asaas(request):
    """O webhook. Chega anônimo, sob o papel da web; o token configurado no
    Asaas é a única credencial, e sem token no ambiente nada passa.

    Erro ao falar com o Asaas responde 503, para ele reenviar depois.
    """
    token = settings.ASAAS_WEBHOOK_TOKEN
    recebido = request.headers.get('asaas-access-token', '')
    if not token or not hmac.compare_digest(recebido.encode(), token.encode()):
        return HttpResponseForbidden()
    try:
        evento = json.loads(request.body)
    except ValueError:
        return HttpResponse(status=400)
    try:
        resultado = servicos.receber_aviso(evento)
    except asaas.ErroDoAsaas:
        registro.exception('Aviso do Asaas não processado')
        return HttpResponse(status=503)
    registro.info('Aviso do Asaas %s: %s', evento.get('event'), resultado)
    return HttpResponse(resultado)
