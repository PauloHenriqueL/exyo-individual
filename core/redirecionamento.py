"""Destino seguro para redirecionar depois de um POST.

O padrão `redirect(request.POST.get('proximo') or padrao)` é conveniente e é
**redirecionamento aberto**: qualquer um monta um formulário que devolve o
psicólogo logado para um domínio de fora, que é o vetor clássico de phishing —
a vítima sai de um sistema em que confia e cai numa cópia da tela de login.

`url_has_allowed_host_and_scheme` é a defesa que o próprio Django usa no
`LoginView`.
"""

from django.utils.http import url_has_allowed_host_and_scheme


def destino_seguro(request, bruto: str | None, padrao: str) -> str:
    """Devolve `bruto` só se ele apontar para dentro da aplicação."""
    if bruto and url_has_allowed_host_and_scheme(
        bruto, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return bruto
    return padrao
