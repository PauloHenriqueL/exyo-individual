"""Verificações de inicialização que protegem o desenho do tenant.

Existe uma armadilha silenciosa em `ModeloDoPsicologo`: se o model concreto
declarar `class Meta` sem herdar de `ModeloDoPsicologo.Meta` — e todo model vai
declarar, nem que seja para `db_table` —, ele perde `base_manager_name` e
`default_manager_name`. O Django então passa a usar o manager com escopo
internamente, e admin, migrations e travessia de relacionamento quebram com um
`EscopoNaoDefinido` sem nexo aparente.

Em vez de confiar na memória de quem escreve o próximo model, isto vira erro
de inicialização com a correção no texto.
"""

import os

from django.core.checks import Error, Tags, Warning, register


def validar_meta_dos_models_de_tenant(models) -> list[Error]:
    """Recebe models já filtrados; separado para poder testar sem o registro."""
    from .models import ModeloDoPsicologo

    erros = []
    for modelo in models:
        if not issubclass(modelo, ModeloDoPsicologo) or modelo._meta.abstract:
            continue
        if modelo._meta.base_manager_name != 'todos':
            erros.append(Error(
                f'{modelo._meta.label} herda de ModeloDoPsicologo mas perdeu a '
                f'configuração de manager da base.',
                hint=(
                    'A classe Meta do model precisa herdar da Meta da base:\n'
                    '    class Meta(ModeloDoPsicologo.Meta):\n'
                    "        db_table = '...'\n"
                    'Sem isso o Django usa o manager com escopo internamente e '
                    'o admin quebra.'
                ),
                obj=modelo,
                id='core.E001',
            ))
    return erros


@register()
def checar_models_de_tenant(app_configs, **kwargs):
    from django.apps import apps
    return validar_meta_dos_models_de_tenant(apps.get_models())


@register(Tags.database, deploy=True)
def checar_papel_da_aplicacao(app_configs, **kwargs):
    """O papel da `DATABASE_URL` não pode ignorar o isolamento por linha.

    Erro que não está no código, está no ambiente, e que nenhum teste de
    repositório pega: apontar a aplicação para o papel dono deixa as policies
    decorativas. Roda no `check --deploy` do build, conectando com a URL da
    aplicação — o próprio `check` roda com a do dono.
    """
    import dj_database_url
    import psycopg2

    url = os.getenv('DATABASE_URL')
    if not url:
        return [Warning('DATABASE_URL não definida.', id='core.W002')]
    alvo = dj_database_url.parse(url)
    try:
        conexao = psycopg2.connect(
            dbname=alvo['NAME'], user=alvo['USER'], password=alvo['PASSWORD'],
            host=alvo['HOST'], port=alvo['PORT'] or None, **alvo.get('OPTIONS', {}))
    except psycopg2.Error as erro:
        return [Warning(f'Não foi possível conferir o papel da aplicação: {erro}',
                        id='core.W003')]
    try:
        with conexao.cursor() as cursor:
            cursor.execute(
                'SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname = session_user')
            ignora = cursor.fetchone()[0]
    finally:
        conexao.close()
    if ignora:
        return [Error(
            'A DATABASE_URL aponta para um papel que ignora o isolamento por linha.',
            hint='Aponte-a para `exyo_web` e deixe o papel dono só na '
                 'DATABASE_URL_MIGRACAO (ver core/rls.py).',
            id='core.E002')]
    return []
