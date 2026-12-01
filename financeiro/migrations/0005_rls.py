"""Tranca ao dono as tabelas que a despesa com baixa e os outros ganhos criaram."""

from django.db import migrations

from core import rls


class Migration(migrations.Migration):
    dependencies = [
        ('financeiro', '0004_despesa_com_baixa_e_outros_ganhos'),
    ]
    operations = rls.operacoes(
        'baixa_de_despesa',
        'receita_externa',
        'recebimento_externo',
    )
