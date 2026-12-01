from django.urls import path

from . import views

urlpatterns = [
    path('documentos/', views.lista, name='documentos'),
    path('documentos/novo/<slug:codigo>/', views.novo, name='novo_documento'),
    path('documentos/<int:documento_id>/', views.ler, name='documento'),
    path('documentos/<int:documento_id>/editar/', views.editar, name='editar_documento'),
    path('documentos/<int:documento_id>/exportar/<str:formato>/',
         views.exportar, name='exportar_documento'),
    path('documentos/<int:documento_id>/excluir/', views.excluir, name='excluir_documento'),
    path('documentos/<int:documento_id>/duplicar/', views.duplicar, name='duplicar_documento'),

    path('pacientes/<int:paciente_id>/documentos/',
         views.do_paciente, name='documentos_paciente'),
    path('pacientes/<int:paciente_id>/prontuario-geral/',
         views.prontuario, name='prontuario_geral'),
    path('pacientes/<int:paciente_id>/prontuario-geral/<str:formato>/',
         views.exportar_prontuario, name='exportar_prontuario_geral'),

    path('pacientes/<int:paciente_id>/arquivos/',
         views.enviar_arquivo, name='enviar_arquivo'),
    path('arquivos/<int:arquivo_id>/baixar/', views.baixar_arquivo, name='baixar_arquivo'),
    path('arquivos/<int:arquivo_id>/apagar/', views.apagar_arquivo, name='apagar_arquivo'),
]
