"""Bases abstratas do domínio. `core` não tem model concreto (P2).

O objetivo aqui é tornar o vazamento entre psicólogos *estruturalmente*
improvável, e não uma questão de disciplina de quem escreve a view — P5.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class EscopoNaoDefinido(Exception):
    """Consulta a um model de tenant sem dizer de quem é o dado."""


class DonoDiferente(ValidationError):
    """Tentativa de ligar registros de psicólogos diferentes."""


class QuerySetComEscopo(models.QuerySet):
    def do(self, psicologo):
        """Restringe ao dono. É o único caminho normal de leitura."""
        return self.filter(psicologo=psicologo)


class GerenciadorComEscopo(models.Manager.from_queryset(QuerySetComEscopo)):
    """Manager padrão que se recusa a devolver dado sem escopo.

    `Paciente.objetos.all()` levanta `EscopoNaoDefinido`; o caminho é
    `Paciente.objetos.do(psicologo)`. Não é ergonomia: é para que esquecer o
    filtro seja um erro imediato e barulhento, e não um vazamento silencioso.

    O escape existe e se chama `todos` — nome deliberadamente visível em revisão
    de código. É ele que o Django usa internamente (`base_manager_name`), porque
    admin, migrations e travessia de relacionamento não têm psicólogo em mãos.
    """

    def get_queryset(self):
        raise EscopoNaoDefinido(
            f'{self.model.__name__} é um model de tenant. Use '
            f'{self.model.__name__}.objetos.do(psicologo) para consultar, ou '
            f'{self.model.__name__}.todos se a operação for realmente global '
            f'(admin, management command, migration).'
        )

    def do(self, psicologo):
        return QuerySetComEscopo(self.model, using=self._db).do(psicologo)

    def nenhum(self):
        """Queryset vazio, sem passar pelo escape.

        `objetos.none()` chamaria `get_queryset()` e levantaria
        `EscopoNaoDefinido`; usar `todos.none()` funcionaria, mas espalharia o
        escape por formulários — e é justamente ele que o guarda de isolamento
        procura. Isto diz "nenhum" de forma explícita e auditável.
        """
        return QuerySetComEscopo(self.model, using=self._db).none()


class ModeloBase(models.Model):
    """Carimbo de tempo. Serve a qualquer model, inclusive os sem tenant."""

    criado_em = models.DateTimeField('criado em', auto_now_add=True)
    atualizado_em = models.DateTimeField('atualizado em', auto_now=True)

    class Meta:
        abstract = True


class ModeloDoPsicologo(ModeloBase):
    """Todo dado de domínio pertence a um psicólogo e herda daqui."""

    psicologo = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        verbose_name='psicólogo',
        related_name='%(class)ss',
    )

    objetos = GerenciadorComEscopo()
    todos = models.Manager()

    class Meta:
        abstract = True
        # O Django precisa de um manager que funcione sem escopo para percorrer
        # relacionamentos, serializar e rodar o admin. Sem isto, `objetos`
        # seria usado internamente e o projeto inteiro quebraria.
        base_manager_name = 'todos'
        default_manager_name = 'todos'
        indexes = [models.Index(fields=['psicologo'])]

    def save(self, *args, **kwargs):
        self._recusar_dono_alheio(kwargs.get('update_fields'))
        super().save(*args, **kwargs)

    def _recusar_dono_alheio(self, update_fields) -> None:
        """Recusa ligar este registro ao de outro psicólogo.

        Não é redundante com o isolamento por linha do banco: a checagem de
        chave estrangeira do Postgres ignora as policies, então um `INSERT`
        apontando para o registro de outra pessoa passaria se o id fosse
        adivinhado. Aqui a porta fecha para todo model, sem depender de cada
        um lembrar.
        """
        for campo in self._meta.concrete_fields:
            if not campo.is_relation or campo.name == 'psicologo':
                continue
            if update_fields is not None and not {campo.name, campo.attname} & set(update_fields):
                continue
            remoto = campo.remote_field.model
            pk = getattr(self, campo.attname)
            if pk is None or not issubclass(remoto, ModeloDoPsicologo):
                continue
            if campo.is_cached(self):
                dono = getattr(self, campo.name).psicologo_id
            else:
                dono = remoto.todos.filter(pk=pk).values_list('psicologo_id', flat=True).first()
            if dono != self.psicologo_id:
                raise DonoDiferente(f'{campo.name}: registro de outro psicólogo.')

