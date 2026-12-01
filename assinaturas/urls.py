from django.urls import path

from . import views

urlpatterns = [
    path('assinatura/', views.assinatura, name='assinatura'),
    path('assinatura/pagamento/', views.pagar, name='pagar_assinatura'),
    path('assinatura/cancelar/', views.cancelar, name='cancelar_assinatura'),
    path('assinatura/webhook/asaas/', views.aviso_do_asaas, name='aviso_do_asaas'),
]
