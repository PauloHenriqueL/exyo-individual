from django.contrib import admin
from django.urls import include, path

from contas.views import Sair
from core.escopo import dispensa_escopo

urlpatterns = [
    # O logout do admin apagaria a sessão sob o papel da requisição, que não
    # alcança `django_session`; o do sistema roda fora do escopo e volta ao login.
    path('admin/logout/', dispensa_escopo(Sair.as_view())),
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
