"""Tranca as tabelas dos documentos ao dono (ver `core/rls.py`).

`conteudo_de_arquivo` tem a própria coluna de dono e a policy comum: os bytes
não dependem de uma consulta à tabela do metadado para ficarem isolados.
"""

from django.db import migrations

from core import rls


class Migration(migrations.Migration):
    dependencies = [
        ('documentos', '0001_initial'),
    ]
    operations = [
        *rls.operacoes(
            'documento',
            'arquivo_do_paciente',
            'conteudo_de_arquivo',
        ),
    ]
