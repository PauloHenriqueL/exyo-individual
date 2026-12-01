"""Cria e compartilha o calendário de quem ainda não tem — GCAL-01 e GCAL-05.

Fica em `agenda` e não junto do `criar_psicologo` por causa da P2: `contas`
está acima na cadeia e não pode importar daqui. A restrição acabou melhorando o
desenho — um comando que varre a base é idempotente por natureza e serve
também de backfill, que é justamente o momento em que a quota aperta (G23).
"""

import time

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from agenda.google import ErroDoGoogleAgenda, obter_cliente
from agenda.servicos import provisionar_calendario

Psicologo = get_user_model()

PAUSA = 0.5


class Command(BaseCommand):
    help = 'Provisiona o calendário Google dos psicólogos que ainda não têm.'

    def add_arguments(self, parser):
        parser.add_argument('--email', help='Provisiona só esta conta.')
        parser.add_argument('--pausa', type=float, default=PAUSA)

    def handle(self, *args, **opcoes):
        contas = Psicologo.objects.filter(is_active=True, google_calendar_id='')
        if opcoes['email']:
            contas = contas.filter(email__iexact=opcoes['email'])

        contas = list(contas)
        if not contas:
            self.stdout.write('Todo mundo já tem calendário.')
            return

        cliente = obter_cliente()
        feitos, falhas = 0, 0
        for psicologo in contas:
            try:
                provisionar_calendario(psicologo, cliente=cliente)
            except ErroDoGoogleAgenda as erro:
                falhas += 1
                self.stderr.write(f'{psicologo.email}: {erro}')
            else:
                feitos += 1
                self.stdout.write(f'{psicologo.email}: {psicologo.google_calendar_id}')
            # Criação de calendário é a operação com limite mais apertado, e uma
            # identidade só escreve pela base inteira (G23).
            time.sleep(opcoes['pausa'])

        self.stdout.write(self.style.SUCCESS(f'{feitos} calendário(s) provisionado(s).'))
        if falhas:
            self.stdout.write(self.style.WARNING(
                f'{falhas} falharam. O comando é idempotente: rode de novo.'))
