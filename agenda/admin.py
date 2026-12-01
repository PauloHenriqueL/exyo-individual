from django.contrib import admin

from core.admin import AdminDoPsicologo

from .models import Bloqueio, Recorrencia, Sessao


@admin.register(Sessao)
class SessaoAdmin(AdminDoPsicologo):
    list_display = ['caso', 'inicio', 'duracao_min', 'status', 'valor', 'psicologo']
    list_filter = ['status', 'modalidade']
    search_fields = ['caso__nome', 'caso__participacoes__paciente__nome_completo']
    date_hierarchy = 'inicio'
    raw_id_fields = ['caso']


@admin.register(Bloqueio)
class BloqueioAdmin(AdminDoPsicologo):
    list_display = ['titulo', 'tipo', 'inicio', 'fim', 'dia_todo', 'psicologo']
    list_filter = ['tipo', 'dia_todo']
    search_fields = ['titulo']


@admin.register(Recorrencia)
class RecorrenciaAdmin(AdminDoPsicologo):
    list_display = ['caso', 'dia_semana', 'hora', 'frequencia', 'ativa', 'psicologo']
    list_filter = ['ativa', 'frequencia']
    raw_id_fields = ['caso']
