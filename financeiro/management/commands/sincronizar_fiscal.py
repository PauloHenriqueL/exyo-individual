"""Reconcilia notas com o fornecedor — PJ-04.

Resolve três coisas que a emissão deixa em aberto:

1. Nota que ficou `processando` e o fornecedor já autorizou.
2. Nota `enfileirada` por falha de rede, que precisa ser tentada de novo — mas
   consultando antes, nunca reemitindo às cegas (F3).
3. Cancelamento feito **fora** do sistema, direto no portal da prefeitura:
   "emitida" não é estado final e imutável (C8).

P6: cron chamando comando, sem fila.
"""

import time

from django.core.management.base import BaseCommand

from financeiro.fiscal import obter_emissor
from financeiro.models import DocumentoFiscal
from financeiro.servicos_fiscais import emitir, reconciliar

PAUSA = 0.3


class Command(BaseCommand):
    help = 'Reconcilia com o fornecedor as notas não finalizadas.'

    def add_arguments(self, parser):
        parser.add_argument('--limite', type=int, default=200)
        parser.add_argument('--pausa', type=float, default=PAUSA)

    def handle(self, *args, **opcoes):
        emissor = obter_emissor()

        # Autorizadas entram na varredura de propósito: é assim que o
        # cancelamento feito fora do sistema aparece (C8).
        pendentes = list(
            DocumentoFiscal.todos
            .filter(situacao__in=['enfileirado', 'processando', 'autorizada'])
            .select_related('paciente', 'perfil_fiscal', 'psicologo')
            .order_by('competencia')[:opcoes['limite']]
        )

        if not pendentes:
            self.stdout.write('Nada a reconciliar.')
            return

        mudou = 0
        for documento in pendentes:
            antes = documento.situacao
            if documento.situacao == 'enfileirado':
                emitir(documento, emissor=emissor)
            else:
                reconciliar(documento, emissor=emissor)
            if documento.situacao != antes:
                mudou += 1
                self.stdout.write(
                    f'{documento.referencia}: {antes} → {documento.situacao}')
            time.sleep(opcoes['pausa'])

        self.stdout.write(self.style.SUCCESS(
            f'{len(pendentes)} conferida(s), {mudou} com mudança de situação.'))
