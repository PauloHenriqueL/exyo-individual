"""Regras do prontuário. A view orquestra; quem decide é aqui (P3).

A síntese e a transcrição por IA moram em `ia.py` — este módulo não conhece a
OpenAI, só o adapter.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from pacientes.models import Paciente

from . import ia
from .models import (
    PERGUNTAS, FichaClinica, Origem, RegistroDeSessao, RespostaPosSessao,
    VersaoProntuario,
)

# O que a IA recebe no lugar do nome do paciente, no bloco de identificação.
# Depois da síntese o código põe o nome de volta: ele nunca sai da máquina.
MARCA_DO_PACIENTE = '[PACIENTE]'


class IANaoPermitida(Exception):
    """O sistema recusou chamar a IA: a opção está desligada ou o mês fechou."""


def proximo_numero_de_sessao(psicologo, paciente) -> int:
    maior = (
        RegistroDeSessao.objetos.do(psicologo)
        .filter(paciente=paciente)
        .aggregate(maior=Max('numero_sessao'))['maior']
    )
    return (maior or 0) + 1


def sessoes_da_agenda(psicologo):
    """As sessões a que um registro pode se ligar. O model chega pela
    referência textual do campo: este app não importa `agenda`."""
    sessoes = RegistroDeSessao._meta.get_field('sessao').related_model.objetos
    return sessoes.do(psicologo).select_related('caso')


def sessoes_a_registrar(psicologo, paciente):
    """Sessões do paciente que já ocorreram e ainda não têm registro — para
    abrir o prontuário direto a partir delas (PRO-03). Mesma fronteira com a
    agenda que `sessoes_da_agenda`: o model vem pela referência do campo."""
    com_registro = (
        RegistroDeSessao.objetos.do(psicologo)
        .filter(sessao__isnull=False)
        .values_list('sessao_id', flat=True)
    )
    return (
        sessoes_da_agenda(psicologo).ativas()
        .filter(caso__participacoes__paciente=paciente, inicio__lte=timezone.now())
        .exclude(pk__in=com_registro)
        .order_by('-inicio')
    )


@transaction.atomic
def criar_registro(psicologo, paciente, data_sessao, sessao=None) -> RegistroDeSessao:
    """Cria o registro e as cinco respostas vazias, prontas para preencher."""
    registro = RegistroDeSessao.todos.create(
        psicologo=psicologo,
        paciente=paciente,
        sessao=sessao,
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


def nomes_a_esconder(psicologo, paciente) -> list[str]:
    """Os nomes de pessoa que o sistema conhece em volta deste paciente: o
    dele (o completo e o social), os de quem divide atendimento com ele —
    casal, família, grupo — e os dos responsáveis legais."""
    pessoas = (Paciente.objetos.do(psicologo)
               .filter(participacoes__caso__participacoes__paciente=paciente)
               .values_list('nome_completo', 'nome_social'))
    nomes = {nome for pessoa in pessoas for nome in pessoa}
    nomes.update(paciente.responsaveis.values_list('nome', flat=True))
    return sorted(nomes - {''})


def _contexto_da_sintese(registro) -> dict:
    """Junta profissional, ficha e as 5 respostas para o adapter.

    Todo texto livre passa por `ia.anonimizar`, e o nome do paciente vai como
    `MARCA_DO_PACIENTE`: nada aqui diz quem é a pessoa atendida.
    """
    paciente = registro.paciente
    psicologo = registro.psicologo
    ficha = ficha_vigente(psicologo, paciente)
    nomes = nomes_a_esconder(psicologo, paciente)
    textos = {r.numero: ia.anonimizar(r.texto, nomes=nomes)
              for r in registro.respostas.all()}
    return {
        'psicologo_nome': psicologo.nome_completo,
        'crp': psicologo.crp,
        'abordagem': psicologo.abordagem_descrita,
        'paciente_nome': MARCA_DO_PACIENTE,
        'demanda_inicial': ia.anonimizar(ficha.demanda_inicial, nomes=nomes) if ficha else '',
        'objetivos': ia.anonimizar(ficha.objetivos, nomes=nomes) if ficha else '',
        'modalidade': paciente.get_modalidade_display(),
        'numero_sessao': registro.numero_sessao,
        'data_sessao': registro.data_sessao.strftime('%d/%m/%Y'),
        **{f'q{numero}': textos.get(numero, '') for numero in range(1, 6)},
    }


# ── IA: opção do psicólogo e teto do mês ────────────────────────────────────

def sinteses_no_mes(psicologo) -> int:
    """Quantos registros esta conta sintetizou no mês corrente.

    Conta pelo próprio registro (`sintetizado_em`), e não por um contador:
    contador é estado a mais para manter em sincronia com a mesma informação.
    """
    agora = timezone.localtime()
    return RegistroDeSessao.objetos.do(psicologo).filter(
        sintetizado_em__year=agora.year, sintetizado_em__month=agora.month).count()


def passou_do_teto(psicologo) -> bool:
    """A chave é uma só e quem paga é quem hospeda. Zero desliga o teto."""
    teto = settings.IA_SINTESES_POR_MES
    return bool(teto) and sinteses_no_mes(psicologo) >= teto


def _exigir_ia_ligada(psicologo) -> None:
    # Mandar conteúdo de sessão a um terceiro é decisão de sigilo de quem
    # atende. A recusa mora aqui, e não na tela, para nenhum caminho pular.
    if not psicologo.usa_ia_no_prontuario:
        raise IANaoPermitida(
            'A escrita assistida está desligada. Ligue em Configurações.')


def sintetizar(registro) -> RegistroDeSessao:
    """PRO-04 — a IA propõe evolução oficial e notas privativas, separadas.

    Falha da IA não toca o rascunho: quem chama trata `ia.ErroDeIA`.
    """
    psicologo = registro.psicologo
    _exigir_ia_ligada(psicologo)
    if passou_do_teto(psicologo):
        raise IANaoPermitida(
            f'Você chegou ao limite de {settings.IA_SINTESES_POR_MES} sínteses '
            'com IA neste mês. Escrever a evolução à mão continua funcionando, '
            'e o limite volta no dia 1º.')
    resultado = ia.obter_cliente().sintetizar(_contexto_da_sintese(registro))
    nome = str(registro.paciente)
    registro.evolucao = resultado.evolucao.replace(MARCA_DO_PACIENTE, nome)
    registro.notas_privativas = resultado.notas_privativas.replace(MARCA_DO_PACIENTE, nome)
    registro.origem = Origem.IA
    registro.modelo_usado = resultado.modelo_usado
    registro.estado = RegistroDeSessao.SINTETIZADO
    registro.sintetizado_em = timezone.now()
    registro.save(update_fields=[
        'evolucao', 'notas_privativas', 'origem', 'modelo_usado',
        'estado', 'sintetizado_em', 'atualizado_em'])
    return registro


def transcrever_audio(registro, numero: int, conteudo: bytes, nome: str) -> str:
    """PRO-01/PRO-03 — transcreve o áudio de uma pergunta e o descarta.

    O áudio existe só como bytes em memória; nada é gravado. O texto transcrito
    é anexado ao que já houver na resposta.
    """
    _exigir_ia_ligada(registro.psicologo)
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
    """O psicólogo escreve a evolução, ou edita a que a IA propôs (PRO-04)."""
    registro.evolucao = evolucao
    registro.notas_privativas = notas_privativas
    registro.save(update_fields=['evolucao', 'notas_privativas', 'atualizado_em'])


# ── Assinatura e versões ────────────────────────────────────────────────────

@transaction.atomic
def assinar(registro) -> VersaoProntuario:
    """Congela o texto numa versão (PRO-06). Dali em diante o registro só
    muda por `corrigir`, e a versão não muda nunca."""
    if not registro.evolucao.strip():
        raise ValidationError('Escreva a evolução antes de assinar.')
    agora = timezone.now()
    ultima = registro.versoes.aggregate(maior=Max('numero'))['maior'] or 0
    versao = VersaoProntuario.todos.create(
        psicologo_id=registro.psicologo_id, registro=registro, numero=ultima + 1,
        evolucao=registro.evolucao, notas_privativas=registro.notas_privativas,
        origem=registro.origem, modelo_usado=registro.modelo_usado, assinada_em=agora)
    registro.estado = RegistroDeSessao.ASSINADO
    registro.assinado_em = agora
    registro.save(update_fields=['estado', 'assinado_em', 'atualizado_em'])
    return versao


def corrigir(registro) -> None:
    """Reabre o rascunho de um registro assinado.

    O texto do rascunho já é o da última versão — assinado, o registro não se
    edita. Ela continua guardada e valendo; a próxima assinatura grava a
    versão seguinte.
    """
    registro.estado = RegistroDeSessao.RASCUNHO
    registro.assinado_em = None
    registro.save(update_fields=['estado', 'assinado_em', 'atualizado_em'])


def descartar_correcao(registro) -> None:
    """Desiste da correção: o registro volta a ser o que a última versão diz."""
    versao = registro.versao_vigente
    registro.evolucao = versao.evolucao
    registro.notas_privativas = versao.notas_privativas
    registro.origem = versao.origem
    registro.modelo_usado = versao.modelo_usado
    registro.estado = RegistroDeSessao.ASSINADO
    registro.assinado_em = versao.assinada_em
    registro.save(update_fields=[
        'evolucao', 'notas_privativas', 'origem', 'modelo_usado',
        'estado', 'assinado_em', 'atualizado_em'])


# ── Ficha clínica ───────────────────────────────────────────────────────────

def ficha_vigente(psicologo, paciente) -> FichaClinica | None:
    """A ficha que vale: a mais recente. As anteriores ficam guardadas."""
    return FichaClinica.objetos.do(psicologo).filter(paciente=paciente).first()


def salvar_ficha(psicologo, paciente, *, demanda_inicial: str, objetivos: str,
                 encerramento: str) -> bool:
    """Grava uma ficha nova se o texto mudou. Devolve se gravou.

    Sem ficha anterior, tudo em branco não vira linha: abrir a tela e salvar
    sem escrever não deixa registro clínico vazio para trás.
    """
    novo = (demanda_inicial.strip(), objetivos.strip(), encerramento.strip())
    ficha = ficha_vigente(psicologo, paciente)
    atual = (ficha.demanda_inicial, ficha.objetivos, ficha.encerramento) if ficha else ('', '', '')
    if novo == atual:
        return False
    FichaClinica.todos.create(
        psicologo=psicologo, paciente=paciente,
        demanda_inicial=novo[0], objetivos=novo[1], encerramento=novo[2])
    return True
