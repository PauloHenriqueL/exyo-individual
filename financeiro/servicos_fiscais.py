"""Emissão de NFS-e — a regra, sem conhecer fornecedor (PJ-02 e PJ-04).

Fica em arquivo próprio e não no `servicos.py` porque o assunto é outro: aquele
é o único escritor de `ContaAReceber.valor_pago`, e misturar dinheiro recebido
com obrigação fiscal num arquivo só embaralharia duas responsabilidades que
falham de formas diferentes.
"""

from __future__ import annotations

import logging
import uuid
from datetime import date
from decimal import Decimal

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.utils import timezone

from contas.models import RegimeFiscal
from contas.servicos import PerfilFiscalIncompleto, habilitar_emissao  # noqa: F401
from .fiscal import DadosDaNota, ErroFiscal, obter_emissor
from .models import DocumentoFiscal

registro = logging.getLogger(__name__)


class EmissaoBloqueada(Exception):
    """A conta não pode emitir: regime errado, cadastro incompleto ou cota."""


def _competencia(data: date) -> date:
    """P28: uma nota por paciente por **mês** de referência."""
    return data.replace(day=1)


def discriminacao_padrao(paciente, competencia: date) -> str:
    """Texto travado, sem campo livre.

    A NFS-e identifica o tomador — obrigatório, e é o que permite o paciente
    deduzir no IR. Mas se a discriminação fosse texto livre, algum psicólogo
    escreveria "sessão sobre luto" num documento que trafega pela prefeitura
    (F7). O mesmo raciocínio da G13, noutro canal.
    """
    return (
        f'Serviços de psicologia prestados a {paciente.nome_de_tratamento}, '
        f'referentes a {competencia:%m/%Y}.'
    )


def preparar_documento(psicologo, paciente, competencia: date, valor: Decimal):
    """Cria a linha em `rascunho` **antes** de qualquer chamada de rede.

    Esta ordem é a defesa contra a nota duplicada (F3). Idempotente: se já
    existe documento vivo para o mesmo paciente e competência, devolve aquele.
    """
    competencia = _competencia(competencia)
    perfil = psicologo.perfil_fiscal_em(competencia)

    if perfil is None or perfil.regime != RegimeFiscal.PJ:
        raise EmissaoBloqueada(
            f'Em {competencia:%m/%Y} esta conta não era PJ. '
            f'NFS-e é instrumento de pessoa jurídica.'
        )
    if not perfil.pode_emitir:
        faltando = ', '.join(perfil.campos_faltando()) or 'emissão de teste em homologação'
        raise EmissaoBloqueada(f'Cadastro fiscal incompleto: falta {faltando}.')
    if not psicologo.consumir('nfse', 1):
        raise EmissaoBloqueada('O plano desta conta não libera emissão de NFS-e.')

    existente = (
        DocumentoFiscal.todos
        .filter(psicologo=psicologo, paciente=paciente, competencia=competencia)
        .exclude(situacao__in=['cancelada', 'substituida'])
        .first()
    )
    if existente:
        return existente

    try:
        with transaction.atomic():
            return DocumentoFiscal.todos.create(
                psicologo=psicologo, paciente=paciente, perfil_fiscal=perfil,
                competencia=competencia, valor=valor,
                discriminacao=discriminacao_padrao(paciente, competencia),
                referencia=f'{psicologo.pk}-{paciente.pk}-{competencia:%Y%m}-{uuid.uuid4().hex[:8]}',
                situacao='rascunho',
            )
    except IntegrityError:
        # Duas abas clicaram ao mesmo tempo; o banco recusou a segunda. Quem
        # perdeu a corrida usa a nota da outra.
        return (
            DocumentoFiscal.todos
            .filter(psicologo=psicologo, paciente=paciente, competencia=competencia)
            .exclude(situacao__in=['cancelada', 'substituida'])
            .first()
        )


def _dados(documento) -> DadosDaNota:
    perfil = documento.perfil_fiscal
    paciente = documento.paciente
    return DadosDaNota(
        referencia=documento.referencia,
        competencia=documento.competencia,
        valor=documento.valor,
        discriminacao=documento.discriminacao,
        emitente_cnpj=perfil.cnpj,
        emitente_razao_social=perfil.razao_social,
        emitente_inscricao_municipal=perfil.inscricao_municipal,
        emitente_municipio=perfil.municipio,
        emitente_uf=perfil.uf,
        codigo_servico=perfil.codigo_servico,
        # Vem do perfil, nunca de constante: o `../hamilton-api/` tem ISS zero
        # hardcoded porque a Allos é imune, e copiar aquilo emitiria nota errada
        # para um psicólogo que paga ISS (F4).
        aliquota_iss=perfil.aliquota_iss,
        tomador_cpf=paciente.cpf,
        tomador_nome=paciente.nome_completo,
        tomador_email=paciente.email,
    )


