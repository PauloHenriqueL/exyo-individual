"""Regras do prontuário. A view orquestra; quem decide é aqui (P3).

A síntese e a transcrição por IA moram em `ia.py` — este módulo não conhece a
OpenAI, só o adapter.
"""

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from . import ia
from .models import PERGUNTAS, RegistroDeSessao, RespostaPosSessao


def proximo_numero_de_sessao(psicologo, paciente) -> int:
    maior = (
        RegistroDeSessao.objetos.do(psicologo)
        .filter(paciente=paciente)
        .aggregate(maior=Max('numero_sessao'))['maior']
    )
    return (maior or 0) + 1


@transaction.atomic
def criar_registro(psicologo, paciente, data_sessao) -> RegistroDeSessao:
    """Cria o registro e as cinco respostas vazias, prontas para preencher."""
    registro = RegistroDeSessao.todos.create(
        psicologo=psicologo,
        paciente=paciente,
        numero_sessao=proximo_numero_de_sessao(psicologo, paciente),
        data_sessao=data_sessao,
    )
    for pergunta in PERGUNTAS:
        RespostaPosSessao.todos.create(
            psicologo=psicologo, registro=registro, numero=pergunta['numero'])
    return registro


def salvar_respostas(registro, textos: dict) -> None:
    """Grava o que o psicólogo digitou. Só toca no que mudou (parar e retomar)."""
    respostas = {r.numero: r for r in registro.respostas.all()}
    for numero, texto in textos.items():
        resposta = respostas.get(numero)
        if resposta is not None and resposta.texto != texto:
            resposta.texto = texto
            # Uma a uma, e não em lote: é o `save()` que alimenta a auditoria.
            resposta.save(update_fields=['texto', 'atualizado_em'])


def _contexto_da_sintese(registro) -> dict:
    """Junta paciente, ficha, profissional e as 5 respostas para o adapter."""
    paciente = registro.paciente
    psicologo = registro.psicologo
    ficha = getattr(paciente, 'ficha_clinica', None)
    textos = {r.numero: r.texto for r in registro.respostas.all()}
    return {
        'psicologo_nome': psicologo.nome_completo,
        'crp': psicologo.crp,
        'abordagem': getattr(psicologo, 'abordagem', ''),
        'paciente_nome': str(paciente),
        'demanda_inicial': ficha.demanda_inicial if ficha else '',
        'objetivos': ficha.objetivos if ficha else '',
        'modalidade': paciente.get_modalidade_display(),
        'numero_sessao': registro.numero_sessao,
        'data_sessao': registro.data_sessao.strftime('%d/%m/%Y'),
        'q1': textos.get(1, ''),
        'q2': textos.get(2, ''),
        'q3': textos.get(3, ''),
        'q4': textos.get(4, ''),
        'q5': textos.get(5, ''),
    }


def sintetizar(registro) -> RegistroDeSessao:
    """PRO-04 — a IA propõe evolução oficial e notas privativas, separadas.

    Falha da IA não toca o rascunho: quem chama trata `ia.ErroDeIA`.
    """
    resultado = ia.obter_cliente().sintetizar(_contexto_da_sintese(registro))
    registro.evolucao = resultado.evolucao
    registro.notas_privativas = resultado.notas_privativas
    registro.modelo_usado = resultado.modelo_usado
    registro.estado = RegistroDeSessao.SINTETIZADO
    registro.sintetizado_em = timezone.now()
    registro.save(update_fields=[
        'evolucao', 'notas_privativas', 'modelo_usado',
        'estado', 'sintetizado_em', 'atualizado_em'])
    return registro


def transcrever_audio(registro, numero: int, conteudo: bytes, nome: str) -> str:
    """PRO-01/PRO-03 — transcreve o áudio de uma pergunta e o descarta.

    O áudio existe só como bytes em memória; nada é gravado. O texto transcrito
    é anexado ao que já houver na resposta.
    """
    texto = ia.obter_cliente().transcrever(conteudo, nome)
    resposta, _ = RespostaPosSessao.todos.get_or_create(
        registro=registro, numero=numero,
        defaults={'psicologo_id': registro.psicologo_id})
    resposta.texto = f'{resposta.texto}\n{texto}'.strip() if resposta.texto else texto
    resposta.transcrito_em = timezone.now()
    resposta.erro = ''
    resposta.save(update_fields=['texto', 'transcrito_em', 'erro', 'atualizado_em'])
    return resposta.texto


def salvar_revisao(registro, evolucao: str, notas_privativas: str) -> None:
    """O psicólogo edita o texto proposto pela IA antes de assinar (PRO-04)."""
    registro.evolucao = evolucao
    registro.notas_privativas = notas_privativas
    registro.save(update_fields=['evolucao', 'notas_privativas', 'atualizado_em'])


def assinar(registro) -> None:
    """Congela o registro: depois disto não se edita mais (PRO-06)."""
    registro.estado = RegistroDeSessao.ASSINADO
    registro.assinado_em = timezone.now()
    registro.save(update_fields=['estado', 'assinado_em', 'atualizado_em'])
