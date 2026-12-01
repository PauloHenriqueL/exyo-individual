"""Carrega a tabela do IRPF de 2026 (Lei 15.270/2025).

Migração de dados e não fixture, para que um banco novo já nasça sabendo
calcular: sem a tabela, o livro caixa aparece e a previsão de imposto não.

Os valores foram conferidos em duas fontes independentes e a consistência
interna foi verificada nos pontos de virada — em R$ 2.826,65 as faixas de 7,5%
e 15% dão o mesmo imposto (R$ 29,83), e o mesmo vale nas outras duas viradas.
É a checagem que pega erro de transcrição, que é o erro provável aqui.

O redutor entra **desligado**. Ver `servicos_irpf._redutor`: há divergência
sobre ele valer para o carnê-leão, e ligar por engano faz o cliente recolher a
menos e pagar multa.
"""

from decimal import Decimal

from django.db import migrations

FAIXAS_2026 = [
    # (limite, alíquota %, parcela a deduzir)
    (Decimal('2428.80'), Decimal('0.00'), Decimal('0.00')),
    (Decimal('2826.65'), Decimal('7.50'), Decimal('182.16')),
    (Decimal('3751.05'), Decimal('15.00'), Decimal('394.16')),
    (Decimal('4664.68'), Decimal('22.50'), Decimal('675.49')),
    (None, Decimal('27.50'), Decimal('908.73')),
]


def carregar(apps, schema_editor):
    TabelaIRPF = apps.get_model('financeiro', 'TabelaIRPF')
    FaixaIRPF = apps.get_model('financeiro', 'FaixaIRPF')

    tabela, _ = TabelaIRPF.objects.get_or_create(
        ano=2026,
        defaults={
            'deducao_por_dependente': Decimal('189.59'),
            'redutor_ativo': False,
            'redutor_isencao_ate': Decimal('5000.00'),
            'redutor_teto': Decimal('7350.00'),
            'redutor_constante': Decimal('978.62'),
            'redutor_coeficiente': Decimal('0.133145'),
            'fonte': 'Lei 15.270/2025; conferido em duas fontes e nos pontos '
                     'de virada das faixas.',
        },
    )
    for limite, aliquota, parcela in FAIXAS_2026:
        FaixaIRPF.objects.get_or_create(
            tabela=tabela, limite=limite,
            defaults={'aliquota': aliquota, 'parcela_deduzir': parcela},
        )


def descarregar(apps, schema_editor):
    apps.get_model('financeiro', 'TabelaIRPF').objects.filter(ano=2026).delete()


class Migration(migrations.Migration):
    dependencies = [('financeiro', '0003_tabelairpf_faixairpf')]
    operations = [migrations.RunPython(carregar, descarregar)]
