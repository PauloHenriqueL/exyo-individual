"""Tranca as tabelas da agenda ao dono (ver `core/rls.py`)."""

from django.db import migrations

from core import rls


class Migration(migrations.Migration):
    dependencies = [
        ('agenda', '0002_initial'),
    ]
    operations = [
        *rls.operacoes(
            'recorrencia',
            'sessao',
            'bloqueio',
        ),
    ]
