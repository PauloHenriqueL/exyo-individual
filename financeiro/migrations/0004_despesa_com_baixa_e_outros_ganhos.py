"""Despesa vira regra com baixa por mês; entram os ganhos de fora da clínica."""

import django.core.validators
import django.db.models.deletion
import django.db.models.manager
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models


def dar_baixa_no_que_ja_existia(apps, schema_editor):
    """No modelo antigo toda despesa era um lançamento já pago, na data dela:
    cada uma ganha a baixa do próprio mês, e leva o comprovante junto. Sem
    isto o livro caixa, que passa a ler as baixas, esqueceria o que já saiu."""
    Baixa = apps.get_model('financeiro', 'BaixaDeDespesa')
    for despesa in apps.get_model('financeiro', 'Despesa').todos.all():
        Baixa.todos.create(
            psicologo_id=despesa.psicologo_id, despesa=despesa,
            mes=despesa.vencimento.replace(day=1), pago_em=despesa.vencimento,
            valor=despesa.valor, comprovante=despesa.comprovante.name)
        # A marca "repete todo mês" não fazia nada; virar regra mensal agora
        # criaria contas a pagar que o psicólogo nunca lançou.
        if despesa.mensal:
            despesa.mensal = False
            despesa.save(update_fields=['mensal'])


