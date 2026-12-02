"""A landing pública mostra o preço: o visitante anônimo, sob o papel da web, só lê."""

from django.db import migrations

from core import rls


class Migration(migrations.Migration):
    dependencies = [
        ('assinaturas', '0004_rls_asaas_e_preco'),
    ]
    operations = [
        migrations.RunSQL(
            f"""
            GRANT SELECT ON preco_da_assinatura TO {rls.PAPEL_WEB};
            CREATE POLICY leitura_publica ON preco_da_assinatura FOR SELECT TO {rls.PAPEL_WEB} USING (true);
            """,
            f"""
            DROP POLICY IF EXISTS leitura_publica ON preco_da_assinatura;
            REVOKE SELECT ON preco_da_assinatura FROM {rls.PAPEL_WEB};
            """),
    ]
