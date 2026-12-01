"""Mixins de view. Resolvem o psicólogo a partir do request, uma vez só."""

from django.contrib.auth.mixins import LoginRequiredMixin


class DoPsicologoMixin(LoginRequiredMixin):
    """Views de dado do tenant herdam daqui.

    Dá `self.psicologo` e um atalho `self.escopo(Model)` que já aplica o filtro,
    para a view nunca precisar escrever `.do(...)` à mão e nunca poder esquecer.
    """

    @property
    def psicologo(self):
        return self.request.user

    def escopo(self, modelo):
        return modelo.objetos.do(self.psicologo)
