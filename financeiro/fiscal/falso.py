"""Emissor de desenvolvimento e teste. Não fala com fornecedor nenhum.

A suíte **nunca** emite nota fiscal de verdade — nota emitida por engano em
nome de um psicólogo é problema fiscal dele, não bug nosso a corrigir depois.
"""

from __future__ import annotations

from .base import DadosDaNota, EmissorFiscal, ErroFiscal, RespostaFiscal


class EmissorFalso(EmissorFiscal):
    def __init__(self, autorizar_na_hora: bool = True):
        # O fornecedor real costuma responder `processando` e autorizar depois.
        # Poder simular os dois é o que permite testar a reconciliação.
        self.autorizar_na_hora = autorizar_na_hora
        self.notas: dict[str, dict] = {}
        self.por_referencia: dict[str, str] = {}
        self._proximo = 0

    def emitir(self, dados: DadosDaNota) -> RespostaFiscal:
        if dados.referencia in self.por_referencia:
            # O fornecedor real também recusa referência repetida; simular isso
            # é o que prova que a idempotência do serviço funciona.
            return self.consultar(self.por_referencia[dados.referencia])

        self._proximo += 1
        id_externo = f'nf-falsa-{self._proximo}'
        situacao = 'autorizada' if self.autorizar_na_hora else 'processando'
        self.notas[id_externo] = {
            'situacao': situacao,
            'numero': str(1000 + self._proximo) if situacao == 'autorizada' else '',
            'referencia': dados.referencia,
            'valor': dados.valor,
        }
        self.por_referencia[dados.referencia] = id_externo
        return self.consultar(id_externo)

    def consultar(self, id_externo: str) -> RespostaFiscal:
        if id_externo not in self.notas:
            raise ErroFiscal(f'Nota inexistente: {id_externo}')
        nota = self.notas[id_externo]
        return RespostaFiscal(
            id_externo=id_externo,
            situacao=nota['situacao'],
            numero=nota['numero'],
            link_pdf=f'https://falso/{id_externo}.pdf' if nota['numero'] else '',
            link_xml=f'https://falso/{id_externo}.xml' if nota['numero'] else '',
        )

    def consultar_por_referencia(self, referencia: str) -> RespostaFiscal | None:
        id_externo = self.por_referencia.get(referencia)
        return self.consultar(id_externo) if id_externo else None

    def cancelar(self, id_externo: str, motivo: str) -> RespostaFiscal:
        if id_externo not in self.notas:
            raise ErroFiscal(f'Nota inexistente: {id_externo}')
        self.notas[id_externo]['situacao'] = 'cancelada'
        return self.consultar(id_externo)

    def baixar(self, url: str) -> bytes:
        return f'conteudo de {url}'.encode('utf-8')

    # ------------------------------------------------------------------
    # Só para teste: simula o fornecedor mudando de ideia sozinho.
    # ------------------------------------------------------------------

    def autorizar(self, id_externo: str) -> None:
        self.notas[id_externo]['situacao'] = 'autorizada'
        self.notas[id_externo]['numero'] = str(9000 + len(self.notas))

    def rejeitar(self, id_externo: str) -> None:
        self.notas[id_externo]['situacao'] = 'rejeitada'
