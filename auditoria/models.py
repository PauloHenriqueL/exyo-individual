"""A trilha de auditoria de dado clínico e financeiro (LGPD e CFP).

Não conhece domínio: `alvo` e `titular` são rótulos de model
("pacientes.paciente") e números, sem chave estrangeira — o registro precisa
sobreviver à exclusão do que descreve.
"""

from django.apps import apps
from django.db import models

from core.models import GerenciadorComEscopo, ModeloDoPsicologo


class RegistroImutavel(Exception):
    """Alguém tentou regravar ou apagar uma linha da trilha."""


class Acao(models.TextChoices):
    VER = 'ver', 'Visualizou'
    CRIAR = 'criar', 'Criou'
    ALTERAR = 'alterar', 'Alterou'
    EXCLUIR = 'excluir', 'Excluiu'
    EXPORTAR = 'exportar', 'Exportou'


class RegistroAuditoria(ModeloDoPsicologo):
    """O psicólogo viu, criou, alterou, excluiu ou exportou um registro.

    **Guarda nomes de campo, nunca valores**, e não guarda nome de ninguém —
    só tipo e número do registro. A trilha não se apaga, e o paciente excluído
    por engano não pode sobreviver nela.
    """

    acao = models.CharField('ação', max_length=8, choices=Acao)
    alvo = models.CharField('tipo do registro', max_length=60)
    alvo_id = models.BigIntegerField('número do registro')
    # De quem é o dado: o paciente, o atendimento ou o próprio registro. É o
    # que junta, no histórico do paciente, o cadastro e o responsável legal.
    titular = models.CharField('tipo do titular', max_length=60)
    titular_id = models.BigIntegerField('número do titular')
    campos = models.JSONField('campos alterados', default=list, blank=True)

    objetos = GerenciadorComEscopo()
    todos = models.Manager()

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'registro_auditoria'
        verbose_name = 'registro de auditoria'
        verbose_name_plural = 'registros de auditoria'
        ordering = ['-criado_em', '-pk']
        indexes = [models.Index(fields=['psicologo', 'titular', 'titular_id'])]

    def __str__(self):
        return f'{self.get_acao_display()} {self.alvo} {self.alvo_id}'

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RegistroImutavel('A trilha de auditoria só acrescenta.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RegistroImutavel('A trilha de auditoria só acrescenta.')

    def _modelo(self):
        try:
            return apps.get_model(self.alvo)
        except (LookupError, ValueError):
            return None

    @property
    def descricao_do_alvo(self) -> str:
        modelo = self._modelo()
        return str(modelo._meta.verbose_name).capitalize() if modelo else self.alvo

    @property
    def campos_legiveis(self) -> list[str]:
        """Os rótulos dos campos; o que deixou de existir no model sai pelo nome."""
        modelo = self._modelo()
        rotulos = {f.name: str(f.verbose_name) for f in modelo._meta.concrete_fields} if modelo else {}
        return [rotulos.get(campo, campo) for campo in self.campos]
