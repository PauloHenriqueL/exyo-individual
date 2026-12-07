from django.db import migrations, models


def ligar_nos_existentes(apps, schema_editor):
    """O padrão passou a ser ligado; as contas já criadas ganham o mesmo.

    Quem tiver desligado de propósito depois pode desmarcar em Configurações —
    a migração só alcança o estado atual, uma vez.
    """
    Psicologo = apps.get_model('contas', 'Psicologo')
    Psicologo.objects.filter(usa_ia_no_prontuario=False).update(
        usa_ia_no_prontuario=True)


class Migration(migrations.Migration):

    dependencies = [
        ('contas', '0003_cadastro_em_passos'),
    ]

    operations = [
        migrations.AlterField(
            model_name='psicologo',
            name='usa_ia_no_prontuario',
            field=models.BooleanField(
                default=True,
                verbose_name='escrita assistida no registro de sessão'),
        ),
        migrations.RunPython(
            ligar_nos_existentes, migrations.RunPython.noop),
    ]
