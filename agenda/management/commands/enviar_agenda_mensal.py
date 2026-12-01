"""Manda a cada paciente as consultas do mês — CAL-04.

Um e-mail por paciente por mês, com um `.ics` contendo todas as sessões. A
alternativa óbvia — um aviso por sessão — daria quatro ou cinco e-mails mensais
por paciente, o que é marcação de spam garantida; e a reputação do domínio
remetente é compartilhada por toda a base de psicólogos (G18).

P6: cron chamando comando, sem fila.
"""

from datetime import date, timedelta

from django.core.management.base import BaseCommand

from agenda.emails import enviar_agenda_do_mes
from agenda.models import Sessao


class Command(BaseCommand):
    help = 'Envia a cada paciente as consultas do mês corrente.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--mes', help='AAAA-MM. Sem isto, usa o mês corrente.')

    def handle(self, *args, **opcoes):
        if opcoes['mes']:
            ano, mes = (int(p) for p in opcoes['mes'].split('-'))
        else:
            hoje = date.today()
            ano, mes = hoje.year, hoje.month

        comeco = date(ano, mes, 1)
        fim = (comeco + timedelta(days=32)).replace(day=1)

        sessoes = (
            Sessao.todos
            .filter(inicio__date__gte=comeco, inicio__date__lt=fim)
            .exclude(status__in=['cancelada', 'remarcada'])
            .select_related('paciente', 'psicologo')
            .order_by('paciente_id', 'inicio')
        )

        por_paciente = {}
        for sessao in sessoes:
            por_paciente.setdefault(sessao.paciente, []).append(sessao)

        enviados = sum(
            1 for paciente, lista in por_paciente.items()
            if enviar_agenda_do_mes(paciente, lista)
        )

        self.stdout.write(self.style.SUCCESS(
            f'{enviados} paciente(s) avisado(s) sobre {comeco:%m/%Y}.'))
        sem_email = len(por_paciente) - enviados
        if sem_email:
            self.stdout.write(
                f'{sem_email} sem e-mail cadastrado — nada foi enviado para eles.')
