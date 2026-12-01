"""As duas telas da assinatura: como começar (ou em que pé está) e o pagamento.

Leem `request.assinatura`, que o `AssinaturaMiddleware` já deixou pronta: uma
consulta por requisição.
"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render

from . import servicos
from .forms import FormularioDePagamento
from .models import DIAS_DE_TESTE, Assinatura


def _contexto(request, **extra) -> dict:
    return {'menu': 'configuracao', 'assinatura': request.assinatura,
            'dias_de_teste': DIAS_DE_TESTE,
            'valor_mensal': settings.ASSINATURA_VALOR_MENSAL, **extra}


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
    """A escolha do meio de pagamento — e, hoje, a confirmação **simulada**.

    Com um gateway, o POST deixa de ativar: cria a cobrança hospedada e
    redireciona para a página dele, onde o cartão é digitado. Quem ativa passa
    a ser o aviso de pagamento confirmado.
    """
    if request.assinatura and request.assinatura.estado == Assinatura.Estado.ATIVA:
        return redirect('assinatura')

    formulario = FormularioDePagamento(request.POST or None)
    if request.method == 'POST' and formulario.is_valid():
        try:
            servicos.simular_pagamento(request.user, formulario.cleaned_data['meio'])
        except servicos.CobrancaIndisponivel as erro:
            raise Http404(erro)
        messages.success(request, 'Pagamento confirmado (simulação). Sua assinatura está ativa.')
        return redirect('painel')

    return render(request, 'assinaturas/pagamento.html', _contexto(
        request, formulario=formulario, simulado=settings.ASSINATURA_SIMULADA))
