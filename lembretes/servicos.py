"""O motor dos lembretes: apura o que está na hora e envia pelo adaptador.

Quem chama é o cron (por HTTP ou pelo comando) e o webhook da Meta — nunca a
requisição de um psicólogo. As duas rotas chegam anônimas, sob o papel da web,
que enxerga a tabela de login e nenhuma de domínio. Por isso a lista de
psicólogos sai primeiro, e cada um é processado dentro de
`core.db.no_escopo_de`: o banco só devolve as linhas daquele dono.

Nada clínico sai em mensagem nenhuma: primeiro nome, nome do psicólogo, data e
hora. O que passa pela Meta é só o que quem recebe já sabe.
"""

import hashlib
import logging
from collections import namedtuple
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from agenda.models import Sessao
from core import db
from financeiro.models import ContaAReceber
from pacientes.models import Paciente

from . import meta
from .models import LembreteEnviado

Psicologo = get_user_model()

registro = logging.getLogger(__name__)

# O que o cron dispara → o nome do modelo aprovado na Meta. O nome é a chave
# lá: mudar aqui sem mudar lá faz a Meta recusar o envio (erro 132001).
MODELOS = {
    'agenda_do_dia': 'resumo_da_agenda',
    'pendencias_da_semana': 'pendencias_da_semana',
    'lembrete_compromisso': 'lembrete_compromisso',
    'aviso_pagamento': 'aviso_pagamento',
}

# Quanto tempo depois do momento do lembrete ele ainda sai, se o cron (a cada
# ~15 min) não o pegou na hora. Passado disso, não sai: sessão marcada em cima
# da hora não recebe lembrete retroativo.
MARGEM_DO_LEMBRETE = timedelta(hours=1)

# A maior antecedência que o cadastro do paciente aceita (168 h).
ANTECEDENCIA_MAXIMA = timedelta(days=7)

# Marcador fixo no log, para achar a falha do cron sem depender do texto do erro.
FALHA_DO_CRON = 'LEMBRETES_CRON_FALHOU'

AGRADECE = 'Agradecemos sua confirmação!'
REMARCAR = ('Obrigado por nos informar, seu/sua psicólogo(a) irá entrar em '
            'contato com você para uma possível remarcação.')

Lembrete = namedtuple('Lembrete', 'tipo assunto telefone variaveis')
Resposta = namedtuple('Resposta', 'context_id de confirmou')


# ── O disparo ───────────────────────────────────────────────────────────────

def disparar(agora=None) -> dict:
    """Envia o que está na hora para cada psicólogo com os lembretes ligados.

    Devolve quantos saíram de cada tipo e os erros. A falha na conta de um
    psicólogo é registrada e não interrompe os demais nem desfaz o registro
    do que já saiu para eles — é o registro que impede o envio repetido.
    """
    agora = agora or timezone.now()
    resultado = {tipo: 0 for tipo in MODELOS} | {'erros': []}
    # Antes de entrar no escopo de alguém: lá dentro o banco só mostra a
    # linha do próprio psicólogo.
    psicologos = list(Psicologo.objects.filter(whatsapp_ligado=True))
    for psicologo in psicologos:
        try:
            with db.no_escopo_de(psicologo.pk):
                enviados = _disparar_do(psicologo, agora)
        except Exception as erro:  # a borda do cron: um erro não derruba a fila
            registro.exception('%s psicologo=%s', FALHA_DO_CRON, psicologo.pk)
            resultado['erros'].append(
                f'psicólogo {psicologo.pk}: {type(erro).__name__}: {erro}')
        else:
            for tipo in enviados:
                resultado[tipo] += 1
    return resultado


def _disparar_do(psicologo, agora) -> list[str]:
    # Tudo é apurado antes do primeiro envio. Se a apuração quebrar, nada
    # saiu — e não sobra mensagem entregue sem registro, que o próximo
    # disparo repetiria.
    na_hora = [
        *_agenda_da_manha(psicologo, agora),
        *_pendencias_da_semana(psicologo, agora),
        *_lembretes_de_sessao(psicologo, agora),
        *_avisos_de_pagamento(psicologo, agora),
    ]
    ja_sairam = set(
        LembreteEnviado.objetos.do(psicologo)
        .filter(assunto__in=[lembrete.assunto for lembrete in na_hora])
        .values_list('assunto', flat=True))

    enviados = []
    for lembrete in na_hora:
        if lembrete.assunto in ja_sairam:
            continue
        envio = meta.enviar_modelo(
            lembrete.telefone, MODELOS[lembrete.tipo], lembrete.variaveis)
        if envio.ok:
            _registrar(psicologo, lembrete.assunto, envio.simulado, envio.id_mensagem)
            enviados.append(lembrete.tipo)
    return enviados


