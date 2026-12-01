"""Tranca as tabelas do financeiro ao dono (ver `core/rls.py`).

A tabela do IRPF é a mesma para o país inteiro: não tem dono nem policy, e a
requisição só a lê.
"""

from django.db import migrations

from core import rls


class Migration(migrations.Migration):
    dependencies = [
        ('financeiro', '0002_tabela_irpf_2026'),
    ]
    operations = [
        *rls.operacoes(
            'conta_a_receber',
            'recebimento',
            'aplicacao_de_recebimento',
            'categoria_despesa',
            'despesa',
            'documento_fiscal',
        ),
        migrations.RunSQL(
            f'REVOKE INSERT, UPDATE, DELETE ON tabela_irpf, faixa_irpf FROM {rls.PAPEL_APLICACAO};',
            f'GRANT INSERT, UPDATE, DELETE ON tabela_irpf, faixa_irpf TO {rls.PAPEL_APLICACAO};'),
    ]
