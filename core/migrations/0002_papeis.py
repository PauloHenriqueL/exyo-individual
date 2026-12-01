"""Cria os papéis `exyo_app` e `exyo_web` — ver `core/rls.py`.

Roda antes de qualquer tabela de domínio, para o `ALTER DEFAULT PRIVILEGES`
alcançar todas as que forem criadas depois. As permissões de `exyo_web` nas
tabelas de login e de sessão ficam em `contas`, que é onde elas nascem.

A senha de `exyo_web` **não** vive aqui. Defina-a fora do repositório
(`ALTER ROLE exyo_web LOGIN PASSWORD '...'`) e aponte a `DATABASE_URL` para ele.
"""

from django.db import migrations

from core.rls import PAPEL_APLICACAO, PAPEL_WEB

CRIAR = f"""
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{PAPEL_APLICACAO}') THEN
        CREATE ROLE {PAPEL_APLICACAO} NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{PAPEL_WEB}') THEN
        CREATE ROLE {PAPEL_WEB} NOLOGIN;
    END IF;
END
$$;

-- Papéis são do cluster, não do banco: podem ter sobrado de outro banco com
-- atributos diferentes. Só os atributos de segurança — repetir NOLOGIN aqui
-- apagaria o LOGIN que o operador concede a `exyo_web` fora do repositório.
ALTER ROLE {PAPEL_APLICACAO} NOBYPASSRLS;
ALTER ROLE {PAPEL_WEB} NOBYPASSRLS NOINHERIT;

-- O papel de conexão pode **subir** para o da requisição autenticada, e só
-- isso: com NOINHERIT, ser membro não lhe dá os privilégios o tempo todo.
GRANT {PAPEL_APLICACAO} TO {PAPEL_WEB};
-- Sem a associação, quem migra não consegue SET ROLE para eles (a suíte usa).
GRANT {PAPEL_APLICACAO}, {PAPEL_WEB} TO CURRENT_USER;

GRANT USAGE ON SCHEMA public TO {PAPEL_APLICACAO}, {PAPEL_WEB};
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {PAPEL_APLICACAO};
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {PAPEL_APLICACAO};
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {PAPEL_APLICACAO};
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO {PAPEL_APLICACAO};

-- Primeira tabela que o Django cria, antes do ALTER DEFAULT PRIVILEGES acima.
GRANT SELECT ON django_migrations TO {PAPEL_APLICACAO}, {PAPEL_WEB};
"""

REMOVER = f"""
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM {PAPEL_APLICACAO};
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM {PAPEL_APLICACAO};
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {PAPEL_APLICACAO}, {PAPEL_WEB};
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {PAPEL_APLICACAO}, {PAPEL_WEB};
REVOKE ALL ON SCHEMA public FROM {PAPEL_APLICACAO}, {PAPEL_WEB};
"""


class Migration(migrations.Migration):
    dependencies = [('core', '0001_extensoes')]
    run_before = [('contas', '0001_initial')]
    operations = [migrations.RunSQL(CRIAR, REMOVER)]
