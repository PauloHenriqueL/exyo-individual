"""Regras da agenda: montagem da grade e detecção de conflito.

A view orquestra; quem decide é aqui.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

import logging

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from contas.models import HorarioAtendimento
from core.datas import hoje
from pacientes.models import Caso, Desfecho

from django.urls import reverse

from .google import PAPEL_LEITOR, ErroDoGoogleAgenda, obter_cliente
from .grade import geometria, minutos_do_dia, posicionar
from .models import SEMANAS_MATERIALIZADAS, Bloqueio, Recorrencia, Sessao

# Usados quando o psicólogo ainda não cadastrou horário de atendimento.
registro = logging.getLogger(__name__)

DIAS_PADRAO = [0, 1, 2, 3, 4, 5]
HORA_PADRAO_INICIAL = 7
HORA_PADRAO_FINAL = 20


@dataclass
class EventoDaGrade:
    """O que a grade sabe desenhar.

    Existe para que `grade.py` não precise conhecer `Sessao` nem `Bloqueio`:
    ela recebe sempre a mesma forma, com horas locais já resolvidas.
    """

    id: str
    titulo: str
    data: date
    inicio: str          # "09:00" no fuso do consultório
    fim: str
    tipo: str            # sessao | bloqueio | reserva | dia-todo
    cor: str
    url: str = ''
    modalidade: str = ''
    coluna: int = 0
    colunas: int = 1

    @property
    def de_fundo(self) -> bool:
        return self.tipo in ('bloqueio', 'reserva')


COR_POR_TIPO = {
    'bloqueio': 'var(--muted)',
    'reserva': 'var(--secundaria-soft)',
    'sessao': 'var(--primaria-deep)',
}


def _local(momento: datetime) -> datetime:
    return timezone.localtime(momento)


def _hhmm(momento: datetime) -> str:
    return f'{_local(momento):%H:%M}'


def janela_de_atendimento(psicologo) -> dict:
    """Quais dias e horas a grade mostra, a partir de CONT-05.

    Sem horário cadastrado, cai num padrão genérico — melhor que uma grade
    vazia que parece defeito.
    """
    horarios = list(HorarioAtendimento.objetos.do(psicologo))

    if not horarios:
        return {
            'dias': DIAS_PADRAO,
            'hora_inicial': HORA_PADRAO_INICIAL,
            'hora_final': HORA_PADRAO_FINAL,
            'configurada': False,
        }

    return {
        'dias': sorted({h.dia_semana for h in horarios}),
        # Uma hora de folga em cada ponta: sessão encaixada fora da faixa
        # continua visível em vez de sumir da tela.
        'hora_inicial': max(0, min(h.inicio.hour for h in horarios) - 1),
        'hora_final': min(24, max(
            h.fim.hour + (1 if h.fim.minute else 0) for h in horarios) + 1),
        'configurada': True,
    }


def _intervalo_da_semana(segunda: date) -> tuple[datetime, datetime]:
    """A semana civil inteira, de segunda a domingo.

    Carregamos os sete dias mesmo quando o expediente é menor: um evento em dia
    sem atendimento **existe** e precisa aparecer. Filtrar pela configuração
    faria a sessão de sábado sumir da tela sem aviso nenhum.
    """
    fuso = timezone.get_current_timezone()
    comeco = timezone.make_aware(datetime.combine(segunda, time.min), fuso)
    fim = timezone.make_aware(
        datetime.combine(segunda + timedelta(days=6), time.max), fuso)
    return comeco, fim


def eventos_da_semana(psicologo, segunda: date) -> list[EventoDaGrade]:
    comeco, fim = _intervalo_da_semana(segunda)
    eventos: list[EventoDaGrade] = []

    sessoes = Sessao.objetos.do(psicologo).ativas().entre(comeco, fim).com_caso()
    for s in sessoes:
        eventos.append(EventoDaGrade(
            id=f'sessao-{s.pk}',
            titulo=s.caso.rotulo,
            data=_local(s.inicio).date(),
            inicio=_hhmm(s.inicio),
            fim=_hhmm(s.fim),
            tipo='sessao',
            cor=COR_POR_TIPO['sessao'],
            modalidade=s.modalidade,
            url=reverse('editar_sessao', args=[s.pk]),
        ))

    for b in Bloqueio.objetos.do(psicologo).entre(comeco, fim):
        # Férias de duas semanas são um bloqueio só, com início numa semana e
        # fim noutra. Usar `b.inicio.date()` como a data do evento fazia o
        # bloqueio desaparecer de todas as semanas seguintes que ele cobre — a
        # agenda mostrava disponível um período em que o psicólogo não atende.
        # Por isso ele é recortado por dia, dentro da janela visível.
        # `_intervalo_da_semana` devolve `fim` **inclusivo** (domingo 23:59:59),
        # então não se subtrai um dia daqui: fazer isso cortava o domingo e
        # sumia com bloqueio de fim de semana.
        primeiro = max(_local(b.inicio).date(), _local(comeco).date())
        ultimo = min(_local(b.fim).date(), _local(fim).date())
        dia_do_bloqueio = primeiro
        while dia_do_bloqueio <= ultimo:
            eventos.append(EventoDaGrade(
                id=f'bloqueio-{b.pk}-{dia_do_bloqueio:%Y%m%d}',
                titulo=b.titulo,
                data=dia_do_bloqueio,
                # Nos dias do meio o bloqueio cobre o dia inteiro; só o
                # primeiro e o último têm hora própria.
                inicio=_hhmm(b.inicio) if dia_do_bloqueio == _local(b.inicio).date() else '00:00',
                fim=_hhmm(b.fim) if dia_do_bloqueio == _local(b.fim).date() else '23:59',
                tipo='dia-todo' if (
                    b.dia_todo or primeiro != ultimo
                ) else ('bloqueio' if b.tipo == 'almoco' else 'reserva'),
                cor=COR_POR_TIPO['bloqueio' if b.tipo == 'almoco' else 'reserva'],
            ))
            dia_do_bloqueio += timedelta(days=1)

    return eventos


def _ampliar_para_caber(janela: dict, segunda: date,
                        eventos: list[EventoDaGrade]) -> dict:
    """Estica a janela até caber tudo que existe na semana.

    Sem isto, um encaixe às 7h com expediente começando às 10h ganha posição
    negativa e é desenhado por cima do cabeçalho; e uma sessão de sábado, num
    consultório que atende de segunda a sexta, simplesmente não é desenhada.
    A configuração define o *padrão* da grade, não o que ela pode mostrar.
    """
    if not eventos:
        return janela

    dias = set(janela['dias'])
    hora_inicial = janela['hora_inicial']
    hora_final = janela['hora_final']

    for e in eventos:
        dias.add((e.data - segunda).days)
        if e.tipo == 'dia-todo':
            continue
        hora_inicial = min(hora_inicial, minutos_do_dia(e.inicio) // 60)
        # Arredonda o fim para cima: 16:50 precisa da faixa das 16 inteira.
        fim_em_horas = -(-minutos_do_dia(e.fim) // 60)
        hora_final = max(hora_final, fim_em_horas)

    return {
        **janela,
        'dias': sorted(d for d in dias if 0 <= d <= 6),
        'hora_inicial': max(0, hora_inicial),
        'hora_final': min(24, hora_final),
    }


def montar_semana(psicologo, segunda: date) -> dict:
    """A estrutura que o template desenha."""
    eventos = eventos_da_semana(psicologo, segunda)
    janela = _ampliar_para_caber(
        janela_de_atendimento(psicologo), segunda, eventos)
    dias = [segunda + timedelta(days=d) for d in janela['dias']]

    colunas = []
    for dia in dias:
        do_dia = [e for e in eventos if e.data == dia]
        dia_todo = [e for e in do_dia if e.tipo == 'dia-todo']
        fundo = [e for e in do_dia if e.de_fundo]
        sessoes = posicionar([e for e in do_dia
                              if not e.de_fundo and e.tipo != 'dia-todo'])
        colunas.append({
            'data': dia,
            'dia_todo': dia_todo,
            # O fundo entra primeiro para ficar atrás das sessões no DOM.
            'blocos': [(e, geometria(e, janela)) for e in fundo + sessoes],
        })

    return {
        'dias': dias,
        'horas': list(range(janela['hora_inicial'], janela['hora_final'])),
        'altura_hora': 58,
        'colunas': colunas,
        'janela_configurada': janela['configurada'],
    }


def conflitos(psicologo, inicio: datetime, fim: datetime, ignorar_sessao=None) -> list[str]:
    """Descreve o que já ocupa aquele horário. Lista vazia = livre."""
    encontrados = []

    sessoes = Sessao.objetos.do(psicologo).ativas().entre(inicio, fim)
    if ignorar_sessao is not None:
        sessoes = sessoes.exclude(pk=ignorar_sessao)
    for s in sessoes.com_caso():
        encontrados.append(
            f'{s.caso.nome_de_tratamento}, às {_hhmm(s.inicio)}')

    for b in Bloqueio.objetos.do(psicologo).entre(inicio, fim):
        encontrados.append(f'{b.titulo} (bloqueio)')

    return encontrados


def fora_do_horario_de_atendimento(psicologo, inicio: datetime, fim: datetime) -> bool:
    """Avisa, não impede: encaixe fora do expediente é decisão do psicólogo."""
    horarios = HorarioAtendimento.objetos.do(psicologo).filter(
        dia_semana=_local(inicio).weekday())
    if not horarios.exists():
        return True

    h_inicio, h_fim = _local(inicio).time(), _local(fim).time()
    return not any(f.inicio <= h_inicio and h_fim <= f.fim for f in horarios)


# ── Recorrência (AGD-03 e AGD-04) ───────────────────────────────────────────

def materializar(recorrencia: Recorrencia, ate: date | None = None) -> int:
    """Cria as sessões que faltam para esta recorrência, até a janela da P12.

    Idempotente: rodar duas vezes não duplica nada, porque só cria o que ainda
    não existe naquele horário.

    Nunca toca em sessão marcada como `editada_manualmente`. A edição à mão
    sempre vence o gerador — foi o que a P12 decidiu.
    """
    if not recorrencia.ativa:
        return 0

    fuso = timezone.get_current_timezone()
    limite = ate or (date.today() + timedelta(weeks=SEMANAS_MATERIALIZADAS))
    if recorrencia.data_fim:
        limite = min(limite, recorrencia.data_fim)

    passo = 7 if recorrencia.frequencia == 'semanal' else 14

    # Primeira ocorrência: o `dia_semana` na semana de `data_inicio` ou depois.
    inicio = recorrencia.data_inicio
    avanco = (recorrencia.dia_semana - inicio.weekday()) % 7
    dia = inicio + timedelta(days=avanco)

    caso = recorrencia.caso
    criadas = 0

    while dia <= limite:
        momento = timezone.make_aware(
            datetime.combine(dia, recorrencia.hora), fuso)

        ja_existe = Sessao.objetos.do(recorrencia.psicologo).filter(
            caso=caso, inicio=momento).exists()

        if not ja_existe:
            Sessao.todos.create(
                psicologo=recorrencia.psicologo,
                caso=caso,
                inicio=momento,
                duracao_min=recorrencia.duracao_min,
                modalidade=recorrencia.modalidade,
                valor=caso.valor_da_sessao(dia),
                recorrencia=recorrencia,
                # Marca, não espelha: gerar oito semanas viraria oito chamadas
                # de rede dentro do request (G23). O cron horário espelha.
                google_pendente=True,
            )
            criadas += 1

        dia += timedelta(days=passo)

    return criadas


def encerrar(recorrencia: Recorrencia, a_partir_de: date | None = None) -> int:
    """Desativa a série e limpa as sessões futuras que o gerador criou.

    Preserva o passado e preserva o que foi editado à mão: quem remarcou uma
    ocorrência não perde a remarcação por ter encerrado a série.
    """
    # Sem data explícita, o corte é AGORA — não o começo do dia. Cortar em
    # 00:00 apagaria as sessões de hoje que já aconteceram, o oposto de
    # "preserva o passado": encerrar a série à tarde não pode sumir com a sessão
    # da manhã que já ocorreu. Com data explícita, respeita o começo daquele dia.
    fuso = timezone.get_current_timezone()
    if a_partir_de is None:
        corte = timezone.now()
    else:
        corte = timezone.make_aware(datetime.combine(a_partir_de, time.min), fuso)

    apagadas = _desmarcar(
        Sessao.objetos.do(recorrencia.psicologo)
        .filter(recorrencia=recorrencia, inicio__gte=corte,
                editada_manualmente=False, status='agendada'))

    recorrencia.ativa = False
    recorrencia.save(update_fields=['ativa', 'atualizado_em'])
    return apagadas


def _desmarcar(sessoes, status_se_ficar: str = 'cancelada_profissional') -> int:
    """Tira da agenda sessões que não vão mais acontecer. Devolve quantas.

    A que já tem evento no Google precisa tirá-lo de lá antes de sumir daqui,
    senão o evento fica órfão no calendário do psicólogo. Se o Google falhar,
    ela permanece como cancelada e pendente, e o cron termina o serviço.
    """
    total = 0
    for sessao in sessoes.select_related('psicologo'):
        total += 1
        if sessao.google_event_id:
            sessao.status = status_se_ficar
            sessao.save(update_fields=['status', 'atualizado_em'])
            if not espelhar_sessao(sessao):
                continue
        sessao.delete()
    return total


def estender_recorrencias(psicologo=None) -> dict:
    """AGD-04 — o trabalho do cron: empurrar a janela para a frente."""
    recorrencias = Recorrencia.todos.filter(ativa=True)
    if psicologo is not None:
        recorrencias = recorrencias.filter(psicologo=psicologo)

    total = 0
    for recorrencia in recorrencias.select_related('caso', 'psicologo'):
        total += materializar(recorrencia)

    return {'recorrencias': recorrencias.count(), 'sessoes_criadas': total}


# ──────────────────────────────────────────────────────────────────────────
# Encerramento e retomada do atendimento
#
# Mora aqui, e não em `pacientes`, porque encerrar mexe na agenda, e
# `pacientes` não a enxerga.
# ──────────────────────────────────────────────────────────────────────────

def _segue_em_atendimento(paciente) -> bool:
    """O paciente tem horário fixo ou sessão marcada em algum caso em curso?"""
    return (
        Caso.objetos.do(paciente.psicologo).abertos().do_paciente(paciente)
        .filter(Q(recorrencias__ativa=True)
                | Q(sessoes__status='agendada', sessoes__inicio__gte=timezone.now()))
        .exists()
    )


@transaction.atomic
def encerrar_caso(caso, *, tipo, iniciativa, data, motivo='') -> Desfecho:
    """Registra o desfecho e tira o atendimento da agenda daqui para a frente.

    Encerra os horários fixos e desmarca as sessões ainda por vir; o passado
    fica. Participante que não segue em outro atendimento passa a inativo — é
    o status que a lista de pacientes e a agenda leem.
    """
    desfecho = Desfecho(psicologo_id=caso.psicologo_id, caso=caso, tipo=tipo,
                        iniciativa=iniciativa, data=data, motivo=motivo)
    desfecho.full_clean()
    desfecho.save()

    for recorrencia in caso.recorrencias.filter(ativa=True):
        encerrar(recorrencia)
    # Sessão que ainda não aconteceu não é histórico: sai da agenda, e não
    # entra na conta de cancelamentos de ninguém.
    _desmarcar(
        Sessao.todos.filter(caso=caso, status='agendada', inicio__gte=timezone.now()),
        status_se_ficar=('cancelada_paciente' if iniciativa == 'paciente'
                         else 'cancelada_profissional'))

    for paciente in caso.pacientes:
        if paciente.status != 'inativo' and not _segue_em_atendimento(paciente):
            paciente.status = 'inativo'
            paciente.save(update_fields=['status', 'atualizado_em'])
    return desfecho


@transaction.atomic
def retomar_caso(caso, data: date | None = None) -> Desfecho | None:
    """O paciente voltou: fecha o desfecho em aberto e reativa quem participa.

    O desfecho continua no histórico, agora com a data da retomada. Horário
    fixo não volta sozinho — o combinado pode ter mudado.
    """
    desfecho = caso.desfecho_aberto
    if desfecho is None:
        return None
    desfecho.retomado_em = max(data or hoje(), desfecho.data)
    desfecho.save(update_fields=['retomado_em', 'atualizado_em'])

    for paciente in caso.pacientes:
        if paciente.status == 'inativo':
            paciente.status = 'ativo'
            paciente.save(update_fields=['status', 'atualizado_em'])
    return desfecho


# ──────────────────────────────────────────────────────────────────────────
# Google Agenda (GCAL-01, GCAL-02)
#
# `agenda` é quem fala com o Google porque é o app do calendário, e pode
# importar `contas` sem inverter a direção da P2. O `Psicologo` só guarda a
# coluna com o id — nenhuma regra mora lá.
# ──────────────────────────────────────────────────────────────────────────

def nome_do_calendario(psicologo) -> str:
    """Identifica o produto, nunca o paciente (GCAL-01).

    Este nome aparece na lista de calendários do psicólogo, ao lado dos
    pessoais dele, e ele pode compartilhar aquela agenda com quem quiser sem
    nos avisar. O que vai escrito **dentro** do evento é a P36; o nome do
    calendário é público por natureza e nunca leva dado de paciente.
    """
    return settings.GOOGLE_AGENDA_NOME


def provisionar_calendario(psicologo, cliente=None) -> str:
    """Cria o calendário do psicólogo e compartilha com ele. Idempotente.

    A ordem importa: gravamos o id **antes** de compartilhar. Se a partilha
    falhar, sobra um calendário criado e vinculado, que a GCAL-02 reenvia; na
    ordem inversa sobraria um calendário órfão na nossa conta, invisível e sem
    dono, que ninguém jamais encontraria.

    Levanta `ErroDoGoogleAgenda`. Quem chama decide se é fatal — para a criação
    de conta não é: a agenda interna funciona sem espelho.
    """
    cliente = cliente or obter_cliente()

    if not psicologo.google_calendar_id:
        calendario_id = cliente.criar_calendario(
            nome=nome_do_calendario(psicologo), fuso=settings.TIME_ZONE,
        )
        psicologo.google_calendar_id = calendario_id
        psicologo.save(update_fields=['google_calendar_id'])

    compartilhar_calendario(psicologo, cliente=cliente)
    return psicologo.google_calendar_id


def compartilhar_calendario(psicologo, cliente=None) -> None:
    """Dá acesso de leitura ao psicólogo — e é também o "reenviar convite".

    `reader` e não `writer` (P34): nosso sistema é a fonte da verdade e o Google
    é espelho. Se ele pudesse arrastar o evento no Google, voltariam o loop de
    eco (G2) e o conflito de escrita (G3), que a P31 tinha acabado de eliminar.

    Compartilhar **não** faz o calendário aparecer na lista dele: a API exige
    `CalendarList.insert()` com o token dele, que não temos. O Google manda um
    convite e ele clica uma vez (G21). Por isso esta função é segura de repetir
    — é exatamente o que o botão "reenviar convite" chama.
    """
    cliente = cliente or obter_cliente()
    if not psicologo.google_calendar_id:
        raise ErroDoGoogleAgenda(
            f'{psicologo.email} ainda não tem calendário provisionado.'
        )
    cliente.compartilhar(
        calendario_id=psicologo.google_calendar_id,
        email=psicologo.email,
        papel=PAPEL_LEITOR,
    )


# ──────────────────────────────────────────────────────────────────────────
# Espelhar sessão no calendário (GCAL-03)
# ──────────────────────────────────────────────────────────────────────────

def titulo_do_evento(sessao) -> str:
    """Aplica o formato escolhido pelo psicólogo (P36).

    Formato inválido não pode derrubar o espelhamento: cai no padrão discreto.
    O erro do psicólogo ao digitar `{pacinte}` deve custar um título feio, não
    uma agenda que parou de sincronizar.
    """
    formato = sessao.psicologo.formato_titulo_evento or 'Consulta'
    try:
        return formato.format(
            # `nome_de_tratamento`, não `nome_completo`: se o paciente usa nome
            # social, é ele que precisa aparecer — inclusive, e principalmente,
            # num calendário que outras pessoas podem ver.
            paciente=sessao.caso.nome_de_tratamento,
            iniciais=sessao.caso.iniciais,
        )
    except (KeyError, IndexError, ValueError):
        return 'Consulta'


def _corpo_do_evento(sessao) -> dict:
    """Uma sessão materializada vira **um** evento, não uma série.

    A GCAL-03 pedia série com `RRULE`, e está errado: a P12 materializa cada
    ocorrência como `Sessao` própria, justamente para remarcar uma semana sem
    tocar nas outras. Série no Google desmonta no primeiro remarque, virando
    exceção de recorrência que precisaria ser reconciliada com a nossa. Um
    evento por sessão espelha o modelo de dados exatamente como ele é.
    """
    return {
        'summary': titulo_do_evento(sessao),
        'location': sessao.get_modalidade_display(),
        'start': {
            'dateTime': sessao.inicio.isoformat(),
            'timeZone': settings.TIME_ZONE,
        },
        'end': {
            'dateTime': sessao.fim.isoformat(),
            'timeZone': settings.TIME_ZONE,
        },
    }


def espelhar_sessao(sessao, cliente=None, propagar_erros: bool = False) -> bool:
    """Reflete a sessão no calendário do Google. Devolve se conseguiu.

    **Por padrão nunca levanta.** Falha vira `google_pendente`, e o comando
    `sincronizar_google` reprocessa — P6 decidiu cron, não fila. O princípio:
    uma integração indisponível não pode impedir o psicólogo de marcar uma
    consulta. A agenda interna é a fonte da verdade; o Google é espelho.

    `propagar_erros=True` existe para o cron: engolir o erro aqui tornava o
    recuo exponencial dele código morto, porque ele nunca via o 403 nem o 429
    para saber que a quota estourou. Quem chama de dentro de uma view usa o
    padrão; quem chama em lote quer decidir sobre a falha.

    Sessão cancelada some do Google, mas a `Sessao` e a conta a receber
    continuam aqui (G11).
    """
    cliente = cliente or obter_cliente()
    psicologo = sessao.psicologo

    if not psicologo.google_calendar_id:
        return False

    try:
        if sessao.cancelada:
            if sessao.google_event_id:
                cliente.apagar_evento(
                    psicologo.google_calendar_id, sessao.google_event_id)
                sessao.google_event_id = ''
        elif sessao.google_event_id:
            cliente.atualizar_evento(
                psicologo.google_calendar_id, sessao.google_event_id,
                _corpo_do_evento(sessao))
        else:
            sessao.google_event_id = cliente.criar_evento(
                psicologo.google_calendar_id, _corpo_do_evento(sessao))
    except ErroDoGoogleAgenda as erro:
        registro.warning('Espelho da sessão %s falhou: %s', sessao.pk, erro)
        Sessao.todos.filter(pk=sessao.pk).update(google_pendente=True)
        if propagar_erros:
            raise
        return False

    Sessao.todos.filter(pk=sessao.pk).update(
        google_event_id=sessao.google_event_id, google_pendente=False)
    return True


def sessoes_pendentes(psicologo=None):
    """Sessões cujo espelho falhou ou nunca foi tentado."""
    consulta = Sessao.todos.filter(google_pendente=True)
    if psicologo:
        consulta = consulta.filter(psicologo=psicologo)
    return consulta.select_related('psicologo').com_caso().order_by('inicio')


def marcar_para_espelhar(sessao) -> None:
    """Enfileira sem chamar o Google — usado por quem escreve em lote.

    Gerar oito semanas de recorrência não pode virar oito chamadas de rede
    dentro do request. O gerador marca; o cron espelha (G23).
    """
    Sessao.todos.filter(pk=sessao.pk).update(google_pendente=True)


# ──────────────────────────────────────────────────────────────────────────
# Encerramento da conta (GCAL-04, P35)
# ──────────────────────────────────────────────────────────────────────────

def encerrar_calendario(psicologo, apagar=False, cliente=None) -> str:
    """Devolve o calendário ao psicólogo, ou o apaga se ele não puder recebê-lo.

    P35 escolheu **transferir a posse**: o dado de agenda é dele, vai embora com
    ele, e nós paramos de guardar dado de quem não é mais cliente — o que também
    responde metade do N6. Apagar é o caminho de exceção, não o padrão: apagar a
    agenda de alguém é irreversível e o estrago não tem desfazer.

    Devolve o que foi feito: `'transferido'`, `'apagado'` ou `'sem_calendario'`.
    """
    cliente = cliente or obter_cliente()

    if not psicologo.google_calendar_id:
        return 'sem_calendario'

    calendario_id = psicologo.google_calendar_id

    if not apagar:
        cliente.transferir_posse(calendario_id, psicologo.email)
        resultado = 'transferido'
    else:
        cliente.apagar_calendario(calendario_id)
        resultado = 'apagado'

    # Soltamos o vínculo dos dois lados: o calendário deixa de ser nosso, então
    # os ids de evento que guardamos não valem mais nada.
    psicologo.google_calendar_id = ''
    psicologo.save(update_fields=['google_calendar_id'])
    Sessao.todos.filter(psicologo=psicologo).update(
        google_event_id='', google_pendente=False)
    return resultado
