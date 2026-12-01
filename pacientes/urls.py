from django.urls import path

from . import views

urlpatterns = [
    path('pacientes/', views.lista, name='pacientes'),
    path('pacientes/novo/', views.novo, name='novo_paciente'),
    path('pacientes/<int:paciente_id>/editar/', views.editar, name='editar_paciente'),
    path('pacientes/<int:paciente_id>/acessos/', views.acessos, name='acessos_paciente'),
    path('atendimentos/', views.casos, name='casos'),
    path('atendimentos/novo/', views.novo_caso, name='novo_caso'),
    path('atendimentos/<int:caso_id>/editar/', views.editar_caso, name='editar_caso'),
    path('busca/', views.busca, name='busca'),
]
