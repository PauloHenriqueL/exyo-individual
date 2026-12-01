from django.urls import path

from . import views

urlpatterns = [
    path('financeiro/', views.visao_geral, name='financeiro'),
    path('financeiro/recebimentos/', views.recebimentos, name='recebimentos'),
    path('financeiro/recebimentos/novo/', views.novo_recebimento,
         name='novo_recebimento'),
    path('financeiro/recebimentos/<int:recebimento_id>/estornar/', views.estornar,
         name='estornar_recebimento'),
    path('financeiro/contas/<int:conta_id>/isentar/', views.isentar_conta,
         name='isentar_conta'),
    path('sessao/<int:sessao_id>/pontuar/', views.pontuar, name='pontuar'),
    path('financeiro/livro-caixa/', views.livro_caixa, name='livro_caixa'),
    path('financeiro/fiscal/', views.perfil_fiscal, name='perfil_fiscal'),
    path('financeiro/despesas/', views.despesas, name='despesas'),
    path('financeiro/despesas/nova/', views.nova_despesa, name='nova_despesa'),
    path('financeiro/despesas/<int:despesa_id>/editar/', views.editar_despesa,
         name='editar_despesa'),
    path('financeiro/despesas/<int:despesa_id>/remover/', views.remover_despesa,
         name='remover_despesa'),
]
