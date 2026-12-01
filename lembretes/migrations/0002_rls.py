"""Tranca o registro de lembretes ao dono (ver `core/rls.py`)."""

from django.db import migrations

from core import rls


class Migration(migrations.Migration):
    dependencies = [
        ('lembretes', '0001_initial'),
    ]
    operations = [
        *rls.operacoes('lembrete_enviado'),
    ]
