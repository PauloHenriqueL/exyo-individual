from django.urls import path

from . import views

urlpatterns = [
    path('pacientes/', views.lista, name='pacientes'),
    path('pacientes/novo/', views.novo, name='novo_paciente'),
    path('pacientes/<int:paciente_id>/editar/', views.editar, name='editar_paciente'),
    path('pacientes/<int:paciente_id>/acessos/', views.acessos, name='acessos_paciente'),
    path('pacientes/convites/', views.convites, name='convites_de_cadastro'),
    path('pacientes/convites/gerar/', views.gerar_convite, name='gerar_convite_de_cadastro'),
    path('pacientes/convites/<int:convite_id>/revisar/', views.revisar_convite,
         name='revisar_convite_de_cadastro'),
    path('pacientes/convites/<int:convite_id>/cancelar/', views.cancelar_convite,
         name='cancelar_convite_de_cadastro'),
    path('cadastro/<str:token>/', views.cadastro_pelo_paciente, name='cadastro_pelo_paciente'),
    path('atendimentos/', views.casos, name='casos'),
    path('atendimentos/novo/', views.novo_caso, name='novo_caso'),
    path('atendimentos/<int:caso_id>/editar/', views.editar_caso, name='editar_caso'),
    path('busca/', views.busca, name='busca'),
]
