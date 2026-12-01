from django.urls import path

from . import views

urlpatterns = [
    path('entrar/', views.Entrar.as_view(), name='login'),
    path('sair/', views.Sair.as_view(), name='logout'),

    path('senha/', views.PedirNovaSenha.as_view(), name='password_reset'),
    path('senha/enviada/', views.SenhaEnviada.as_view(), name='senha_enviada'),
    path('senha/definir/<uidb64>/<token>/', views.DefinirNovaSenha.as_view(),
         name='password_reset_confirm'),
    path('senha/pronta/', views.SenhaPronta.as_view(), name='senha_pronta'),
    path('configuracoes/', views.configuracoes, name='configuracao'),
    path('configuracoes/horarios/adicionar/', views.adicionar_horario,
         name='adicionar_horario'),
    path('configuracoes/horarios/<int:horario_id>/remover/', views.remover_horario,
         name='remover_horario'),
    # Rota antiga preservada: redireciona para Configurações (CFG-01).
    path('consultorio/', views.consultorio, name='consultorio'),
]
