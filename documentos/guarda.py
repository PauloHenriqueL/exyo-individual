"""Guardar e devolver o arquivo que o psicólogo trouxe de fora.

**O tipo do arquivo não é o que o navegador diz.** O `content_type` do upload
vem do cliente e é forjável: basta renomear. Quem decide aqui é a assinatura
dos primeiros bytes, que é o que os leitores de verdade olham. Um executável
renomeado para `contrato.pdf` é recusado por não começar com `%PDF-`.
"""

from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import transaction

from auditoria.api import Acao, registrar

from .models import TAMANHO_MAXIMO, TIPOS_ACEITOS, ArquivoDoPaciente, ConteudoDeArquivo

_ASSINATURAS = (
    (b'%PDF-', 'application/pdf'),
    (b'\xff\xd8\xff', 'image/jpeg'),
    (b'\x89PNG\r\n\x1a\n', 'image/png'),
)

_GRANDE_DEMAIS = ('Arquivo acima de 10 MB. Digitalize em preto e branco ou '
                  'reduza a resolução da foto.')


@dataclass(frozen=True)
class ArquivoRecebido:
    """O que sobrou do upload depois de conferido."""

    conteudo: bytes
    nome: str
    tipo_mime: str


def conferir(enviado) -> ArquivoRecebido:
    """Lê o upload e devolve o que serve para gravar, ou diz por que não serve."""
    # Antes de ler: `size` vem do cabeçalho, e ler 2 GB para depois recusar
    # seria pagar o custo do ataque.
    if enviado.size > TAMANHO_MAXIMO:
        raise ValidationError(_GRANDE_DEMAIS)
    conteudo = enviado.read()
    if not conteudo:
        raise ValidationError('O arquivo chegou vazio.')
    if len(conteudo) > TAMANHO_MAXIMO:  # o cabeçalho pode mentir; o que foi lido, não
        raise ValidationError(_GRANDE_DEMAIS)
    tipo_mime = next(
        (tipo for assinatura, tipo in _ASSINATURAS if conteudo.startswith(assinatura)), None)
    if tipo_mime is None:
        raise ValidationError('Formato não aceito. Guarde o arquivo em PDF, JPG ou PNG.')
    return ArquivoRecebido(conteudo, _nome_seguro(enviado.name, tipo_mime), tipo_mime)


def _nome_seguro(nome: str, tipo_mime: str) -> str:
    """Um nome sem caminho nem extensão mentirosa.

    O nome vem do computador de quem envia e vai parar num cabeçalho
    `Content-Disposition` no download. Barra, aspas e quebra de linha saem; a
    extensão passa a ser a do formato que os bytes provaram ser.
    """
    limpo = nome.replace('\\', '/').split('/')[-1]
    limpo = ''.join(c for c in limpo if c.isprintable() and c != '"').strip()
    tronco = limpo.rsplit('.', 1)[0][:120] or 'arquivo'
    return tronco + TIPOS_ACEITOS[tipo_mime]


@transaction.atomic
def guardar(psicologo, paciente, recebido: ArquivoRecebido, *, titulo: str, tipo: str,
            restrito: bool = False) -> ArquivoDoPaciente:
    """Grava o metadado e os bytes juntos: arquivo sem conteúdo não chega a existir."""
    arquivo = ArquivoDoPaciente.todos.create(
        psicologo=psicologo, paciente=paciente, tipo=tipo, titulo=titulo.strip(),
        restrito=restrito, nome_do_arquivo=recebido.nome, tipo_mime=recebido.tipo_mime,
        tamanho=len(recebido.conteudo))
    ConteudoDeArquivo.todos.create(
        psicologo=psicologo, arquivo=arquivo, bytes_do_arquivo=recebido.conteudo)
    return arquivo


def conteudo(arquivo: ArquivoDoPaciente) -> bytes:
    """Os bytes, para baixar. Entra na trilha: baixar arquivo de paciente é
    ver dado dele."""
    registrar(Acao.VER, arquivo)
    return bytes(arquivo.conteudo.bytes_do_arquivo)
