"""Views que abrem mão do papel de domínio."""


def dispensa_escopo(view):
    """Faz a view correr sob o papel da web, mesmo com alguém logado.

    Para as telas de autenticação: elas gravam na tabela de sessão, que o
    papel da aplicação não alcança de propósito — ler a sessão dos outros é
    se passar por eles —, e não tocam dado de domínio.
    """
    view.dispensa_escopo = True
    return view
