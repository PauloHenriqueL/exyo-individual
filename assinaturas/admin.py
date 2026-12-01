from django.contrib import admin

from .models import PrecoDaAssinatura


@admin.register(PrecoDaAssinatura)
class PrecoAdmin(admin.ModelAdmin):
    """Uma linha só, criada pela migration: edita-se, não se cria nem apaga.

    O banco também recusa a escrita de quem não é superusuário (policy da
    migration de RLS), qualquer que seja a permissão dada aqui.
    """

    list_display = ['__str__', 'atualizado_em']
    readonly_fields = ['atualizado_em']

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
