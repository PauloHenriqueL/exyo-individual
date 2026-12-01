"""E-mail de confirmação de consulta — CAL-03 e CAL-04.

P30 decidiu: vai para **paciente e psicólogo**, ligado por padrão. É o primeiro
envio do produto para fora da base de usuários, e é isso que torna o assunto
infraestrutura de entrega e não `send_mail()` (G20).

Três regras que parecem detalhe e não são:

- **`reply-to` é o psicólogo.** O paciente que responder "preciso remarcar" não
  pode cair numa caixa que o psicólogo nunca lê.
- **Paciente menor de 18 recebe pelo responsável legal.** Mandar a agenda
  clínica para o e-mail de um adolescente, tendo responsável cadastrado, é
  errado por vários motivos ao mesmo tempo.
- **`Paciente.email` é opcional.** "Ligado por padrão" precisa degradar em
  silêncio quando não há endereço, nunca estourar no meio do agendamento.

O anexo é `.ics`, não link: só ele propaga remarcação e cancelamento para a
agenda do paciente. Ver `calendarios.py`.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.core.mail import EmailMessage
from django.utils import timezone

from .calendarios import ics_da_sessao, ics_de_varias, link_do_google

registro = logging.getLogger(__name__)


def destinatarios_do_paciente(paciente) -> list[str]:
    """Para quem escrever sobre este paciente.

    Menor de idade com responsável cadastrado: o responsável, e só ele. Sem
    responsável com e-mail, cai no e-mail do próprio paciente — é melhor avisar
    alguém do que ninguém.
    """
    if paciente.e_menor_de_idade:
        dos_responsaveis = [
            r.email for r in paciente.responsaveis.all() if r.email
        ]
        if dos_responsaveis:
            return dos_responsaveis
    return [paciente.email] if paciente.email else []


def destinatarios_do_caso(caso) -> list[str]:
    """Todos os participantes do atendimento, sem repetir endereço."""
    enderecos = []
    for paciente in caso.pacientes:
        for email in destinatarios_do_paciente(paciente):
            if email not in enderecos:
                enderecos.append(email)
    return enderecos


def _assunto(sessao) -> str:
    quando = timezone.localtime(sessao.inicio)
    return f'Consulta {quando:%d/%m} às {quando:%H:%M}'


def _corpo(sessao, para_o_psicologo: bool) -> str:
    quando = timezone.localtime(sessao.inicio)
    quem = (
        sessao.caso.nome_de_tratamento if para_o_psicologo
        else sessao.psicologo.nome_completo
    )
    rotulo = 'Paciente' if para_o_psicologo else 'Profissional'
    return '\n'.join([
        f'{rotulo}: {quem}',
        f'Data: {quando:%d/%m/%Y}',
        f'Horário: {quando:%H:%M}',
        f'Modalidade: {sessao.get_modalidade_display()}',
        '',
        'Para adicionar ao Google Agenda:',
        link_do_google(sessao, titulo=_assunto(sessao)),
        '',
        'O arquivo em anexo funciona no Google, Apple e Outlook. Se a consulta '
        'for remarcada, ele é atualizado automaticamente.',
    ])


def _enviar(assunto, corpo, para, responder_para, anexo=None, nome_anexo=None):
    if not para:
        return False
    mensagem = EmailMessage(
        subject=assunto, body=corpo,
        from_email=settings.DEFAULT_FROM_EMAIL, to=para,
        reply_to=[responder_para] if responder_para else None,
    )
    if anexo:
        mensagem.attach(nome_anexo, anexo, 'text/calendar; charset=utf-8')
    try:
        mensagem.send(fail_silently=False)
    except Exception as erro:
        # Falha de SMTP não pode desfazer o agendamento: a consulta existe,
        # o aviso é que não chegou.
        registro.warning('Falha ao enviar e-mail para %s: %s', para, erro)
        return False
    return True


def enviar_confirmacao(sessao, cancelada: bool = False) -> dict:
    """Avisa paciente e psicólogo. Devolve quem recebeu.

    Nunca levanta: quem chama está no meio de salvar uma sessão.
    """
    sequencia = sessao.ics_sequencia
    arquivo = ics_da_sessao(
        sessao, titulo=_assunto(sessao),
        cancelado=cancelada, sequencia=sequencia,
    ).encode('utf-8')

    assunto = _assunto(sessao)
    if cancelada:
        assunto = f'Cancelada — {assunto}'

    entregue = {
        'paciente': _enviar(
            assunto, _corpo(sessao, para_o_psicologo=False),
            destinatarios_do_caso(sessao.caso),
            responder_para=sessao.psicologo.email,
            anexo=arquivo, nome_anexo='consulta.ics',
        ),
        'psicologo': _enviar(
            assunto, _corpo(sessao, para_o_psicologo=True),
            [sessao.psicologo.email], responder_para=None,
            anexo=arquivo, nome_anexo='consulta.ics',
        ),
    }

    # A sequência sobe a cada aviso enviado, não a cada save: é ela que faz o
    # próximo `.ics` substituir este na agenda do paciente.
    type(sessao).todos.filter(pk=sessao.pk).update(ics_sequencia=sequencia + 1)
    return entregue


def enviar_agenda_do_mes(caso, sessoes) -> bool:
    """Um e-mail com o mês inteiro — CAL-04.

    Quatro e-mails por paciente por mês é marcação de spam garantida, e a
    reputação do domínio remetente é compartilhada entre **todos** os
    psicólogos (G18). Um arquivo com todas as sessões resolve igual.
    """
    sessoes = list(sessoes)
    if not sessoes:
        return False

    primeira = timezone.localtime(sessoes[0].inicio)
    psicologo = sessoes[0].psicologo
    arquivo = ics_de_varias(
        sessoes, titulo_de=lambda s: _assunto(s)).encode('utf-8')

    linhas = [f'Suas consultas de {primeira:%m/%Y} com {psicologo.nome_completo}:', '']
    for sessao in sessoes:
        quando = timezone.localtime(sessao.inicio)
        linhas.append(f'  {quando:%d/%m} ({quando:%A}) às {quando:%H:%M}')
    linhas += [
        '',
        'O arquivo em anexo adiciona todas de uma vez no seu calendário.',
    ]

    return _enviar(
        f'Suas consultas de {primeira:%m/%Y}', '\n'.join(linhas),
        destinatarios_do_caso(caso),
        responder_para=psicologo.email,
        anexo=arquivo, nome_anexo='consultas.ics',
    )
