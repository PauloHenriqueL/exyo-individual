"""Espelha no Google as sessões pendentes — GCAL-03 e GCAL-05.

P6 decidiu cron chamando *management command*, sem fila. Este é o comando que
o Render agenda.

O throttle não é zelo excessivo: a quota da Calendar API é por projeto **e por
usuário**, e na P31 existe **uma** identidade escrevendo pela base inteira
(G23). Em regime o volume é irrelevante; o risco mora no backfill — recriar
calendários ou reprocessar um mês de todos de uma vez.
"""

import time

from django.core.management.base import BaseCommand

from agenda.google import ErroDoGoogleAgenda, obter_cliente
from agenda.servicos import espelhar_sessao, sessoes_pendentes

# 600 req/min por usuário é o teto documentado. Ficamos numa fração dele: o
# custo de ir devagar é um cron mais longo; o de ir rápido é sincronização
# parada para todo mundo.
PAUSA_ENTRE_CHAMADAS = 0.2
TENTATIVAS = 4


class Command(BaseCommand):
    help = 'Espelha no Google Agenda as sessões marcadas como pendentes.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--limite', type=int, default=500,
            help='Máximo de sessões por execução. Mantém o cron previsível.')
        parser.add_argument(
            '--pausa', type=float, default=PAUSA_ENTRE_CHAMADAS,
            help='Segundos entre chamadas ao Google.')

    def handle(self, *args, **opcoes):
        cliente = obter_cliente()
        pendentes = list(sessoes_pendentes()[:opcoes['limite']])

        if not pendentes:
            self.stdout.write('Nada pendente.')
            return

        feitas, falhas = 0, 0
        for sessao in pendentes:
            if self._com_repeticao(sessao, cliente, opcoes['pausa']):
                feitas += 1
            else:
                falhas += 1
            time.sleep(opcoes['pausa'])

        self.stdout.write(self.style.SUCCESS(f'{feitas} sessão(ões) espelhada(s).'))
        if falhas:
            self.stdout.write(self.style.WARNING(
                f'{falhas} continuam pendentes e serão tentadas na próxima execução.'))

    def _com_repeticao(self, sessao, cliente, pausa) -> bool:
        """Recuo exponencial em 403 e 429 — estouro de quota é temporário.

        Desistir na primeira recusa deixaria a sessão pendente por um cron
        inteiro; insistir sem recuo cava mais fundo o buraco da quota.
        """
        espera = pausa
        for tentativa in range(1, TENTATIVAS + 1):
            try:
                return espelhar_sessao(sessao, cliente=cliente, propagar_erros=True)
            except ErroDoGoogleAgenda as erro:
                if not any(c in str(erro) for c in ('403', '429')):
                    raise
                if tentativa == TENTATIVAS:
                    self.stderr.write(f'Quota esgotada na sessão {sessao.pk}: {erro}')
                    return False
                time.sleep(espera)
                espera *= 2
        return False
