from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('contas.urls')),
    path('', include('assinaturas.urls')),
    path('', include('painel.urls')),
    path('', include('pacientes.urls')),
    path('', include('prontuario.urls')),
    path('', include('agenda.urls')),
    path('', include('financeiro.urls')),
    path('', include('documentos.urls')),
    path('', include('lembretes.urls')),
    path('', include('core.urls')),
]
