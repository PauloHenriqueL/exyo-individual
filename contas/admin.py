from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import HorarioAtendimento, PerfilFiscal, Psicologo


class HorarioInline(admin.TabularInline):
    model = HorarioAtendimento
    extra = 0
    fields = ['dia_semana', 'inicio', 'fim']


class PerfilFiscalInline(admin.TabularInline):
    model = PerfilFiscal
    extra = 0
    fields = ['regime', 'vigencia_inicio', 'vigencia_fim']
    ordering = ['-vigencia_inicio']


@admin.register(Psicologo)
class PsicologoAdmin(UserAdmin):
    ordering = ['nome_completo']
    list_display = ['nome_completo', 'email', 'crp', 'is_active', 'criado_em']
    list_filter = ['is_active', 'is_staff']
    search_fields = ['nome_completo', 'email', 'crp', 'cpf']
    inlines = [HorarioInline, PerfilFiscalInline]

    fieldsets = [
        (None, {'fields': ['email', 'password']}),
        ('Identificação', {'fields': ['nome_completo', 'crp', 'cpf', 'telefone', 'foto']}),
        ('Endereço de atendimento', {
            'fields': ['cep', 'logradouro', 'numero', 'complemento', 'bairro', 'cidade', 'uf'],
        }),
        ('Padrões do consultório', {
            'fields': ['valor_sessao_padrao', 'duracao_sessao_padrao', 'cobrar_falta'],
        }),
        ('Permissões', {'fields': ['is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions']}),
        ('Datas', {'fields': ['last_login', 'criado_em']}),
    ]
    readonly_fields = ['criado_em']

    add_fieldsets = [
        (None, {
            'classes': ['wide'],
            'fields': ['email', 'nome_completo', 'password1', 'password2'],
        }),
    ]