class Migration(migrations.Migration):

    dependencies = [
        ('financeiro', '0003_rls'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RenameField(model_name='despesa', old_name='data', new_name='vencimento'),
        migrations.RenameField(model_name='despesa', old_name='recorrente', new_name='mensal'),
        migrations.CreateModel(
            name='BaixaDeDespesa',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('criado_em', models.DateTimeField(auto_now_add=True, verbose_name='criado em')),
                ('atualizado_em', models.DateTimeField(auto_now=True, verbose_name='atualizado em')),
                ('mes', models.DateField(help_text='Primeiro dia do mês da ocorrência.', verbose_name='mês')),
                ('pago_em', models.DateField(verbose_name='pago em')),
                ('valor', models.DecimalField(decimal_places=2, max_digits=10, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))], verbose_name='valor pago')),
                ('comprovante', models.FileField(blank=True, null=True, upload_to='comprovantes/', verbose_name='comprovante')),
            ],
            options={
                'verbose_name': 'baixa de despesa',
                'verbose_name_plural': 'baixas de despesa',
                'db_table': 'baixa_de_despesa',
                'abstract': False,
                'base_manager_name': 'todos',
                'default_manager_name': 'todos',
            },
            managers=[
                ('todos', django.db.models.manager.Manager()),
            ],
        ),
        migrations.CreateModel(
            name='RecebimentoExterno',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('criado_em', models.DateTimeField(auto_now_add=True, verbose_name='criado em')),
                ('atualizado_em', models.DateTimeField(auto_now=True, verbose_name='atualizado em')),
                ('mes', models.DateField(help_text='Primeiro dia do mês da ocorrência.', verbose_name='mês')),
                ('recebido_em', models.DateField(verbose_name='recebido em')),
                ('valor', models.DecimalField(decimal_places=2, max_digits=10, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))], verbose_name='valor recebido')),
            ],
            options={
                'verbose_name': 'recebimento de fora da clínica',
                'verbose_name_plural': 'recebimentos de fora da clínica',
                'db_table': 'recebimento_externo',
                'abstract': False,
                'base_manager_name': 'todos',
                'default_manager_name': 'todos',
            },
            managers=[
                ('todos', django.db.models.manager.Manager()),
            ],
        ),
        migrations.CreateModel(
            name='ReceitaExterna',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('criado_em', models.DateTimeField(auto_now_add=True, verbose_name='criado em')),
                ('atualizado_em', models.DateTimeField(auto_now=True, verbose_name='atualizado em')),
                ('descricao', models.CharField(max_length=150, verbose_name='descrição')),
                ('valor', models.DecimalField(decimal_places=2, max_digits=10, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))], verbose_name='valor')),
                ('vencimento', models.DateField(verbose_name='vencimento')),
                ('mensal', models.BooleanField(default=False, verbose_name='repete todo mês')),
                ('fim', models.DateField(blank=True, help_text='Só para o que repete e tem mês para acabar: qualquer dia do último mês.', null=True, verbose_name='último mês')),
                ('forma', models.CharField(choices=[('pix', 'Pix'), ('dinheiro', 'Dinheiro'), ('transferencia', 'Transferência'), ('cartao', 'Cartão'), ('outro', 'Outro')], default='pix', max_length=15, verbose_name='forma')),
                ('entra_no_carne_leao', models.BooleanField(default=True, help_text='Marque a renda de autônomo (supervisão, palestra). Desmarque o que já é tributado na fonte, como salário CLT.', verbose_name='entra no carnê-leão')),
                ('observacao', models.CharField(blank=True, max_length=200, verbose_name='observação')),
            ],
            options={
                'verbose_name': 'ganho de fora da clínica',
                'verbose_name_plural': 'ganhos de fora da clínica',
                'db_table': 'receita_externa',
                'ordering': ['vencimento', 'descricao'],
                'abstract': False,
                'base_manager_name': 'todos',
                'default_manager_name': 'todos',
            },
            managers=[
                ('todos', django.db.models.manager.Manager()),
            ],
        ),
        migrations.AlterModelOptions(
            name='despesa',
            options={'base_manager_name': 'todos', 'default_manager_name': 'todos', 'ordering': ['vencimento', 'descricao'], 'verbose_name': 'despesa', 'verbose_name_plural': 'despesas'},
        ),
        migrations.RemoveIndex(
            model_name='despesa',
            name='despesa_psicolo_c6f2b5_idx',
        ),
        migrations.AddField(
            model_name='despesa',
            name='fim',
            field=models.DateField(blank=True, help_text='Só para o que repete e tem mês para acabar: qualquer dia do último mês.', null=True, verbose_name='último mês'),
        ),
        migrations.AlterField(
            model_name='categoriadespesa',
            name='dedutivel',
            field=models.BooleanField(default=True, help_text='Entra no livro caixa: abate do rendimento na previsão do carnê-leão.', verbose_name='dedutível'),
        ),
        migrations.AlterField(
            model_name='despesa',
            name='mensal',
            field=models.BooleanField(default=False, verbose_name='repete todo mês'),
        ),
        migrations.AlterField(
            model_name='despesa',
            name='valor',
            field=models.DecimalField(decimal_places=2, max_digits=10, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))], verbose_name='valor'),
        ),
        migrations.AlterField(
            model_name='despesa',
            name='vencimento',
            field=models.DateField(verbose_name='vencimento'),
        ),
        migrations.AddIndex(
            model_name='despesa',
            index=models.Index(fields=['psicologo', 'vencimento'], name='despesa_psicolo_6496da_idx'),
        ),
        migrations.AddField(
            model_name='baixadedespesa',
            name='despesa',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='baixas', to='financeiro.despesa', verbose_name='despesa'),
        ),
        migrations.AddField(
            model_name='baixadedespesa',
            name='psicologo',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='%(class)ss', to=settings.AUTH_USER_MODEL, verbose_name='psicólogo'),
        ),
        migrations.AddField(
            model_name='recebimentoexterno',
            name='psicologo',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='%(class)ss', to=settings.AUTH_USER_MODEL, verbose_name='psicólogo'),
        ),
        migrations.AddField(
            model_name='receitaexterna',
            name='psicologo',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='%(class)ss', to=settings.AUTH_USER_MODEL, verbose_name='psicólogo'),
        ),
        migrations.AddField(
            model_name='recebimentoexterno',
            name='receita',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='baixas', to='financeiro.receitaexterna', verbose_name='ganho'),
        ),
        migrations.AddIndex(
            model_name='baixadedespesa',
            index=models.Index(fields=['psicologo', 'pago_em'], name='baixa_de_de_psicolo_85180a_idx'),
        ),
        migrations.AddConstraint(
            model_name='baixadedespesa',
            constraint=models.UniqueConstraint(fields=('despesa', 'mes'), name='uma_baixa_por_despesa_por_mes'),
        ),
        migrations.AddIndex(
            model_name='receitaexterna',
            index=models.Index(fields=['psicologo', 'vencimento'], name='receita_ext_psicolo_1fc36c_idx'),
        ),
        migrations.AddIndex(
            model_name='recebimentoexterno',
            index=models.Index(fields=['psicologo', 'recebido_em'], name='recebimento_psicolo_7e9c9f_idx'),
        ),
        migrations.AddConstraint(
            model_name='recebimentoexterno',
            constraint=models.UniqueConstraint(fields=('receita', 'mes'), name='um_recebimento_por_receita_por_mes'),
        ),
        migrations.RunPython(dar_baixa_no_que_ja_existia, migrations.RunPython.noop),
        # As chaves estrangeiras são conferidas no fim da transação; com a
        # conferência pendente o Postgres recusa o `ALTER TABLE` que vem a seguir.
        migrations.RunSQL('SET CONSTRAINTS ALL IMMEDIATE', 'SET CONSTRAINTS ALL DEFERRED'),
        migrations.RemoveField(
            model_name='despesa',
            name='comprovante',
        ),
    ]
