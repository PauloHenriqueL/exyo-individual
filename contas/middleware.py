"""Enquanto o quiz não termina, o sistema leva o psicólogo de volta a ele (ADR-071).

Sem regime, abordagem e formas de atendimento, metade do que o sistema propõe
sai errado — do padrão de sessão ao documento fiscal. Em vez de deixar telas
meio funcionando, o cadastro incompleto tem um lugar só.
"""

from django.conf import settings
from django.shortcuts import redirect
from django.urls import Resolver404, resolve

# Sem a saída e a entrada liberadas, a conta recém-criada ficaria presa sem
# conseguir nem sair.
# A assinatura vem antes do quiz: quem ainda não escolheu o plano vai para lá.
LIBERADAS = {'login', 'logout', 'quiz', 'assinatura', 'pagar_assinatura'}


class CadastroCompletoMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    # Em `process_view`, e não no `__call__`: assim o `AssinaturaMiddleware`,
    # que vem antes na lista, decide primeiro — escolher o plano vem antes do quiz.
    def process_view(self, request, view, args, kwargs):
        usuario = request.user
        if (usuario.is_authenticated and not usuario.cadastro_completo
                and not self._liberada(request)):
            return redirect('quiz', passo=1)
        return None

    @staticmethod
    def _liberada(request) -> bool:
        if request.path.startswith(settings.STATIC_URL):
            return True
        try:
            return resolve(request.path_info).url_name in LIBERADAS
        except Resolver404:
            # Endereço que não existe segue adiante e responde 404.
            return True
