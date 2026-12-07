from django.urls import path

from . import views

urlpatterns = [
    path('agenda/', views.semana, name='agenda'),
    path('agenda/sessao/nova/', views.nova_sessao, name='nova_sessao'),
    path('agenda/valor-do-caso/', views.valor_do_caso, name='valor_do_caso'),
    path('agenda/sessao/<int:sessao_id>/editar/', views.editar_sessao,
         name='editar_sessao'),
    path('agenda/sessao/<int:sessao_id>/cancelar/', views.cancelar_sessao,
         name='cancelar_sessao'),
    path('agenda/recorrencias/', views.recorrencias, name='recorrencias'),
    path('agenda/recorrencias/nova/', views.nova_recorrencia, name='nova_recorrencia'),
    path('agenda/recorrencias/<int:recorrencia_id>/encerrar/',
         views.encerrar_recorrencia, name='encerrar_recorrencia'),
    path('atendimentos/<int:caso_id>/encerrar/', views.encerrar_caso,
         name='encerrar_caso'),
    path('atendimentos/<int:caso_id>/retomar/', views.retomar_caso,
         name='retomar_caso'),
    path('agenda/google/conectar/', views.conectar_google, name='conectar_google'),
    path('agenda/google/reenviar-convite/', views.reenviar_convite_google,
         name='reenviar_convite_google'),
    path('agenda/bloqueio/novo/', views.novo_bloqueio, name='novo_bloqueio'),
    path('agenda/bloqueio/<int:bloqueio_id>/remover/', views.remover_bloqueio,
         name='remover_bloqueio'),
]
