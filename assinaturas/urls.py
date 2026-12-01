from django.urls import path

from . import views

urlpatterns = [
    path('assinatura/', views.assinatura, name='assinatura'),
    path('assinatura/pagamento/', views.pagar, name='pagar_assinatura'),
]
