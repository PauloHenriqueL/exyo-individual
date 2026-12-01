"""Sessões e bloqueios da agenda."""

from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from auditoria.api import Auditado
from core.models import GerenciadorComEscopo, ModeloDoPsicologo, QuerySetComEscopo
from pacientes.models import MODALIDADES, Caso

STATUS_SESSAO = [
    ('agendada', 'Agendada'),
    ('realizada', 'Realizada'),
    ('falta', 'Falta'),
    ('cancelada_paciente', 'Paciente cancelou'),
    ('cancelada_profissional', 'Profissional cancelou'),
    ('remarcada', 'Remarcada'),
]

# Sessão nestes estados não aconteceu nem vai acontecer naquele horário: sai
# da grade, do Google e da agenda do paciente.
LIBERAM_O_HORARIO = ('cancelada_paciente', 'cancelada_profissional', 'remarcada')
CANCELAMENTOS = ('cancelada_paciente', 'cancelada_profissional')

# Sessão passada ainda "agendada" só conta como pendência dentro desta janela.
# Mais antiga que isso é histórico que ninguém vai pontuar, e alarmar sobre ela
# todo dia só ensina a ignorar o aviso.
JANELA_SEM_PONTUAR = timedelta(days=45)

TIPOS_BLOQUEIO = [
    ('almoco', 'Almoço'),
    ('ferias', 'Férias'),
    ('supervisao', 'Supervisão'),
    ('reserva', 'Reserva de sala'),
]


class QuerySetDeSessao(QuerySetComEscopo):
    def entre(self, comeco, fim):
        """Tudo que **cruza** o intervalo, não só o que começa dentro dele.

        Uma sessão das 11h30 às 12h20 pertence tanto à faixa das 11 quanto à
        das 12; filtrar só pelo início a esconderia de uma delas. Como `fim` é
        derivado da duração, o cálculo acontece no banco.
        """
        duracao = models.ExpressionWrapper(
            models.F('duracao_min') * timedelta(minutes=1),
            output_field=models.DurationField())
        return (self.annotate(_fim=models.F('inicio') + duracao)
                    .filter(inicio__lt=fim, _fim__gt=comeco))

    def ativas(self):
        return self.exclude(status__in=LIBERAM_O_HORARIO)

    def sem_pontuar(self, agora):
        """Já aconteceram e continuam agendadas: falta pontuar a frequência."""
        limite = timezone.make_aware(
            datetime.combine(timezone.localdate(agora) - JANELA_SEM_PONTUAR, time.min),
            timezone.get_current_timezone())
        return self.filter(status='agendada', inicio__lt=agora, inicio__gte=limite)

    def do_paciente(self, paciente):
        """As sessões de todos os atendimentos de que o paciente participa."""
        return self.filter(caso__participacoes__paciente=paciente)

    def com_caso(self):
        return (self.select_related('caso')
                    .prefetch_related('caso__participacoes__paciente'))


class QuerySetDeBloqueio(QuerySetComEscopo):
    def entre(self, comeco, fim):
        return self.filter(inicio__lt=fim, fim__gt=comeco)


class GerenciadorDeSessao(GerenciadorComEscopo):
    def do(self, psicologo):
        return QuerySetDeSessao(self.model, using=self._db).do(psicologo)


class GerenciadorDeBloqueio(GerenciadorComEscopo):
    def do(self, psicologo):
        return QuerySetDeBloqueio(self.model, using=self._db).do(psicologo)


FREQUENCIAS = [('semanal', 'Toda semana'), ('quinzenal', 'A cada duas semanas')]

# P12: até onde o gerador materializa sessões futuras.
SEMANAS_MATERIALIZADAS = 8


class Recorrencia(Auditado, ModeloDoPsicologo):
    """Horário fixo de um atendimento.

    P12 decidiu **materializar**: cada ocorrência é uma `Sessao` de verdade, e a
    recorrência é só o gerador. É o que permite remarcar uma semana sem mexer
    nas outras — caso corriqueiro em consultório que um modelo calculado sob
    demanda não representa.
    """

    caso = models.ForeignKey(
        Caso, on_delete=models.PROTECT,
        verbose_name='atendimento', related_name='recorrencias')
    dia_semana = models.PositiveSmallIntegerField('dia da semana')
    hora = models.TimeField('hora')
    duracao_min = models.PositiveSmallIntegerField('duração (min)', default=50)
    modalidade = models.CharField(
        'modalidade', max_length=12, choices=MODALIDADES, default='presencial')
    frequencia = models.CharField(
        'frequência', max_length=10, choices=FREQUENCIAS, default='semanal')
    data_inicio = models.DateField('a partir de')
    data_fim = models.DateField('até', null=True, blank=True)
    ativa = models.BooleanField('ativa', default=True)

    objetos = GerenciadorComEscopo()
    todos = models.Manager()

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'recorrencia'
        verbose_name = 'recorrência'
        verbose_name_plural = 'recorrências'
        ordering = ['dia_semana', 'hora']

    def auditoria_titular(self):
        return self.caso

    def __str__(self):
        from contas.models import DIAS_DA_SEMANA
        dia = dict(DIAS_DA_SEMANA).get(self.dia_semana, '?')
        return f'{self.caso} — {dia} {self.hora:%H:%M}'

    def clean(self):
        if self.data_fim and self.data_inicio and self.data_fim < self.data_inicio:
            raise ValidationError({'data_fim': 'A data final vem antes do início.'})


