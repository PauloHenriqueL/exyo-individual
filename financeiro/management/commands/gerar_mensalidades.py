"""Gera a conta do mês dos pacientes mensalistas (FIN-03).

Roda no cron do Render. Idempotente pela competência: rodar duas vezes no mesmo
mês não duplica cobrança.
"""

from datetime import date

from django.core.management.base import BaseCommand

from financeiro import servicos


class Command(BaseCommand):
    help = 'Cria as contas de mensalidade da competência atual.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--competencia', help='AAAA-MM. Padrão: mês corrente.')

    def handle(self, *args, **opcoes):
        referencia = None
        if opcoes['competencia']:
            ano, mes = (int(p) for p in opcoes['competencia'].split('-')[:2])
            referencia = date(ano, mes, 1)

        resultado = servicos.gerar_mensalidades(referencia=referencia)
        self.stdout.write(self.style.SUCCESS(
            f"{resultado['mensalistas']} mensalistas, "
            f"{resultado['contas_criadas']} contas criadas."))
