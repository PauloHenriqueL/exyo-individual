from django.urls import path

from . import views

urlpatterns = [
    path('', views.inicio, name='painel'),
    path('consultas-realizadas/', views.registrar_consultas, name='registrar_consultas'),
    path('relatorios/', views.relatorios, name='relatorios'),
    path('relatorios/exportar/<str:formato>/', views.exportar_relatorio,
         name='exportar_relatorio'),
    path('notificacoes/', views.notificacoes_json, name='notificacoes'),
    path('notificacoes/dispensar/', views.dispensar_notificacao,
         name='dispensar_notificacao'),
    path('pacientes/<int:paciente_id>/', views.ficha, name='ficha_paciente'),
    path('pacientes/<int:paciente_id>/historico/', views.historico,
         name='historico_paciente'),
    path('atendimentos/<int:caso_id>/', views.ficha_caso, name='ficha_caso'),
]
