"""Contrato do emissor fiscal e escolha da implementação."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.conf import settings


class ErroFiscal(Exception):
    """O fornecedor recusou ou não respondeu."""


@dataclass(frozen=True)
class DadosDaNota:
    """Tudo que o fornecedor precisa, já resolvido pelo domínio.

    Existe para que nenhum adapter precise conhecer `PerfilFiscal`,
    `ContaAReceber` ou `Paciente`. O bloco tributário vem preenchido daqui —
    **nunca** de constante no adapter, que foi o erro do `../hamilton-api/`
    (F4).
    """

    referencia: str            # nosso identificador, enviado ao fornecedor
    competencia: date
    valor: Decimal
    discriminacao: str

    emitente_cnpj: str
    emitente_razao_social: str
    emitente_inscricao_municipal: str
    emitente_municipio: str
    emitente_uf: str

    codigo_servico: str
    aliquota_iss: Decimal

    tomador_cpf: str
    tomador_nome: str
    tomador_email: str


@dataclass(frozen=True)
class RespostaFiscal:
    """O que voltou do fornecedor, traduzido para o nosso vocabulário."""

    id_externo: str
    situacao: str              # 'processando' | 'autorizada' | 'rejeitada' | 'cancelada'
    numero: str = ''
    link_pdf: str = ''
    link_xml: str = ''
    mensagem: str = ''


class EmissorFiscal(ABC):
    """Cinco operações. Quem consome fala só com estas."""

    @abstractmethod
    def emitir(self, dados: DadosDaNota) -> RespostaFiscal:
        """Envia a nota. Pode voltar como `processando`."""

    @abstractmethod
    def consultar(self, id_externo: str) -> RespostaFiscal:
        """Estado atual no fornecedor."""

    @abstractmethod
    def consultar_por_referencia(self, referencia: str) -> RespostaFiscal | None:
        """Busca pela **nossa** referência.

        É este método que impede a nota duplicada: quando o POST estoura
        timeout, não sabemos se o fornecedor recebeu. Reemitir arrisca duas
        notas — e cancelar NFS-e tem prazo. Perguntar pela referência responde
        com certeza (F3).
        """

    @abstractmethod
    def cancelar(self, id_externo: str, motivo: str) -> RespostaFiscal:
        """Cancela, respeitando o prazo do município."""

    @abstractmethod
    def baixar(self, url: str) -> bytes:
        """Traz o PDF ou o XML para guardarmos.

        Link de fornecedor expira, e o XML é o documento legal com guarda
        obrigatória. Se trocarmos de fornecedor, o cliente não pode perder o
        histórico fiscal dele.
        """


_falso_compartilhado = None


def obter_emissor() -> EmissorFiscal:
    """Escolhe a implementação. Falso é o padrão.

    Padrão seguro: esquecer de configurar não emite nota fiscal de verdade em
    nome de ninguém — emite no vazio, onde o erro aparece antes de custar caro.
    """
    global _falso_compartilhado

    from .falso import EmissorFalso

    if not getattr(settings, 'FISCAL_ATIVO', False):
        if _falso_compartilhado is None:
            _falso_compartilhado = EmissorFalso()
        return _falso_compartilhado

    from .nfeio import EmissorNfeIo

    return EmissorNfeIo(
        token=settings.FISCAL_TOKEN,
        ambiente=settings.FISCAL_AMBIENTE,
    )
