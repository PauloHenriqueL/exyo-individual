"""Empurra a janela de sessões recorrentes para a frente (AGD-04).

Roda no cron do Render, uma vez por dia. P6 decidiu cron em vez de fila: a
30 assinantes, operar Celery para um trabalho diário seria foguete para
atravessar a rua.

É idempotente: rodar duas vezes no mesmo dia não duplica sessão.
"""

from django.core.management.base import BaseCommand

from agenda import servicos


class Command(BaseCommand):
    help = 'Materializa as sessões futuras das recorrências ativas.'

    def handle(self, *args, **opcoes):
        resultado = servicos.estender_recorrencias()
        self.stdout.write(self.style.SUCCESS(
            f"{resultado['recorrencias']} recorrências ativas, "
            f"{resultado['sessoes_criadas']} sessões criadas."))
