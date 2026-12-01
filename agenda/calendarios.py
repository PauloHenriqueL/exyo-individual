"""Link do Google e arquivo `.ics` — a trilha sem OAuth (P29).

Serve a agenda do **paciente**, que nenhuma integração OAuth alcança: ele não
tem conta no sistema e nunca vai autorizar nada. Por isso esta trilha existe
separada da P31, e sobrevive a ela.

Tudo aqui é função pura: entra uma sessão, sai texto. Sem rede, sem model
salvo, sem efeito colateral — o que torna o teste barato e o uso livre (view,
e-mail, comando).

**Fuso, os dois jeitos certos.** O link do Google recebe hora local mais `ctz`,
que é o formato que ele entende e o que evita erro na virada do horário de
verão. O `.ics` vai em **UTC com sufixo `Z`**: assim não precisa de bloco
`VTIMEZONE`, e some a classe inteira de defeito da G17 — arquivo sem
`VTIMEZONE` correto faz 15h de São Paulo virar 15h UTC na agenda do paciente,
e falha calada, porque ninguém reclama, a pessoa só não aparece.
"""

from __future__ import annotations

from datetime import timezone as fuso
from urllib.parse import urlencode

from django.utils import timezone

BASE_GOOGLE = 'https://calendar.google.com/calendar/r/eventedit'

# Quebra de linha do iCalendar é CRLF por norma (RFC 5545). O "novo Outlook"
# passou a recusar arquivo que usa só LF.
CRLF = '\r\n'


def _utc(momento) -> str:
    # `django.utils.timezone.utc` saiu no Django 5; o UTC canônico agora vem da
    # biblioteca padrão.
    return momento.astimezone(fuso.utc).strftime('%Y%m%dT%H%M%SZ')


def _local(momento) -> str:
    return timezone.localtime(momento).strftime('%Y%m%dT%H%M%S')


def link_do_google(sessao, titulo: str, detalhes: str = '') -> str:
    """URL que abre o Google Agenda com o evento já preenchido.

    Sem o segmento `u/0`: ele fixa a **primeira** conta Google do navegador, e
    quem tem conta pessoal e corporativa recebe o evento na errada ou toma erro
    de permissão (G19). Sem ele o Google resolve a conta ativa sozinho.
    """
    parametros = {
        'text': titulo,
        'dates': f'{_local(sessao.inicio)}/{_local(sessao.fim)}',
        'ctz': timezone.get_current_timezone_name(),
        'location': sessao.get_modalidade_display(),
    }
    if detalhes:
        parametros['details'] = detalhes
    return f'{BASE_GOOGLE}?{urlencode(parametros)}'


def _escapar(texto: str) -> str:
    """RFC 5545: vírgula, ponto-e-vírgula, barra e quebra são especiais."""
    return (
        str(texto)
        .replace('\\', '\\\\')
        .replace(';', '\\;')
        .replace(',', '\\,')
        .replace('\n', '\\n')
    )


def _dobrar(linha: str) -> list[str]:
    """Linha de iCalendar tem limite de 75 octetos; o resto continua com espaço."""
    bruto = linha.encode('utf-8')
    if len(bruto) <= 75:
        return [linha]

    partes, atual = [], b''
    for caractere in linha:
        codificado = caractere.encode('utf-8')
        limite = 75 if not partes else 74  # continuação gasta um octeto no espaço
        if len(atual) + len(codificado) > limite:
            partes.append(atual.decode('utf-8'))
            atual = b''
        atual += codificado
    if atual:
        partes.append(atual.decode('utf-8'))
    return [partes[0]] + [' ' + p for p in partes[1:]]


def uid_da_sessao(sessao) -> str:
    """Estável por sessão: é o que faz o segundo `.ics` **atualizar** em vez de
    duplicar. Sem UID estável, remarcar cria um evento novo e o antigo fica na
    agenda do paciente para sempre."""
    return f'sessao-{sessao.pk}@hamilton.allos.com.br'


def ics_da_sessao(
    sessao, titulo: str, detalhes: str = '', cancelado: bool = False,
    sequencia: int = 0,
) -> str:
    """Arquivo iCalendar de uma sessão.

    `METHOD:CANCEL` com o mesmo `UID` remove o evento da agenda do paciente;
    `METHOD:REQUEST` com `SEQUENCE` maior atualiza o que já está lá. É a única
    forma de remarcação e cancelamento chegarem até ele — o link do Google cria
    uma cópia solta que nunca mais recebe notícia nossa.
    """
    agora = _utc(timezone.now())
    linhas = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//Allos//Hamilton//PT-BR',
        'CALSCALE:GREGORIAN',
        f'METHOD:{"CANCEL" if cancelado else "REQUEST"}',
        'BEGIN:VEVENT',
        f'UID:{uid_da_sessao(sessao)}',
        f'SEQUENCE:{sequencia}',
        f'DTSTAMP:{agora}',
        f'DTSTART:{_utc(sessao.inicio)}',
        f'DTEND:{_utc(sessao.fim)}',
        f'SUMMARY:{_escapar(titulo)}',
        f'LOCATION:{_escapar(sessao.get_modalidade_display())}',
        f'STATUS:{"CANCELLED" if cancelado else "CONFIRMED"}',
    ]
    if detalhes:
        linhas.append(f'DESCRIPTION:{_escapar(detalhes)}')
    linhas += ['END:VEVENT', 'END:VCALENDAR']

    dobradas = []
    for linha in linhas:
        dobradas.extend(_dobrar(linha))
    return CRLF.join(dobradas) + CRLF


def ics_de_varias(sessoes, titulo_de, detalhes: str = '') -> str:
    """Um arquivo com várias sessões — o e-mail mensal da CAL-04.

    Um `.ics` com todas as sessões do mês evita quatro e-mails por paciente por
    mês, que é marcação de spam garantida, e a reputação do domínio remetente é
    **compartilhada entre todos os psicólogos** (G18).
    """
    agora = _utc(timezone.now())
    linhas = [
        'BEGIN:VCALENDAR', 'VERSION:2.0',
        'PRODID:-//Allos//Hamilton//PT-BR', 'CALSCALE:GREGORIAN',
        'METHOD:REQUEST',
    ]
    for sessao in sessoes:
        linhas += [
            'BEGIN:VEVENT',
            f'UID:{uid_da_sessao(sessao)}',
            # A sequência é por sessão, não fixa: um arquivo com SEQUENCE
            # menor do que o já entregue é descartado em silêncio pelo cliente
            # de calendário, e o paciente fica com o horário velho.
            f'SEQUENCE:{sessao.ics_sequencia}',
            f'DTSTAMP:{agora}',
            f'DTSTART:{_utc(sessao.inicio)}',
            f'DTEND:{_utc(sessao.fim)}',
            f'SUMMARY:{_escapar(titulo_de(sessao))}',
            f'LOCATION:{_escapar(sessao.get_modalidade_display())}',
            'STATUS:CONFIRMED',
        ]
        if detalhes:
            linhas.append(f'DESCRIPTION:{_escapar(detalhes)}')
        linhas.append('END:VEVENT')
    linhas.append('END:VCALENDAR')

    dobradas = []
    for linha in linhas:
        dobradas.extend(_dobrar(linha))
    return CRLF.join(dobradas) + CRLF
