"""Tranca as tabelas de `contas` e dá a `exyo_web` o que o login precisa.

`exyo_web` é o papel da conexão e da requisição anônima: lê e grava a tabela
de sessão e a do psicólogo (autenticar, registrar o último acesso, trocar a
senha) e nada mais. A tabela de sessão sai do alcance de `exyo_app`: ela
guarda a chave de sessão em claro, e lê-la é se passar por qualquer psicólogo
logado. Quem precisa dela é o `SessionMiddleware`, que roda fora da transação
da requisição, sob o papel da conexão.
"""

from django.db import migrations

from core import rls

APP, WEB = rls.PAPEL_APLICACAO, rls.PAPEL_WEB

PERMISSOES = f"""
GRANT SELECT, INSERT, UPDATE, DELETE ON django_session TO {WEB};
GRANT SELECT, INSERT, UPDATE ON psicologo TO {WEB};
GRANT USAGE, SELECT ON SEQUENCE psicologo_id_seq TO {WEB};
GRANT SELECT ON django_content_type, auth_permission, auth_group,
    psicologo_groups, psicologo_user_permissions TO {WEB};
REVOKE ALL ON django_session FROM {APP};
"""

DESFAZER = f"""
GRANT SELECT, INSERT, UPDATE, DELETE ON django_session TO {APP};
REVOKE ALL ON django_session, psicologo, django_content_type, auth_permission,
    auth_group, psicologo_groups, psicologo_user_permissions FROM {WEB};
REVOKE ALL ON SEQUENCE psicologo_id_seq FROM {WEB};
"""


class Migration(migrations.Migration):
    dependencies = [
        ('contas', '0001_initial'),
        ('core', '0002_papeis'),
        ('sessions', '0001_initial'),
    ]
    operations = [
        migrations.RunSQL(rls.ativar_na_raiz('psicologo'), rls.desativar('psicologo')),
        *rls.operacoes(
            'horario_atendimento',
            'perfil_fiscal',
            'dispensa_de_notificacao',
        ),
        migrations.RunSQL(PERMISSOES, DESFAZER),
    ]
