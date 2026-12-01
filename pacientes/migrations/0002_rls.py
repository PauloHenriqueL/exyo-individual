"""Tranca as tabelas de pacientes e atendimentos ao dono (ver `core/rls.py`)."""

from django.db import migrations

from core import rls


class Migration(migrations.Migration):
    dependencies = [
        ('pacientes', '0001_initial'),
    ]
    operations = [
        *rls.operacoes(
            'grupo',
            'paciente',
            'responsavel_legal',
            'contato_de_emergencia',
            'caso',
            'participacao',
            'condicao_de_cobranca',
            'desfecho',
        ),
    ]
