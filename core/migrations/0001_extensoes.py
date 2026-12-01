"""Extensões do Postgres usadas pelo projeto.

Ficam em `core` porque valem para o banco inteiro, não para um app. Criar a
extensão exige privilégio elevado no Postgres — no Neon, o dono do banco tem.
"""

from django.contrib.postgres.operations import UnaccentExtension
from django.db import migrations


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        # Sem isto, buscar "Jose" não encontra "José".
        UnaccentExtension(),
    ]
