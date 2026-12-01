"""Isolamento por linha (Row-Level Security) no Postgres.

O gerenciador com escopo (`objetos.do(psicologo)`) protege contra esquecimento
em Python. Esta camada vive no banco e protege contra tudo o mais: `.raw()`,
`cursor.execute()`, uma view nova escrita às pressas. Com a policy no lugar, a
linha de outro psicólogo não volta — nem que a consulta peça.

Três papéis, e a separação é o que faz a policy valer:

| Papel        | Usado quando                                   | Alcança                              |
|--------------|------------------------------------------------|--------------------------------------|
| `exyo_owner` | `migrate` e comandos de operação               | tudo (é o dono; ignora RLS)          |
| `exyo_web`   | conexão da aplicação e requisição anônima      | login e sessão; nada de domínio      |
| `exyo_app`   | `SET LOCAL ROLE` na requisição autenticada     | o domínio, filtrado pela policy      |

`exyo_web` é `NOINHERIT`: pode *virar* `exyo_app`, mas não *é*. Um `RESET
ROLE` — a fuga clássica de uma injeção de SQL — cai num papel sem permissão
nenhuma nas tabelas de domínio.

Armadilhas tratadas aqui:

1. O dono da tabela ignora RLS por padrão: daí o `FORCE ROW LEVEL SECURITY`.
2. Variável de sessão vaza pelo pool de conexões: `core/db.py` usa
   `set_config(..., is_local => true)`, que morre com a transação.
3. A tabela do psicólogo precisa ser lida antes de existir alguém logado: a
   policy dela é endereçada por papel.
"""

from django.db import migrations

VARIAVEL_DO_DONO = 'exyo.psicologo_id'
# O hash do convite de cadastro que a requisição anônima apresentou. Mesma
# mecânica da variável do dono: vale só dentro da transação, e sem ela a policy
# do convite não devolve linha nenhuma.
VARIAVEL_DO_CONVITE = 'exyo.convite_hash'

PAPEL_APLICACAO = 'exyo_app'
PAPEL_WEB = 'exyo_web'

_POLICY = 'isolamento_por_psicologo'
_POLICY_DE_LOGIN = 'autenticacao'

# `missing_ok = true` devolve NULL quando ninguém definiu a variável. NULL faz a
# comparação falhar e a policy não devolver linha nenhuma: negar por omissão.
_DONO_DA_SESSAO = f"NULLIF(current_setting('{VARIAVEL_DO_DONO}', true), '')::bigint"


def ativar(tabela: str) -> str:
    """SQL que tranca uma tabela de domínio ao dono da sessão."""
    return f"""
        ALTER TABLE {tabela} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE {tabela} FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS {_POLICY} ON {tabela};
        CREATE POLICY {_POLICY} ON {tabela}
            USING (psicologo_id = {_DONO_DA_SESSAO})
            WITH CHECK (psicologo_id = {_DONO_DA_SESSAO});
    """


def ativar_na_raiz(tabela: str) -> str:
    """Tranca a tabela do próprio psicólogo — a única sem coluna de dono.

    Ela *é* o dono, então a comparação é com a própria chave. A exceção para
    `exyo_web` existe porque autenticar é procurar um usuário que ainda não se
    sabe qual é. É o preço do login, e o motivo de `exyo_web` não ter
    permissão em nenhuma tabela de domínio.
    """
    return f"""
        ALTER TABLE {tabela} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE {tabela} FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS {_POLICY} ON {tabela};
        CREATE POLICY {_POLICY} ON {tabela} TO {PAPEL_APLICACAO}
            USING (id = {_DONO_DA_SESSAO}) WITH CHECK (id = {_DONO_DA_SESSAO});
        DROP POLICY IF EXISTS {_POLICY_DE_LOGIN} ON {tabela};
        CREATE POLICY {_POLICY_DE_LOGIN} ON {tabela} TO {PAPEL_WEB}
            USING (true) WITH CHECK (true);
    """


def desativar(tabela: str) -> str:
    return f"""
        DROP POLICY IF EXISTS {_POLICY_DE_LOGIN} ON {tabela};
        DROP POLICY IF EXISTS {_POLICY} ON {tabela};
        ALTER TABLE {tabela} NO FORCE ROW LEVEL SECURITY;
        ALTER TABLE {tabela} DISABLE ROW LEVEL SECURITY;
    """


def operacoes(*tabelas: str) -> list:
    """As operações de migration que trancam cada tabela ao seu dono."""
    return [migrations.RunSQL(ativar(t), desativar(t)) for t in tabelas]


def imutavel(tabela: str, *, quando: str = '', o_que: str = 'UPDATE OR DELETE') -> migrations.RunSQL:
    """Gatilho que recusa alterar ou apagar uma linha — por SQL cru também.

    `quando` restringe às linhas que já congelaram, escrito sobre `OLD`
    (ex.: `OLD.emitido_em IS NOT NULL`). Vazio: a tabela só acrescenta.
    """
    condicao = f'WHEN ({quando})' if quando else ''
    return migrations.RunSQL(
        f"""
        CREATE OR REPLACE FUNCTION {tabela}_imutavel() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'registro imutável em {tabela}'
                USING ERRCODE = 'restrict_violation';
        END;
        $$ LANGUAGE plpgsql;
        DROP TRIGGER IF EXISTS imutavel ON {tabela};
        CREATE TRIGGER imutavel BEFORE {o_que} ON {tabela}
            FOR EACH ROW {condicao} EXECUTE FUNCTION {tabela}_imutavel();
        """,
        f"""
        DROP TRIGGER IF EXISTS imutavel ON {tabela};
        DROP FUNCTION IF EXISTS {tabela}_imutavel();
        """,
    )
