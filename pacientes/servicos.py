"""Regras de escrita do vínculo terapêutico.

O encerramento do caso mora em `agenda.servicos`, porque encerrar também
desmarca as sessões futuras, e `pacientes` não enxerga a agenda.
"""

from django.db import transaction

from core.datas import hoje

from .models import Caso, CondicaoDeCobranca, Participacao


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
