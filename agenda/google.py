"""Cliente do Google Agenda — a fronteira com o mundo de fora.

**P31: nós somos donos do calendário, não convidados.** Uma conta Google nossa
(P32) cria um calendário por psicólogo (P33) e o compartilha com ele como
`reader` (P34). Ele nunca nos autoriza nada — é o contrário, nós damos acesso a
ele. É isso que elimina a verificação de app do Google do caminho crítico, e com
ela as complicações G1 a G7.

Nenhum model, view ou serviço conhece `googleapiclient`: só este arquivo. A
razão não é estética — é a G22 e o precedente da Nuvem Fiscal, que morreu com 90
dias de aviso. Trocar de fornecedor de calendário, ou parar de usar API e passar
a gerar `.ics`, precisa ser mudança de configuração, não refactor.

O cliente falso é o padrão em desenvolvimento e teste: a suíte **nunca** fala
com o Google.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod

from django.conf import settings

registro = logging.getLogger(__name__)

# Escopo mínimo para criar calendário e gerenciar quem enxerga. Não pedimos
# leitura da agenda pessoal de ninguém — ver P31.
ESCOPOS = ['https://www.googleapis.com/auth/calendar']

PAPEL_LEITOR = 'reader'
PAPEL_DONO = 'owner'


class ErroDoGoogleAgenda(Exception):
    """O Google recusou ou não respondeu. Quem chama decide se é fatal."""


class ClienteDeAgenda(ABC):
    """O contrato. Quem consome fala só com estes métodos."""

    @abstractmethod
    def criar_calendario(self, nome: str, fuso: str) -> str:
        """Cria um calendário e devolve o id dele."""

    @abstractmethod
    def compartilhar(self, calendario_id: str, email: str, papel: str) -> None:
        """Dá acesso a um e-mail.

        Atenção: isto **não** insere o calendário na lista do usuário — a API
        exige `CalendarList.insert()` com o token dele, que por desenho não
        temos. O Google manda um convite por e-mail e ele clica uma vez. Ver
        G21.
        """

    @abstractmethod
    def apagar_calendario(self, calendario_id: str) -> None:
        """Remove o calendário. Irreversível."""

    @abstractmethod
    def criar_evento(self, calendario_id: str, evento: dict) -> str:
        """Cria um evento e devolve o id dele."""

    @abstractmethod
    def atualizar_evento(self, calendario_id: str, evento_id: str, evento: dict) -> None:
        """Reescreve um evento existente."""

    @abstractmethod
    def apagar_evento(self, calendario_id: str, evento_id: str) -> None:
        """Remove um evento. Ausente é sucesso: o fim desejado já vale."""

    @abstractmethod
    def transferir_posse(self, calendario_id: str, email: str) -> None:
        """Passa a posse do calendário para o e-mail (GCAL-04, P35)."""

    @abstractmethod
    def verificar_credencial(self) -> str:
        """Confirma que a credencial ainda vale. Devolve a conta autenticada.

        Existe por causa da G22: na P31 há **uma** identidade Google dona de
        todos os calendários. Se o token dela cair, a agenda de toda a base
        para no mesmo minuto — não a de um cliente. Com OAuth por psicólogo o
        dano era isolado; aqui é correlacionado, e por isso precisa de vigia.
        """


class ClienteFalso(ClienteDeAgenda):
    """Implementação de desenvolvimento e teste.

    Guarda o que foi pedido para o teste poder afirmar sobre isso, sem rede e
    sem credencial.
    """

    def __init__(self):
        self.calendarios: dict[str, dict] = {}
        self.compartilhamentos: list[tuple[str, str, str]] = []
        self.eventos: dict[str, dict] = {}
        self._proximo = 0
        self._proximo_evento = 0

    def criar_calendario(self, nome: str, fuso: str) -> str:
        self._proximo += 1
        calendario_id = f'falso-{self._proximo}@group.calendar.google.com'
        self.calendarios[calendario_id] = {'nome': nome, 'fuso': fuso}
        return calendario_id

    def compartilhar(self, calendario_id: str, email: str, papel: str) -> None:
        if calendario_id not in self.calendarios:
            raise ErroDoGoogleAgenda(f'Calendário inexistente: {calendario_id}')
        self.compartilhamentos.append((calendario_id, email, papel))

    def apagar_calendario(self, calendario_id: str) -> None:
        self.calendarios.pop(calendario_id, None)

    def criar_evento(self, calendario_id: str, evento: dict) -> str:
        if calendario_id not in self.calendarios:
            raise ErroDoGoogleAgenda(f'Calendário inexistente: {calendario_id}')
        self._proximo_evento += 1
        evento_id = f'evento-{self._proximo_evento}'
        self.eventos[evento_id] = {'calendario': calendario_id, **evento}
        return evento_id

    def atualizar_evento(self, calendario_id, evento_id, evento) -> None:
        if evento_id not in self.eventos:
            raise ErroDoGoogleAgenda(f'Evento inexistente: {evento_id}')
        self.eventos[evento_id] = {'calendario': calendario_id, **evento}

    def apagar_evento(self, calendario_id: str, evento_id: str) -> None:
        self.eventos.pop(evento_id, None)

    def transferir_posse(self, calendario_id: str, email: str) -> None:
        self.compartilhar(calendario_id, email, PAPEL_DONO)

    def verificar_credencial(self) -> str:
        return 'cliente-falso'


class ClienteGoogle(ClienteDeAgenda):
    """Implementação real, sobre a Calendar API v3.

    Autentica com o `refresh_token` da **nossa** conta (P32) — um só, sob nosso
    controle. Isso é a G22 em forma concreta: se este token cair, a agenda de
    toda a base para junto, não a de um cliente. Monitorar a validade dele não é
    zelo, é requisito.
    """

    def __init__(self, client_id: str, client_secret: str, refresh_token: str):
        if not all([client_id, client_secret, refresh_token]):
            raise ErroDoGoogleAgenda(
                'Credenciais do Google incompletas. Defina GOOGLE_CLIENT_ID, '
                'GOOGLE_CLIENT_SECRET e GOOGLE_REFRESH_TOKEN.'
            )
        self._client_id = client_id
        self._client_secret = client_secret
        self._refresh_token = refresh_token
        self.__servico = None

    @property
    def _servico(self):
        # Importado aqui de propósito: quem roda com o cliente falso — toda a
        # suíte e todo desenvolvimento — não precisa da biblioteca instalada.
        if self.__servico is None:
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build

            credenciais = Credentials(
                token=None,
                refresh_token=self._refresh_token,
                client_id=self._client_id,
                client_secret=self._client_secret,
                token_uri='https://oauth2.googleapis.com/token',
                scopes=ESCOPOS,
            )
            self.__servico = build(
                'calendar', 'v3', credentials=credenciais, cache_discovery=False,
            )
        return self.__servico

    def criar_calendario(self, nome: str, fuso: str) -> str:
        try:
            criado = self._servico.calendars().insert(
                body={'summary': nome, 'timeZone': fuso}
            ).execute()
        except Exception as erro:  # a biblioteca levanta vários tipos
            raise ErroDoGoogleAgenda(f'Falha ao criar calendário: {erro}') from erro
        return criado['id']

    def compartilhar(self, calendario_id: str, email: str, papel: str) -> None:
        try:
            self._servico.acl().insert(
                calendarId=calendario_id,
                body={'role': papel, 'scope': {'type': 'user', 'value': email}},
                sendNotifications=True,
            ).execute()
        except Exception as erro:
            raise ErroDoGoogleAgenda(f'Falha ao compartilhar: {erro}') from erro

    def apagar_calendario(self, calendario_id: str) -> None:
        try:
            self._servico.calendars().delete(calendarId=calendario_id).execute()
        except Exception as erro:
            raise ErroDoGoogleAgenda(f'Falha ao apagar calendário: {erro}') from erro

    def criar_evento(self, calendario_id: str, evento: dict) -> str:
        try:
            criado = self._servico.events().insert(
                calendarId=calendario_id, body=evento).execute()
        except Exception as erro:
            raise ErroDoGoogleAgenda(f'Falha ao criar evento: {erro}') from erro
        return criado['id']

    def atualizar_evento(self, calendario_id, evento_id, evento) -> None:
        try:
            self._servico.events().update(
                calendarId=calendario_id, eventId=evento_id, body=evento).execute()
        except Exception as erro:
            raise ErroDoGoogleAgenda(f'Falha ao atualizar evento: {erro}') from erro

    def apagar_evento(self, calendario_id: str, evento_id: str) -> None:
        try:
            self._servico.events().delete(
                calendarId=calendario_id, eventId=evento_id).execute()
        except Exception as erro:
            # 410/404 significam que já não está lá — o fim desejado já vale.
            if any(c in str(erro) for c in ('410', '404')):
                registro.info('Evento %s já não existia no Google.', evento_id)
                return
            raise ErroDoGoogleAgenda(f'Falha ao apagar evento: {erro}') from erro

    def transferir_posse(self, calendario_id: str, email: str) -> None:
        self.compartilhar(calendario_id, email, PAPEL_DONO)

    def verificar_credencial(self) -> str:
        """Força uma renovação de token e uma chamada barata.

        `calendarList().get('primary')` é o menor pedido que só passa se o
        `refresh_token` ainda for válido — que é exatamente o que queremos
        saber antes de o cliente descobrir sozinho.
        """
        try:
            resposta = self._servico.calendarList().get(calendarId='primary').execute()
        except Exception as erro:
            raise ErroDoGoogleAgenda(f'Credencial inválida ou expirada: {erro}') from erro
        return resposta.get('id', 'desconhecida')


_falso_compartilhado = None


def obter_cliente() -> ClienteDeAgenda:
    """Escolhe a implementação. Falso é o padrão — o real precisa ser ligado.

    Padrão seguro na direção certa: esquecer de configurar não faz o sistema
    escrever na conta Google de produção; faz ele não escrever em lugar nenhum.
    """
    global _falso_compartilhado

    if not getattr(settings, 'GOOGLE_AGENDA_ATIVO', False):
        if _falso_compartilhado is None:
            _falso_compartilhado = ClienteFalso()
        return _falso_compartilhado

    return ClienteGoogle(
        client_id=settings.GOOGLE_CLIENT_ID,
        client_secret=settings.GOOGLE_CLIENT_SECRET,
        refresh_token=settings.GOOGLE_REFRESH_TOKEN,
    )
