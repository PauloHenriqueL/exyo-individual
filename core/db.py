"""Ponte entre a requisição e o papel do Postgres.

`SET LOCAL ROLE` e `set_config(..., is_local => true)` valem só dentro de uma
transação, e o Postgres os descarta no fim dela — é o que impede o papel e o
dono de vazarem pelo pool de conexões. Fora de transação eles não fazem nada,
então as funções daqui se recusam a rodar: falhar alto é melhor que um
silêncio que parece sucesso.
"""

from contextlib import contextmanager

from django.db import connection, transaction

from .rls import PAPEL_APLICACAO, PAPEL_WEB, VARIAVEL_DO_CONVITE, VARIAVEL_DO_DONO


class ForaDeTransacao(RuntimeError):
    """Alguém mexeu no papel do banco em autocommit, onde não tem efeito."""


def _executar(sql: str, parametros=None) -> None:
    if connection.get_autocommit():
        raise ForaDeTransacao(
            'O papel do banco só vale dentro de uma transação. '
            'Envolva em `transaction.atomic()`.')
    with connection.cursor() as cursor:
        cursor.execute(sql, parametros)


def _assumir(papel: str, dono: str) -> None:
    # Uma ida ao banco só. A ordem importa: primeiro perder o privilégio,
    # depois dizer de quem é o dado.
    _executar(f'SET LOCAL ROLE {papel}; SELECT set_config(%s, %s, true)',
              [VARIAVEL_DO_DONO, dono])


def assumir_papel_da_web() -> None:
    """Requisição anônima: login e sessão, nada de domínio."""
    _assumir(PAPEL_WEB, '')


def assumir_papel_da_aplicacao(psicologo_id: int) -> None:
    """Requisição autenticada: o domínio, filtrado pelo dono."""
    _assumir(PAPEL_APLICACAO, str(psicologo_id))


def aplicar_convite(token_hash: str) -> None:
    """Diz ao banco qual convite de cadastro a requisição anônima apresentou.

    Sob o papel da web, a tabela de convites só devolve a linha deste hash — e
    só deixa respondê-la uma vez (ver a migration de RLS do convite).
    """
    _executar('SELECT set_config(%s, %s, true)', [VARIAVEL_DO_CONVITE, token_hash])


def devolver_papel() -> None:
    """Volta ao papel da conexão antes do fim da transação.

    Em produção é redundante — a transação fecha logo em seguida. Existe
    porque `SET LOCAL` sobrevive a um savepoint liberado: num teste, que roda
    inteiro dentro de uma transação, a requisição deixaria o resto do teste
    preso ao papel dela. Com a transação marcada para desfazer não há o que
    devolver: o rollback já leva o `SET LOCAL` junto.
    """
    if connection.needs_rollback:
        return
    _executar('RESET ROLE; SELECT set_config(%s, %s, true), set_config(%s, %s, true)',
              [VARIAVEL_DO_DONO, '', VARIAVEL_DO_CONVITE, ''])


@contextmanager
def no_escopo_de(psicologo_id: int):
    """Roda um bloco como a requisição autenticada de um psicólogo.

    Para o que precisa percorrer psicólogos fora de uma requisição deles — a
    rota de cron dos lembretes, que chega anônima.
    """
    with transaction.atomic():
        assumir_papel_da_aplicacao(psicologo_id)
        try:
            yield
        finally:
            devolver_papel()


def papel_atual() -> str:
    with connection.cursor() as cursor:
        cursor.execute('SELECT current_user')
        return cursor.fetchone()[0]
