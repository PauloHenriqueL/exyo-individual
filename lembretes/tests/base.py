"""O que os testes dos lembretes têm em comum. Nenhum fala com a Meta."""

from contextlib import contextmanager
from datetime import date, datetime, time
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.utils import timezone

from agenda.models import Sessao
from lembretes import meta
from pacientes.models import Paciente

Psicologo = get_user_model()

# Uma quarta-feira qualquer: os testes de janela passam o "agora" ao motor.
DIA = date(2026, 12, 2)


def momento(dia, hora, minuto=0):
    return timezone.make_aware(datetime.combine(dia, time(hora, minuto)))


def criar_psicologo(nome='Ana Souza', **extras):
    # Os avisos nascem ligados na conta; aqui cada teste liga só o que exercita.
    dados = {'telefone': '(31) 98888-7777', 'whatsapp_ligado': True,
             'whatsapp_confirmacoes': False, 'whatsapp_agenda_manha': False,
             'whatsapp_pendencias_semana': False, **extras}
    return Psicologo.objects.create_user(
        email=f'{nome.split()[0].lower()}@exemplo.com', password='x',
        nome_completo=nome, **dados)


def criar_paciente(psicologo, nome='João Silva', *, celular='(31) 99999-0000',
                   consentiu=True, lembrete=False, aviso=False, antecedencia=24, **extras):
    return Paciente.todos.create(
        psicologo=psicologo, nome_completo=nome, celular=celular,
        whatsapp_consentimento_em=DIA if consentiu else None,
        whatsapp_lembrete_sessao=lembrete, whatsapp_aviso_pagamento=aviso,
        whatsapp_antecedencia_horas=antecedencia, **extras)


def criar_sessao(caso, inicio, **extras):
    return Sessao.todos.create(
        psicologo=caso.psicologo, caso=caso, inicio=inicio,
        valor=Decimal('200.00'), **extras)


class Carteiro:
    """Fica no lugar do adaptador e guarda o que seria entregue."""

    def __init__(self, ok=True):
        self.ok = ok
        self.modelos = []
        self.textos = []

    def enviar_modelo(self, telefone, modelo, variaveis):
        self.modelos.append((telefone, modelo, [str(v) for v in variaveis]))
        return meta.Envio(ok=self.ok, simulado=False,
                          id_mensagem=f'wamid.teste-{len(self.modelos)}')

    def enviar_texto(self, telefone, texto):
        self.textos.append((telefone, texto))
        return meta.Envio(ok=self.ok, simulado=False)


@contextmanager
def carteiro(ok=True):
    entregador = Carteiro(ok)
    with mock.patch.object(meta, 'enviar_modelo', entregador.enviar_modelo), \
            mock.patch.object(meta, 'enviar_texto', entregador.enviar_texto):
        yield entregador


@contextmanager
def sem_rede():
    """Qualquer tentativa de abrir conexão vira falha do teste."""
    proibido = AssertionError('a suíte tentou abrir uma conexão de rede')
    with mock.patch('urllib.request.urlopen', side_effect=proibido) as urlopen, \
            mock.patch('socket.create_connection', side_effect=proibido) as criar, \
            mock.patch('socket.socket.connect', side_effect=proibido) as conectar:
        yield urlopen, criar, conectar
