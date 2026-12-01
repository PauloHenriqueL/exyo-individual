"""Vigia a credencial da nossa conta Google — G22.

Ponto único de falha correlacionado: na P31 existe **uma** identidade dona de
todos os calendários. Se o `refresh_token` dela expirar, for revogado, ou a
conta for suspensa, a agenda de **toda a base** para junto — e o primeiro a
notar seria um cliente, não nós.

Sai com código diferente de zero quando há problema, para o cron do Render
marcar a execução como falha e disparar o alerta dele.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from agenda.google import ErroDoGoogleAgenda, obter_cliente
from agenda.servicos import sessoes_pendentes

Psicologo = get_user_model()

# Acima disto, alguma coisa está errada há tempo suficiente para investigar:
# em regime as pendências são reprocessadas de hora em hora e o número fica
# perto de zero.
PENDENCIAS_SUSPEITAS = 50


class Command(BaseCommand):
    help = 'Confere se a credencial do Google ainda vale e se há acúmulo de pendências.'

    def handle(self, *args, **opcoes):
        problemas = []

        try:
            conta = obter_cliente().verificar_credencial()
        except ErroDoGoogleAgenda as erro:
            problemas.append(f'CREDENCIAL: {erro}')
        else:
            self.stdout.write(f'Credencial válida ({conta}).')

        pendentes = sessoes_pendentes().count()
        if pendentes > PENDENCIAS_SUSPEITAS:
            problemas.append(
                f'PENDÊNCIAS: {pendentes} sessões sem espelho. Em regime o cron '
                f'horário mantém isso perto de zero — acúmulo indica falha contínua.')
        else:
            self.stdout.write(f'{pendentes} sessão(ões) pendente(s).')

        sem_calendario = Psicologo.objects.filter(
            is_active=True, google_calendar_id='').count()
        if sem_calendario:
            self.stdout.write(
                f'{sem_calendario} psicólogo(s) sem calendário — rode '
                f'`provisionar_calendarios`.')

        if problemas:
            for problema in problemas:
                self.stderr.write(self.style.ERROR(problema))
            raise SystemExit(1)

        self.stdout.write(self.style.SUCCESS('Google Agenda saudável.'))
