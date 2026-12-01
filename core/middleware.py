"""Amarra cada requisição a um papel do banco, do começo ao fim."""

from django.db import transaction
from django.urls import Resolver404, resolve

from . import db


class PapelDoBancoMiddleware:
    """Abre uma transação e desce de papel — sempre, inclusive no anônimo.

    Anônimo corre sob o papel da web, que não alcança tabela de domínio;
    autenticado, sob o papel da aplicação, com o dono declarado ao banco. O
    `ATOMIC_REQUESTS` do Django não serve: ele envolve só a view, e a
    transação precisa começar antes de o papel ser definido.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Antes da transação: `request.user` é preguiçoso, e carregá-lo lê a
        # sessão e o login, que são do papel da conexão.
        psicologo_id = self._psicologo_de(request)

        with transaction.atomic():
            if psicologo_id is None:
                db.assumir_papel_da_web()
            else:
                db.assumir_papel_da_aplicacao(psicologo_id)
            try:
                resposta = self.get_response(request)
                if resposta.status_code >= 500:
                    # Requisição que quebrou não deixa nada escrito pela metade.
                    transaction.set_rollback(True)
                return resposta
            finally:
                db.devolver_papel()

    @staticmethod
    def _psicologo_de(request) -> int | None:
        if not request.user.is_authenticated:
            return None
        try:
            dispensa = getattr(resolve(request.path_info).func, 'dispensa_escopo', False)
        except Resolver404:
            dispensa = True
        return None if dispensa else request.user.pk