class Sessao(Auditado, ModeloDoPsicologo):
    """Um atendimento marcado.

    Ponto de ancoragem do prontuário e do faturamento no futuro — ver
    `docs/demandas.md`. Hoje não conhece nem um nem outro.
    """

    # Do caso, não do paciente: a sessão de um casal é **uma** sessão.
    caso = models.ForeignKey(
        Caso, on_delete=models.PROTECT,
        verbose_name='atendimento', related_name='sessoes')
    inicio = models.DateTimeField('início')
    duracao_min = models.PositiveSmallIntegerField('duração (min)', default=50)
    modalidade = models.CharField(
        'modalidade', max_length=12, choices=MODALIDADES, default='presencial')
    status = models.CharField(
        'status', max_length=24, choices=STATUS_SESSAO, default='agendada')
    # Decorre do status ao pontuar (realizada cobra; falta segue o padrão do
    # consultório). Só o cancelamento pelo paciente admite escolha.
    cobrada = models.BooleanField('entra na cobrança', default=False)

    # Congelado na criação (P11): reajustar o valor do paciente não reescreve
    # o que já foi combinado para uma sessão marcada.
    valor = models.DecimalField('valor', max_digits=10, decimal_places=2)

    recorrencia = models.ForeignKey(
        Recorrencia, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='recorrência', related_name='sessoes')
    editada_manualmente = models.BooleanField(
        'editada manualmente', default=False,
        help_text='Quando verdadeiro, o gerador de recorrência não toca nela.')

    # Referência textual, sem `import`: é o que impede o ciclo entre `agenda` e
    # `financeiro`. Quem importa é o financeiro; a agenda só aponta.
    conta = models.ForeignKey(
        'financeiro.ContaAReceber', on_delete=models.PROTECT,
        null=True, blank=True, verbose_name='conta a receber',
        related_name='sessoes')

    # Espelho no Google (GCAL-03). Uma coluna basta, e não uma tabela
    # `VinculoGoogle`: aquela tabela existia para guardar `etag` e origem da
    # última escrita, defesa contra o loop de eco (G2). Com a P31 só nós
    # escrevemos — o psicólogo tem acesso de leitura (P34) —, então não há eco
    # contra o que se defender.
    google_event_id = models.CharField(
        'ID do evento no Google', max_length=200, blank=True)
    google_pendente = models.BooleanField(
        'espelho pendente', default=False,
        help_text='O Google falhou ou ainda não foi tentado; o cron reprocessa.')

    # RFC 5545: um `.ics` com o mesmo UID só substitui o anterior se o SEQUENCE
    # for maior. Sem isto, remarcar mandaria um arquivo que o cliente de
    # calendário do paciente simplesmente ignora — e ele apareceria no horário
    # velho, achando que estava certo.
    ics_sequencia = models.PositiveIntegerField('sequência do .ics', default=0)

    objetos = GerenciadorDeSessao()
    todos = QuerySetDeSessao.as_manager()

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'sessao'
        verbose_name = 'sessão'
        verbose_name_plural = 'sessões'
        ordering = ['inicio']
        indexes = [
            models.Index(fields=['psicologo', 'inicio']),
            models.Index(fields=['google_pendente']),
        ]

    def auditoria_titular(self):
        return self.caso

    def __str__(self):
        return f'{self.caso} — {timezone.localtime(self.inicio):%d/%m %H:%M}'

    @property
    def fim(self):
        return self.inicio + timedelta(minutes=self.duracao_min)

    @property
    def cancelada(self) -> bool:
        return self.status in LIBERAM_O_HORARIO

    def clean(self):
        if self.caso_id and self.caso.encerrado:
            raise ValidationError(
                {'caso': 'Este atendimento está encerrado e não pode ser agendado.'})


class Bloqueio(ModeloDoPsicologo):
    """Tempo indisponível: almoço, férias, supervisão, sala reservada."""

    titulo = models.CharField('título', max_length=120)
    inicio = models.DateTimeField('início')
    fim = models.DateTimeField('fim')
    dia_todo = models.BooleanField('dia todo', default=False)
    tipo = models.CharField(
        'tipo', max_length=12, choices=TIPOS_BLOQUEIO, default='reserva')

    objetos = GerenciadorDeBloqueio()
    todos = models.Manager()

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'bloqueio'
        verbose_name = 'bloqueio'
        verbose_name_plural = 'bloqueios'
        ordering = ['inicio']
        indexes = [models.Index(fields=['psicologo', 'inicio'])]

    def __str__(self):
        return self.titulo

    def clean(self):
        if self.inicio and self.fim and self.inicio >= self.fim:
            raise ValidationError({'fim': 'O fim precisa ser depois do início.'})