def _registrar(psicologo, assunto: str, simulado: bool, wamid: str = '') -> None:
    # `get_or_create`: dois disparos em paralelo não podem quebrar o segundo.
    LembreteEnviado.objetos.do(psicologo).get_or_create(
        assunto=assunto,
        defaults={'psicologo': psicologo, 'simulado': simulado, 'wamid': wamid})


def _primeiro_nome(nome: str) -> str:
    return nome.split()[0]


def _em_frase(itens: list[str]) -> str:
    """"09:00", "09:00 e 10:00", "09:00, 10:00 e 15:00"."""
    if len(itens) <= 1:
        return ''.join(itens)
    return f"{', '.join(itens[:-1])} e {itens[-1]}"


def _pode_receber(paciente) -> bool:
    """Sem consentimento registrado ou sem celular, nada sai para o paciente."""
    return bool(paciente.whatsapp_consentimento_em and paciente.celular)


def _agenda_da_manha(psicologo, agora):
    """As sessões de hoje, uma vez por dia, a partir do horário escolhido.

    Só a contagem e os horários, sem nome de paciente. Dia vazio não vira
    mensagem.
    """
    local = timezone.localtime(agora)
    if not psicologo.whatsapp_agenda_manha or local.time() < psicologo.whatsapp_agenda_manha_hora:
        return
    comeco = local.replace(hour=0, minute=0, second=0, microsecond=0)
    inicios = (Sessao.objetos.do(psicologo).ativas()
               .filter(inicio__gte=comeco, inicio__lt=comeco + timedelta(days=1))
               .order_by('inicio').values_list('inicio', flat=True))
    horarios = [timezone.localtime(inicio).strftime('%H:%M') for inicio in inicios]
    if not horarios:
        return
    total = '1 sessão' if len(horarios) == 1 else f'{len(horarios)} sessões'
    yield Lembrete(
        'agenda_do_dia', f'agenda_do_dia:{local.date().isoformat()}', psicologo.telefone,
        [_primeiro_nome(str(psicologo)), total, _em_frase(horarios)])


def _pendencias_da_semana(psicologo, agora):
    """Sessões sem frequência pontuada e contas vencidas, uma vez por semana,
    no dia e horário escolhidos. Semana limpa não vira mensagem."""
    local = timezone.localtime(agora)
    if (not psicologo.whatsapp_pendencias_semana
            or local.weekday() != psicologo.whatsapp_pendencias_dia
            or local.time() < psicologo.whatsapp_pendencias_hora):
        return
    sem_pontuar = Sessao.objetos.do(psicologo).sem_pontuar(agora).count()
    vencidas = ContaAReceber.objetos.do(psicologo).vencidas(local.date()).count()
    if not sem_pontuar and not vencidas:
        return
    yield Lembrete(
        'pendencias_da_semana', f'pendencias:{local.date().isoformat()}', psicologo.telefone,
        [_primeiro_nome(str(psicologo)), sem_pontuar, vencidas])


def _lembretes_de_sessao(psicologo, agora):
    """O pedido de confirmação, X horas antes, a cada participante que aderiu.

    A sessão é de um atendimento, que pode ter vários participantes: cada um
    tem a sua adesão e a sua antecedência. O assunto leva a sessão, o paciente
    e o horário — sessão remarcada depois do lembrete ganha um novo.
    """
    sessoes = (Sessao.objetos.do(psicologo)
               .filter(status='agendada', inicio__gt=agora,
                       inicio__lte=agora + ANTECEDENCIA_MAXIMA)
               .com_caso())
    for sessao in sessoes:
        local = timezone.localtime(sessao.inicio)
        for paciente in sessao.caso.pacientes:
            if not (paciente.whatsapp_lembrete_sessao and _pode_receber(paciente)):
                continue
            momento = sessao.inicio - timedelta(hours=paciente.whatsapp_antecedencia_horas)
            if not momento <= agora < momento + MARGEM_DO_LEMBRETE:
                continue
            yield Lembrete(
                'lembrete_compromisso',
                f'sessao:{sessao.pk}:{paciente.pk}:{local:%Y%m%d%H%M}',
                paciente.celular,
                [_primeiro_nome(paciente.nome_de_tratamento), psicologo.nome_completo,
                 f'{local:%d/%m}', f'{local:%H:%M}',
                 'online' if sessao.modalidade == 'online' else 'presencialmente'])


def _avisos_de_pagamento(psicologo, agora):
    """No dia do vencimento de uma conta em aberto, a cada participante que
    aderiu. Conta quitada antes do disparo não avisa ninguém."""
    dia = timezone.localtime(agora).date()
    contas = ContaAReceber.objetos.do(psicologo).abertas().filter(vencimento=dia).com_caso()
    for conta in contas:
        for paciente in conta.caso.pacientes:
            if not (paciente.whatsapp_aviso_pagamento and _pode_receber(paciente)):
                continue
            yield Lembrete(
                'aviso_pagamento', f'pagamento:{conta.pk}:{paciente.pk}', paciente.celular,
                [_primeiro_nome(paciente.nome_de_tratamento), psicologo.nome_completo,
                 f'{dia:%d/%m}'])


