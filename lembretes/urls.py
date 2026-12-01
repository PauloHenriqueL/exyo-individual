from django.urls import path

from . import views

urlpatterns = [
    path('lembretes/disparar/', views.disparar, name='disparar_lembretes'),
    path('lembretes/webhook/', views.webhook, name='webhook_whatsapp'),
    path('configuracoes/whatsapp/', views.configurar, name='configurar_whatsapp'),
    path('pacientes/<int:paciente_id>/whatsapp/', views.do_paciente,
         name='whatsapp_do_paciente'),
]
