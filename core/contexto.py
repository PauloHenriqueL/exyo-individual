"""Context processor: o que toda página precisa.

Mora em `core` e não importa nenhum app de domínio — `reverse` resolve as rotas
por nome, sem tocar nas views.
"""

from django.urls import reverse


def navegacao(request):
    return {
        'itens_menu': [
            {'chave': 'pacientes',    'rotulo': 'Pacientes',       'url': reverse('pacientes')},
            {'chave': 'prontuario',   'rotulo': 'Prontuário',      'url': reverse('prontuario')},
            {'chave': 'documentos',   'rotulo': 'Documentos',      'url': reverse('documentos'),
             'icone': 'sessoes'},
            {'chave': 'agenda',       'rotulo': 'Agenda',          'url': reverse('agenda')},
            {'chave': 'financeiro',   'rotulo': 'Financeiro',      'url': reverse('financeiro')},
            {'chave': 'relatorios',   'rotulo': 'Relatórios',      'url': reverse('relatorios')},
        ],
    }
