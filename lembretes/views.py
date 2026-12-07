"""As rotas dos lembretes por WhatsApp.

Duas são anônimas — quem chama é um cron ou a Meta, não uma pessoa — e correm
sob o papel da web; o motor faz a ponte para o domínio, psicólogo a psicólogo.
Cada uma prova quem a chama: o cron, com um segredo compartilhado; a Meta, com
a assinatura do corpo. Sem isso configurado, recusam tudo.

As outras duas são as telas de adesão, do psicólogo e de cada paciente.
"""

import hashlib
import hmac
import json
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from auditoria.api import Acao, registrar
from core.escopo import dispensa_escopo
from pacientes.models import Paciente

from . import servicos
from .forms import FormularioDeAdesao, FormularioDeLembretes

registro = logging.getLogger(__name__)


def _iguais(apresentado: str, esperado: str) -> bool:
    """Compara segredos em tempo constante. Segredo vazio nunca confere."""
    return bool(esperado) and hmac.compare_digest(apresentado.encode(), esperado.encode())


@dispensa_escopo
@csrf_exempt
@require_POST
def disparar(request):
    # `strip()` dos dois lados: variável de ambiente colada num painel costuma
    # trazer um espaço ou uma quebra de linha no fim, e o cron levaria 403 com
    # o segredo certo.
    if not _iguais(request.headers.get('X-Cron-Segredo', '').strip(),
                   settings.WHATSAPP_CRON_SEGREDO.strip()):
        return HttpResponseForbidden('segredo inválido')
    # O cron não pode receber um 500 mudo: o erro vai para o log com um
    # marcador fixo e volta no corpo, para diagnosticar sem caçar log.
    try:
        resultado = servicos.disparar()
    except Exception as erro:  # a borda do cron
        registro.exception(servicos.FALHA_DO_CRON)
        return JsonResponse(
            {'ok': False, 'erros': [f'{type(erro).__name__}: {erro}']}, status=500)
    # Falha na conta de um psicólogo volta com 200 de propósito: resposta 500
    # desfaz a transação inteira, e com ela o registro do que já saiu para os
    # outros — que seria enviado de novo no disparo seguinte.
    return JsonResponse({'ok': not resultado['erros'], **resultado})


@dispensa_escopo
@csrf_exempt
def webhook(request):
    """GET confere a inscrição na Meta; POST traz o Sim/Não do paciente.

    Todo POST com assinatura válida recebe 200: a Meta reenvia o que não
    recebe, e o motor trata cada resposta uma vez só.
    """
    if request.method == 'GET':
        if (request.GET.get('hub.mode') == 'subscribe'
                and _iguais(request.GET.get('hub.verify_token', ''),
                            settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN)):
            return HttpResponse(request.GET.get('hub.challenge', ''))
        return HttpResponseForbidden('verificação falhou')

    esperada = 'sha256=' + hmac.new(
        settings.WHATSAPP_APP_SECRET.encode(), request.body, hashlib.sha256).hexdigest()
    if not (settings.WHATSAPP_APP_SECRET
            and _iguais(request.headers.get('X-Hub-Signature-256', ''), esperada)):
        return HttpResponseForbidden('assinatura inválida')
    try:
        carga = json.loads(request.body)
    except ValueError:
        return HttpResponse('ok')  # corpo ilegível não melhora com reenvio
    servicos.processar_webhook(carga)
    return HttpResponse('ok')


@login_required
def configurar(request):
    """O que o psicólogo recebe, e o interruptor-mestre da conta."""
    formulario = FormularioDeLembretes(request.POST or None, instance=request.user)
    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        messages.success(request, 'Lembretes por WhatsApp atualizados.')
        return redirect('configurar_whatsapp')
    return render(request, 'lembretes/configuracoes.html', {
        'menu': 'configuracao',
        'formulario': formulario,
        'simulado': settings.WHATSAPP_SIMULADO,
    })


@login_required
def do_paciente(request, paciente_id):
    """A adesão de um paciente: consentimento, lembrete de sessão e aviso de
    pagamento. De outro psicólogo, 404."""
    paciente = get_object_or_404(Paciente.objetos.do(request.user), pk=paciente_id)
    formulario = FormularioDeAdesao(request.POST or None, instance=paciente)
    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        messages.success(request, 'Lembretes deste paciente atualizados.')
        # O mesmo formulário aparece resumido na ficha do paciente.
        destino = ('ficha_paciente' if request.POST.get('voltar') == 'ficha'
                   else 'whatsapp_do_paciente')
        return redirect(destino, paciente_id=paciente.pk)
    if request.method == 'GET':
        registrar(Acao.VER, paciente)  # a tela mostra o celular do paciente
    return render(request, 'lembretes/paciente.html', {
        'menu': 'pacientes',
        'aba': 'whatsapp',
        'paciente': paciente,
        'formulario': formulario,
        'simulado': settings.WHATSAPP_SIMULADO,
    })
