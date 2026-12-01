from django.urls import path

from core.escopo import dispensa_escopo

from . import views

urlpatterns = [
    # As telas de autenticação gravam na sessão, que só o papel da web alcança.
    path('entrar/', dispensa_escopo(views.Entrar.as_view()), name='login'),
    path('sair/', dispensa_escopo(views.Sair.as_view()), name='logout'),
    # Criar a conta também: ainda não há psicólogo logado de quem derivar o escopo.
    path('criar-conta/', dispensa_escopo(views.criar_conta), name='criar_conta'),
    # Não é `/cadastro/`: esse endereço é do convite de cadastro do paciente.
    path('quiz/<int:passo>/', views.quiz, name='quiz'),
    path('boas-vindas/vistas/', views.boas_vindas_vistas, name='boas_vindas_vistas'),

    path('senha/', dispensa_escopo(views.PedirNovaSenha.as_view()), name='password_reset'),
    path('senha/enviada/', dispensa_escopo(views.SenhaEnviada.as_view()),
         name='senha_enviada'),
    path('senha/definir/<uidb64>/<token>/',
         dispensa_escopo(views.DefinirNovaSenha.as_view()),
         name='password_reset_confirm'),
    path('senha/pronta/', dispensa_escopo(views.SenhaPronta.as_view()), name='senha_pronta'),
    path('configuracoes/', views.configuracoes, name='configuracao'),
    path('configuracoes/regime/', views.trocar_regime, name='trocar_regime'),
    path('configuracoes/horarios/adicionar/', views.adicionar_horario,
         name='adicionar_horario'),
    path('configuracoes/horarios/<int:horario_id>/remover/', views.remover_horario,
         name='remover_horario'),
    # Rota antiga preservada: redireciona para Configurações (CFG-01).
    path('consultorio/', views.consultorio, name='consultorio'),
]
