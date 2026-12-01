"""Views genéricas do núcleo. Não conhecem domínio."""

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render

SECOES = {
    'marketing': ('Marketing',
                  'Campanhas de reativação, pesquisa de satisfação e origem dos '
                  'pacientes.'),
    'configuracao': ('Configuração',
                     'Conta, integrações, modelos de documento e regras de '
                     'cobrança.'),
}


@login_required
def em_construcao(request, secao):
    """Tela navegável para item de menu ainda não implementado.

    Existe para que nenhum item do menu leve a link morto durante o piloto.
    """
    if secao not in SECOES:
        raise Http404('Seção desconhecida')
    titulo, descricao = SECOES[secao]
    return render(request, 'em_construcao.html', {
        'menu': secao, 'titulo': titulo, 'descricao': descricao,
    })
