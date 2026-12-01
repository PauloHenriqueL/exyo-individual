"""Tranca ao dono as tabelas de versão e de anamnese (ver `core/rls.py`)."""

from django.db import migrations

from core import rls


class Migration(migrations.Migration):
    dependencies = [
        ('prontuario', '0003_versoes_ficha_e_anamnese'),
    ]
    operations = [
        *rls.operacoes(
            'versao_prontuario',
            'tema_de_anamnese',
            'anamnese',
            'resposta_de_anamnese',
        ),
    ]
