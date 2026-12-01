"""Regras de escrita do vínculo terapêutico e do convite de cadastro.

O encerramento do caso mora em `agenda.servicos`, porque encerrar também
desmarca as sessões futuras, e `pacientes` não enxerga a agenda.
"""

import hashlib
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from core import db
from core.datas import hoje

from .models import Caso, CondicaoDeCobranca, ConviteDeCadastro, Participacao

VALIDADE_DO_CONVITE = timedelta(days=7)

# O que o papel da web pode ler do convite (as colunas do GRANT, na migration
# de RLS). As respostas e o rótulo ficam de fora: são do psicólogo.
_COLUNAS_DO_VISITANTE = ('psicologo', 'expira_em', 'respondido_em', 'aceito_em')


def definir_cobranca(caso, *, modelo='por_sessao', valor=None,
                     dia_vencimento=None, a_partir_de=None) -> CondicaoDeCobranca:
    """Registra o combinado de cobrança do caso a partir de uma data.

    Nunca reescreve o que valia antes: corrigir no mesmo dia atualiza a
    condição daquele dia; mudar depois abre uma condição nova. Se nada mudou,
    não grava nada.
    """
    a_partir_de = a_partir_de or hoje()
    if modelo != 'mensalidade':
        dia_vencimento = None

    atual = caso.condicao_em(a_partir_de)
    if atual is not None and (atual.modelo, atual.valor, atual.dia_vencimento) == (
            modelo, valor, dia_vencimento):
        return atual

    condicao, _ = CondicaoDeCobranca.todos.update_or_create(
        caso=caso, vigente_desde=a_partir_de,
        defaults={'psicologo_id': caso.psicologo_id, 'modelo': modelo,
                  'valor': valor, 'dia_vencimento': dia_vencimento})
    # `condicao_em` lê a relação já carregada; sem isto devolveria a antiga.
    getattr(caso, '_prefetched_objects_cache', {}).pop('condicoes', None)
    return condicao


@transaction.atomic
def abrir_caso(psicologo, pacientes, *, tipo, nome='', pagador_paciente=None,
               pagador_nome='', pagador_cpf='', pagador_email='',
               modelo='por_sessao', valor=None, dia_vencimento=None) -> Caso:
    """Abre um atendimento de casal, família ou grupo com quem participa."""
    caso = Caso(psicologo=psicologo, tipo=tipo, nome=nome,
                pagador_paciente=pagador_paciente, pagador_nome=pagador_nome,
                pagador_cpf=pagador_cpf, pagador_email=pagador_email)
    caso.full_clean()
    caso.save()
    for paciente in pacientes:
        participacao = Participacao(psicologo=psicologo, caso=caso, paciente=paciente)
        participacao.full_clean()
        participacao.save()
    definir_cobranca(caso, modelo=modelo, valor=valor, dia_vencimento=dia_vencimento)
    return caso


@transaction.atomic
def alterar_caso(caso, pacientes, *, tipo, nome='', pagador_paciente=None,
                 pagador_nome='', pagador_cpf='', pagador_email='',
                 modelo='por_sessao', valor=None, dia_vencimento=None) -> Caso:
    """Atualiza um atendimento coletivo: identidade, quem participa e cobrança."""
    caso.tipo, caso.nome = tipo, nome
    caso.pagador_paciente = pagador_paciente
    caso.pagador_nome, caso.pagador_cpf, caso.pagador_email = (
        pagador_nome, pagador_cpf, pagador_email)
    caso.full_clean()
    caso.save()

    atuais = {p.paciente_id: p for p in caso.participacoes.all()}
    novos = {paciente.pk for paciente in pacientes}
    for paciente in pacientes:
        if paciente.pk not in atuais:
            Participacao.todos.create(
                psicologo_id=caso.psicologo_id, caso=caso, paciente=paciente)
    for paciente_id, participacao in atuais.items():
        if paciente_id not in novos:
            participacao.delete()
    getattr(caso, '_prefetched_objects_cache', {}).pop('participacoes', None)

    definir_cobranca(caso, modelo=modelo, valor=valor, dia_vencimento=dia_vencimento)
    return caso


# ── Convite de cadastro ─────────────────────────────────────────────────────
#
# Dois lados, com papéis de banco diferentes. O psicólogo (autenticado, no
# escopo dele) gera o link, revisa a resposta e a transforma em paciente. O
# visitante (anônimo, papel da web) apresenta o token e responde uma vez; ele
# nunca toca tabela clínica.

def _hash_do_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def gerar_convite(psicologo, rotulo: str = '') -> tuple[ConviteDeCadastro, str]:
    """Cria o convite e devolve o token **em claro, esta única vez**: no banco
    fica só o hash."""
    token = secrets.token_urlsafe(32)
    convite = ConviteDeCadastro.todos.create(
        psicologo=psicologo, token_hash=_hash_do_token(token), rotulo=rotulo.strip(),
        expira_em=timezone.now() + VALIDADE_DO_CONVITE)
    return convite, token


def iniciais_do_convite(convite) -> tuple[dict, list]:
    """As respostas no formato do formulário de paciente e do conjunto de
    contatos de emergência, para o psicólogo revisar antes de salvar."""
    respostas = convite.respostas
    # Quem informou um nome social quer ser chamado por ele.
    paciente = {**respostas, 'usa_nome_social': bool(respostas.get('nome_social'))}
    return paciente, respostas.get('contatos_de_emergencia', [])


def aceitar_convite(convite, paciente) -> None:
    """O psicólogo salvou o cadastro revisado: o convite passa a apontar para
    o paciente e as respostas são apagadas — o dado existe num lugar só."""
    convite.paciente = paciente
    convite.aceito_em = timezone.now()
    convite.respostas = {}
    convite.save(update_fields=['paciente', 'aceito_em', 'respostas', 'atualizado_em'])


def apresentar_convite(token: str) -> ConviteDeCadastro | None:
    """O convite deste token, ou `None`, para a requisição anônima.

    Diz o hash ao banco antes de perguntar: sem isso a policy não devolve
    nada. Vai pelo `todos` porque não há psicólogo para dar o escopo — quem
    restringe é o banco, à linha do hash apresentado. `order_by('pk')` porque
    a ordenação padrão usa `criado_em`, coluna que o visitante não lê.
    """
    token_hash = _hash_do_token(token)
    db.aplicar_convite(token_hash)
    return (ConviteDeCadastro.todos.select_related('psicologo')
            .only(*_COLUNAS_DO_VISITANTE, 'psicologo__nome_completo')
            .filter(token_hash=token_hash).order_by('pk').first())


def responder_convite(convite, respostas: dict) -> bool:
    """Grava a resposta, **uma vez**. `False` se o link já foi usado ou venceu.

    `update()` condicional, e não `save()`: a condição vai no próprio
    `UPDATE`, então dois envios ao mesmo tempo não passam os dois.
    """
    agora = timezone.now()
    return ConviteDeCadastro.todos.filter(
        pk=convite.pk, respondido_em__isnull=True, aceito_em__isnull=True,
        expira_em__gt=agora,
    ).update(respostas=respostas, respondido_em=agora, atualizado_em=agora) == 1
