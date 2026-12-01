"""RLS do convite de cadastro — e a única fresta do visitante anônimo.

A tabela ganha a policy de sempre: só o dono enxerga. E ganha **mais duas**,
endereçadas a `exyo_web` — o papel de quem abre o link sem estar logado. São
estreitas de propósito:

- **Uma linha só:** a do token que a requisição apresentou. O hash vai numa
  variável de transação (`core.db.aplicar_convite`), como o dono. Sem ela não
  volta linha nenhuma: nem um `SELECT` escrito à mão lista os convites.
- **Responder uma vez só, e dentro do prazo:** a policy de `UPDATE` só alcança
  convite sem resposta e ainda não vencido. O uso único do link não depende
  de a view lembrar de checar.
- **Só as colunas necessárias:** os grants são por coluna. O visitante lê a
  situação do convite e de quem é — nunca as respostas nem o rótulo — e grava
  só a resposta: não troca o dono, o paciente, o prazo nem o hash.

`exyo_web` continua sem permissão em tabela clínica. O que o paciente preenche
fica no convite até o psicólogo revisar e salvar, sob `exyo_app`.
"""

from django.db import migrations

from core import rls

TABELA = 'convite_de_cadastro'

_HASH_DA_REQUISICAO = f"NULLIF(current_setting('{rls.VARIAVEL_DO_CONVITE}', true), '')"

FRESTA = f"""
GRANT SELECT (id, psicologo_id, token_hash, expira_em, respondido_em, aceito_em)
    ON {TABELA} TO {rls.PAPEL_WEB};
GRANT UPDATE (respostas, respondido_em, atualizado_em) ON {TABELA} TO {rls.PAPEL_WEB};

DROP POLICY IF EXISTS convite_pelo_token ON {TABELA};
CREATE POLICY convite_pelo_token ON {TABELA}
    FOR SELECT TO {rls.PAPEL_WEB}
    USING (token_hash = {_HASH_DA_REQUISICAO});

DROP POLICY IF EXISTS resposta_unica_pelo_token ON {TABELA};
CREATE POLICY resposta_unica_pelo_token ON {TABELA}
    FOR UPDATE TO {rls.PAPEL_WEB}
    USING (token_hash = {_HASH_DA_REQUISICAO} AND respondido_em IS NULL
           AND aceito_em IS NULL AND expira_em > now())
    WITH CHECK (token_hash = {_HASH_DA_REQUISICAO});
"""

FECHAR_FRESTA = f"""
DROP POLICY IF EXISTS resposta_unica_pelo_token ON {TABELA};
DROP POLICY IF EXISTS convite_pelo_token ON {TABELA};
REVOKE ALL ON {TABELA} FROM {rls.PAPEL_WEB};
"""


class Migration(migrations.Migration):
    dependencies = [
        ('pacientes', '0003_cadastro_ampliado_e_convite'),
    ]
    operations = [
        *rls.operacoes(TABELA),
        migrations.RunSQL(FRESTA, FECHAR_FRESTA),
    ]