# ── A resposta do paciente ──────────────────────────────────────────────────
#
# O paciente toca em Sim ou Não no lembrete. A Meta chama o webhook com o id
# da mensagem respondida (`context.id`), que é o `wamid` guardado no envio. O
# id é único no mundo: só um psicólogo tem aquele lembrete, e é procurando de
# um em um, cada qual no seu escopo, que se chega ao dono.
#
# A resposta **não altera sessão, presença nem cobrança**: avisa o psicólogo,
# se ele quis, e agradece ao paciente. Quem pontua a frequência é o psicólogo.

def processar_webhook(carga: dict) -> dict:
    """Trata cada Sim/Não que a Meta mandou. A Meta reenvia o que não recebe
    200, e por isso cada resposta é tratada uma vez só."""
    respostas = list(_respostas_de(carga))
    resultado = {'confirmou': 0, 'nao_vem': 0, 'ignoradas': 0}
    if not respostas:
        return resultado
    # Só quem está com os lembretes ligados: com o interruptor-mestre
    # desligado nada sai, e a resposta fica sem tratamento.
    for psicologo in list(Psicologo.objects.filter(whatsapp_ligado=True)):
        if not respostas:
            break
        with db.no_escopo_de(psicologo.pk):
            respostas = [r for r in respostas if not _responder(psicologo, r, resultado)]
    resultado['ignoradas'] = len(respostas)
    return resultado


def _respostas_de(carga: dict):
    for entrada in carga.get('entry') or []:
        for mudanca in entrada.get('changes') or []:
            valor = mudanca.get('value') or {}
            numero = (valor.get('metadata') or {}).get('phone_number_id', '')
            # O app da Meta pode servir a mais de um número; só o nosso interessa.
            if settings.WHATSAPP_PHONE_NUMBER_ID and numero != settings.WHATSAPP_PHONE_NUMBER_ID:
                continue
            for mensagem in valor.get('messages') or []:
                resposta = _ler(mensagem)
                if resposta:
                    yield resposta


def _ler(mensagem: dict) -> Resposta | None:
    """A resposta de botão. `None` para o resto: texto solto, mídia, status."""
    if mensagem.get('type') == 'button':
        rotulo = (mensagem.get('button') or {}).get('text', '')
    elif mensagem.get('type') == 'interactive':
        rotulo = ((mensagem.get('interactive') or {}).get('button_reply') or {}).get('title', '')
    else:
        return None
    context_id = (mensagem.get('context') or {}).get('id', '')
    rotulo = rotulo.strip().lower()
    if not context_id or not rotulo.startswith(('sim', 'n')):  # "não" ou "nao"
        return None
    return Resposta(context_id, mensagem.get('from', ''), rotulo.startswith('sim'))


def _responder(psicologo, resposta: Resposta, resultado: dict) -> bool:
    """Trata a resposta se o lembrete for deste psicólogo. Diz se era."""
    lembrete = (LembreteEnviado.objetos.do(psicologo)
                .filter(wamid=resposta.context_id, assunto__startswith='sessao:').first())
    if lembrete is None:
        return False
    chave = f'resposta:{hashlib.sha1(resposta.context_id.encode()).hexdigest()[:24]}'
    if LembreteEnviado.objetos.do(psicologo).filter(assunto=chave).exists():
        return True  # a Meta reenviou; já foi respondido

    _, _, paciente_id, carimbo = lembrete.assunto.split(':')
    paciente = Paciente.objetos.do(psicologo).filter(pk=paciente_id).first()
    if paciente is None:
        return True
    if not meta.mesmo_numero(resposta.de, paciente.celular):
        # O id da mensagem é o que identifica a resposta; isto é só diagnóstico,
        # e tolera o nono dígito para não alarmar por grafia.
        registro.warning('Resposta de um número diferente do celular do paciente %s.',
                         paciente.pk)

    tipo, modelo, texto = (('confirmou', 'paciente_confirmou', AGRADECE) if resposta.confirmou
                           else ('nao_vem', 'paciente_nao_vem', REMARCAR))
    if psicologo.whatsapp_confirmacoes:
        meta.enviar_modelo(psicologo.telefone, modelo, [
            _primeiro_nome(paciente.nome_de_tratamento), f'{carimbo[8:10]}:{carimbo[10:12]}'])
    if _pode_receber(paciente):
        meta.enviar_texto(paciente.celular, texto)
    _registrar(psicologo, chave, settings.WHATSAPP_SIMULADO)
    resultado[tipo] += 1
    return True
