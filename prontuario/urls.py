from django.urls import path

from . import views

urlpatterns = [
    path('prontuario/', views.lista, name='prontuario'),
    path('prontuario/paciente/<int:paciente_id>/registros/',
         views.por_paciente, name='prontuarios_do_paciente'),
    path('prontuario/novo/', views.novo, name='novo_registro'),
    path('prontuario/anamnese/roteiro/', views.roteiro, name='roteiro_de_anamnese'),
    path('prontuario/anamnese/roteiro/<int:tema_id>/', views.editar_tema, name='editar_tema'),
    path('prontuario/paciente/<int:paciente_id>/ficha/',
         views.ficha_clinica, name='ficha_clinica'),
    path('prontuario/paciente/<int:paciente_id>/anamnese/',
         views.anamnese, name='anamnese_paciente'),
    path('prontuario/<int:registro_id>/', views.editar, name='editar_registro'),
    path('prontuario/<int:registro_id>/sintetizar/', views.sintetizar,
         name='sintetizar_registro'),
    path('prontuario/transcrever/', views.transcrever, name='transcrever_audio'),
    path('prontuario/<int:registro_id>/baixar/<str:tipo>/<str:formato>/',
         views.baixar, name='baixar_documento'),
]
