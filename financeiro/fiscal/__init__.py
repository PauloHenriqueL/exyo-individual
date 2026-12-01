"""Emissão de NFS-e — a fronteira com o fornecedor fiscal.

**O adapter aqui não é preciosismo, é seguro.** A Nuvem Fiscal — que era a
escolha tecnicamente óbvia — comunicou desativação em 22/04/2026 e encerrou em
31/07/2026, com 90 dias de aviso. Quem tivesse construído em cima dela teria
esse prazo para reescrever o módulo fiscal com clientes emitindo em produção,
sob obrigação legal (`complicacoes.md` F2).

Por isso nenhum model, view ou serviço do `financeiro` importa `requests` nem
sabe o nome do fornecedor. Trocar de fornecedor é configuração.
"""

from .base import (
    DadosDaNota, EmissorFiscal, ErroFiscal, RespostaFiscal, obter_emissor,
)

__all__ = [
    'DadosDaNota', 'EmissorFiscal', 'ErroFiscal', 'RespostaFiscal',
    'obter_emissor',
]
