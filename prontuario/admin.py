from django.contrib import admin

from core.admin import AdminDoPsicologo

from .models import FichaClinica, RegistroDeSessao, RespostaPosSessao


@admin.register(FichaClinica)
class FichaClinicaAdmin(AdminDoPsicologo):
    """Só leitura: a ficha clínica não se altera nem se apaga."""

    list_display = ['paciente', 'registrada_em', 'psicologo']
    search_fields = ['paciente__nome_completo']

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class RespostaInline(admin.TabularInline):
    model = RespostaPosSessao
    extra = 0
    fields = ['numero', 'texto', 'transcrito_em', 'erro']


@admin.register(RegistroDeSessao)
class RegistroDeSessaoAdmin(AdminDoPsicologo):
    inlines = [RespostaInline]
    list_display = ['paciente', 'numero_sessao', 'data_sessao', 'estado', 'psicologo']
    list_filter = ['estado']
    search_fields = ['paciente__nome_completo']
    readonly_fields = ['sintetizado_em', 'assinado_em', 'criado_em', 'atualizado_em']
