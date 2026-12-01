"""Sem assinatura que libere o sistema, o psicólogo tem um lugar só para ir: a
tela da assinatura.

Dois casos levam para lá:

- **Conta recém-criada que ainda não escolheu como começar** — sem assinatura
  e com o cadastro por concluir. É a ordem de quem chega: criar a conta,
  escolher entre assinar e testar, e só então completar o cadastro.
- **Teste grátis encerrado.** O dado continua onde está; o que se fecha é a
  porta.

Conta sem assinatura e com o cadastro completo passa: é a criada por código —
teste, `popular_demo`, shell. A tela de criar conta nunca produz uma assim.

Vem depois de `PapelDoBancoMiddleware` e decide em `process_view`, já dentro da
transação dele: a assinatura é lida sob o papel da aplicação, com o dono
declarado ao banco.
"""

from django.conf import settings
from django.shortcuts import redirect

from .models import Assinatura

TELAS_DA_ASSINATURA = {'assinatura', 'pagar_assinatura'}


class AssinaturaMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.assinatura, request.acesso_trancado = None, False
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        # A view que dispensa o escopo (entrar, sair, senha) corre sob o papel
        # da web, que não alcança a tabela de assinaturas — e é justamente a
        # que não pode trancar, senão ninguém entra nem sai.
        if not request.user.is_authenticated or getattr(view, 'dispensa_escopo', False):
            return None

        assinatura = request.assinatura = Assinatura.objetos.do(request.user).first()
        # Rodada aberta de testes: sem plano nem prazo, nada aqui redireciona.
        if settings.ACESSO_LIBERADO:
            return None
        if assinatura is None:
            # Vira `request.user.cadastro_completo` depois do merge da etapa 4a.
            request.acesso_trancado = not getattr(request.user, 'cadastro_completo', True)
        else:
            request.acesso_trancado = not assinatura.libera_o_sistema()
        if request.acesso_trancado and request.resolver_match.url_name not in TELAS_DA_ASSINATURA:
            return redirect('assinatura')
        return None
