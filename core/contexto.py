"""Context processor: o que toda página precisa.

Mora em `core` e não importa nenhum app de domínio — `reverse` resolve as rotas
por nome, sem tocar nas views.
"""

from django.urls import reverse


def navegacao(request):
    return {
        'itens_menu': [
            {'chave': 'painel',       'rotulo': 'Painel',          'url': reverse('painel')},
            {'chave': 'pacientes',    'rotulo': 'Pacientes',       'url': reverse('pacientes')},
            {'chave': 'prontuario',   'rotulo': 'Prontuário',      'url': reverse('prontuario')},
            {'chave': 'documentos',   'rotulo': 'Documentos',      'url': reverse('documentos'),
             'icone': 'sessoes'},
            {'chave': 'agenda',       'rotulo': 'Agenda',          'url': reverse('agenda')},
            {'chave': 'financeiro',   'rotulo': 'Financeiro',      'url': reverse('financeiro')},
            {'chave': 'relatorios',   'rotulo': 'Relatórios',      'url': reverse('relatorios')},
        ],
        # Configurações fica destacada, fora da lista corrida (NAV-01). O menu
        # antigo trazia Marketing (fora do produto) e "Meu consultório", agora
        # absorvido por Configurações (CFG-01).
        'itens_menu_rodape': [
            {'chave': 'configuracao', 'rotulo': 'Configurações', 'url': reverse('configuracao')},
        ],
    }
