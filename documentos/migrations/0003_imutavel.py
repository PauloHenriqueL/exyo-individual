"""Documento emitido não muda nem se apaga — nem por SQL cru.

O model já recusa, mas a cópia do que foi entregue serve de prova e não pode
depender só de Python. O gatilho vale só para a linha já emitida: rascunho
continua editável, e emitir (gravar `emitido_em` num rascunho) passa.
"""

from django.db import migrations

from core import rls


class Migration(migrations.Migration):
    dependencies = [
        ('documentos', '0002_rls'),
    ]
    operations = [
        rls.imutavel('documento', quando='OLD.emitido_em IS NOT NULL'),
    ]
