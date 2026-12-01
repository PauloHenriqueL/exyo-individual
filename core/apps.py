from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = 'core'
    verbose_name = 'Núcleo'

    def ready(self):
        from . import checks  # noqa: F401  (registra as verificações)