def emitir(documento, emissor=None) -> DocumentoFiscal:
    """Manda a nota. Nunca reemite quando a situação é incerta.

    Em falha de rede, o documento fica `enfileirado` com o erro registrado, e a
    reconciliação resolve consultando pela referência. Reemitir seria arriscar
    a segunda nota — e cancelar NFS-e tem prazo.
    """
    emissor = emissor or obter_emissor()

    if documento.finalizado:
        return documento
    if documento.situacao == 'processando':
        return reconciliar(documento, emissor=emissor)

    dados = _dados(documento)
    DocumentoFiscal.todos.filter(pk=documento.pk).update(
        situacao='processando', tentativas=documento.tentativas + 1)

    try:
        resposta = emissor.emitir(dados)
    except ErroFiscal as erro:
        registro.warning('Emissão da nota %s falhou: %s', documento.referencia, erro)
        DocumentoFiscal.todos.filter(pk=documento.pk).update(
            situacao='enfileirado', ultimo_erro=str(erro))
        documento.refresh_from_db()
        return documento

    return _aplicar(documento, resposta, emissor)


def reconciliar(documento, emissor=None) -> DocumentoFiscal:
    """Pergunta ao fornecedor em que pé está — PJ-04.

    Cobre os dois casos que a emissão deixa em aberto: a nota que ficou
    `processando` e a que talvez tenha sido criada num POST que estourou
    timeout. Também detecta cancelamento feito fora do sistema (C8): "emitida"
    não é estado final e imutável.
    """
    emissor = emissor or obter_emissor()

    try:
        if documento.id_externo:
            resposta = emissor.consultar(documento.id_externo)
        else:
            resposta = emissor.consultar_por_referencia(documento.referencia)
            if resposta is None:
                # O fornecedor não conhece esta referência: nada foi emitido, e
                # é seguro tentar de novo.
                DocumentoFiscal.todos.filter(pk=documento.pk).update(
                    situacao='enfileirado')
                documento.refresh_from_db()
                return documento
    except ErroFiscal as erro:
        DocumentoFiscal.todos.filter(pk=documento.pk).update(ultimo_erro=str(erro))
        documento.refresh_from_db()
        return documento

    return _aplicar(documento, resposta, emissor)


def _aplicar(documento, resposta, emissor) -> DocumentoFiscal:
    campos = {
        'situacao': resposta.situacao,
        'id_externo': resposta.id_externo,
        'numero': resposta.numero,
        'ultimo_erro': resposta.mensagem if resposta.situacao == 'rejeitada' else '',
    }
    DocumentoFiscal.todos.filter(pk=documento.pk).update(**campos)
    documento.refresh_from_db()

    if resposta.situacao == 'autorizada':
        _guardar_arquivos(documento, resposta, emissor)
    return documento


def _guardar_arquivos(documento, resposta, emissor) -> None:
    """Traz XML e PDF para o nosso storage.

    Link de fornecedor expira e o XML é o documento legal com guarda
    obrigatória — se ele sumir, o cliente perde o histórico fiscal dele.
    Falhar aqui não desfaz a nota: ela está autorizada de qualquer forma.
    """
    for campo, url, extensao in (
        ('xml', resposta.link_xml, 'xml'),
        ('pdf', resposta.link_pdf, 'pdf'),
    ):
        if not url or getattr(documento, campo):
            continue
        try:
            conteudo = emissor.baixar(url)
        except ErroFiscal as erro:
            registro.warning('Não baixei o %s de %s: %s', campo, documento.referencia, erro)
            continue
        getattr(documento, campo).save(
            f'{documento.referencia}.{extensao}', ContentFile(conteudo), save=True)


def cancelar(documento, motivo: str, emissor=None) -> DocumentoFiscal:
    emissor = emissor or obter_emissor()
    if documento.situacao != 'autorizada':
        raise EmissaoBloqueada('Só nota autorizada pode ser cancelada.')
    resposta = emissor.cancelar(documento.id_externo, motivo)
    return _aplicar(documento, resposta, emissor)
