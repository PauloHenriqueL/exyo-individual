"""Dispara os lembretes por WhatsApp que estão na hora.

O cron externo chama a rota `/lembretes/disparar/`; este comando é o mesmo
disparo à mão. É idempotente: o que já saiu não sai de novo. Em modo simulado
só registra, sem falar com a Meta.
"""

from django.core.management.base import BaseCommand, CommandError

from lembretes import servicos


class Command(BaseCommand):
    help = 'Envia os lembretes por WhatsApp que estão na hora.'

    def handle(self, *args, **opcoes):
        resultado = servicos.disparar()
        erros = resultado.pop('erros')
        resumo = ', '.join(f'{tipo}: {total}' for tipo, total in resultado.items())
        if erros:
            raise CommandError(f'{resumo}. Falhas: ' + '; '.join(erros))
        self.stdout.write(self.style.SUCCESS(resumo))
