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

from django.core.checks import Error, register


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
