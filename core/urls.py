from django.urls import path

from . import views

urlpatterns = [
    path('secao/<str:secao>/', views.em_construcao, name='em_construcao'),
]
