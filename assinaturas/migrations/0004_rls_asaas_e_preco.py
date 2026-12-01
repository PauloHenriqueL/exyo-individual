"""Tranca a cobrança pendente ao dono e abre o preço a todos, para leitura.

`preco_da_assinatura` não tem dono: todo psicólogo a lê (a tela mostra o
preço), e só superusuário a altera, pelo `/admin/`. A restrição mora aqui,
numa policy, para valer também contra SQL cru: a escrita só passa quando o
dono da sessão é superusuário. A tabela de psicólogos, sob o papel da
aplicação, devolve só a linha do próprio dono, que é o que a subconsulta lê.

A linha única nasce aqui, sem preço.
"""

from django.db import migrations

from core import rls

_PRECO = 'preco_da_assinatura'
_SUPERUSUARIO = (
    "EXISTS (SELECT 1 FROM psicologo WHERE id = "
    f"NULLIF(current_setting('{rls.VARIAVEL_DO_DONO}', true), '')::bigint AND is_superuser)")


class Migration(migrations.Migration):
    dependencies = [
        ('assinaturas', '0003_asaas_e_preco'),
    ]
    operations = [
        *rls.operacoes('cobranca_da_assinatura'),
        migrations.RunSQL(
            f"""
            ALTER TABLE {_PRECO} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE {_PRECO} FORCE ROW LEVEL SECURITY;
            CREATE POLICY leitura ON {_PRECO} FOR SELECT TO {rls.PAPEL_APLICACAO} USING (true);
            CREATE POLICY so_superusuario ON {_PRECO} FOR ALL TO {rls.PAPEL_APLICACAO}
                USING ({_SUPERUSUARIO}) WITH CHECK ({_SUPERUSUARIO});
            INSERT INTO {_PRECO} (id, valor_mensal, atualizado_em) VALUES (1, NULL, now())
                ON CONFLICT (id) DO NOTHING;
            """,
            f"""
            DELETE FROM {_PRECO};
            DROP POLICY IF EXISTS so_superusuario ON {_PRECO};
            DROP POLICY IF EXISTS leitura ON {_PRECO};
            ALTER TABLE {_PRECO} NO FORCE ROW LEVEL SECURITY;
            ALTER TABLE {_PRECO} DISABLE ROW LEVEL SECURITY;
            """),
    ]
