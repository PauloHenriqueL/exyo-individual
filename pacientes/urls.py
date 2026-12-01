from django.urls import path

from . import views

urlpatterns = [
    path('pacientes/', views.lista, name='pacientes'),
    path('pacientes/novo/', views.novo, name='novo_paciente'),
    path('pacientes/<int:paciente_id>/editar/', views.editar, name='editar_paciente'),
    path('pacientes/<int:paciente_id>/inativar/', views.inativar, name='inativar_paciente'),
    path('pacientes/<int:paciente_id>/reativar/', views.reativar, name='reativar_paciente'),
    path('busca/', views.busca, name='busca'),
]
