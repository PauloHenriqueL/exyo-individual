from django.urls import path

from . import views

urlpatterns = [
    path('prontuario/', views.lista, name='prontuario'),
    path('prontuario/novo/', views.novo, name='novo_registro'),
    path('prontuario/<int:registro_id>/', views.editar, name='editar_registro'),
    path('prontuario/<int:registro_id>/transcrever/<int:numero>/',
         views.transcrever, name='transcrever_resposta'),
    path('prontuario/<int:registro_id>/baixar/<str:tipo>/<str:formato>/',
         views.baixar, name='baixar_documento'),
]
