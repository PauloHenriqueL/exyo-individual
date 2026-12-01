from django.contrib import admin

from core.admin import AdminDoPsicologo

from .models import Grupo, Paciente, ResponsavelLegal


@admin.register(Grupo)
class GrupoAdmin(AdminDoPsicologo):
    list_display = ['nome', 'psicologo']
    search_fields = ['nome']


class ResponsavelInline(admin.TabularInline):
    model = ResponsavelLegal
    extra = 0
    fields = ['nome', 'parentesco', 'cpf', 'telefone', 'email']


@admin.register(Paciente)
class PacienteAdmin(AdminDoPsicologo):
    inlines = [ResponsavelInline]
    list_display = ['nome_completo', 'status', 'modalidade', 'psicologo', 'data_cadastro']
    list_filter = ['status', 'modalidade']
    search_fields = ['nome_completo', 'nome_social', 'cpf', 'email']
    readonly_fields = ['data_cadastro', 'criado_em', 'atualizado_em']
    fieldsets = [
        (None, {'fields': ['psicologo', 'nome_completo', 'nome_social', 'usa_nome_social']}),
        ('Documentos', {'fields': ['cpf', 'rg', 'data_nascimento', 'genero']}),
        ('Contato', {'fields': ['email', 'celular', 'telefone']}),
        ('Atendimento', {'fields': ['modalidade', 'status', 'grupo', 'observacoes']}),
        ('Cobrança', {'fields': ['modelo_cobranca', 'valor_sessao', 'dia_vencimento']}),
        ('Registro', {'fields': ['data_cadastro', 'criado_em', 'atualizado_em']}),
    ]
