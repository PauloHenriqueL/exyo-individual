"""Tranca a trilha ao dono **e** tira da requisição o poder de mudar o passado.

O model já recusa regravar e apagar, mas uma trilha que serve de prova não
pode depender só de Python: uma injeção de SQL numa view qualquer não pode
apagar o rastro do que fez. A requisição fica com `SELECT` e `INSERT`; quem
ainda apaga é o papel dono, no descarte da conta.
"""

from django.db import migrations

from core import rls


class Migration(migrations.Migration):
    dependencies = [
        ('auditoria', '0002_initial'),
    ]
    operations = [
        *rls.operacoes(
            'registro_auditoria',
        ),
        migrations.RunSQL(
            f'REVOKE UPDATE, DELETE, TRUNCATE ON registro_auditoria '
            f'FROM {rls.PAPEL_APLICACAO}, {rls.PAPEL_WEB};',
            f'GRANT UPDATE, DELETE ON registro_auditoria TO {rls.PAPEL_APLICACAO};'),
    ]
