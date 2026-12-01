"""Tranca as tabelas do prontuário ao dono (ver `core/rls.py`)."""

from django.db import migrations

from core import rls


class Migration(migrations.Migration):
    dependencies = [
        ('prontuario', '0001_initial'),
    ]
    operations = [
        *rls.operacoes(
            'ficha_clinica',
            'registro_de_sessao',
            'resposta_pos_sessao',
        ),
    ]
