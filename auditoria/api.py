"""A porta pública da auditoria.

- **`Auditado`**, mixin de model: criar, alterar e excluir entram na trilha
  sozinhos, por qualquer caminho que grave pelo model — tela, serviço, comando.
- **`registrar`**, para o que o model não enxerga: visualizar e exportar
  acontecem na view.

Fica fora, de propósito: `QuerySet.update()`, `bulk_create` e a exclusão em
cascata não passam pelo `save()`/`delete()` da instância.
"""

from django.db import models
from django.db.models import Q

from .models import Acao, RegistroAuditoria

__all__ = ['Acao', 'Auditado', 'registrar', 'historico_de']

# O que não é dado de ninguém: chave, dono e carimbos que mudam a cada gravação.
_FORA_DA_TRILHA = {'id', 'psicologo', 'criado_em', 'atualizado_em'}


def _referencia(objeto) -> tuple[str, int]:
    return objeto._meta.label_lower, objeto.pk


def _gravar(psicologo_id, acao, alvo, titular, campos=()) -> RegistroAuditoria:
    return RegistroAuditoria.todos.create(
        psicologo_id=psicologo_id, acao=acao, alvo=alvo[0], alvo_id=alvo[1],
        titular=titular[0], titular_id=titular[1], campos=sorted(campos))


def registrar(acao: str, objeto, campos=()) -> RegistroAuditoria:
    """Registra uma ação sobre um objeto auditado: `registrar(Acao.VER, paciente)`."""
    return _gravar(objeto.psicologo_id, acao, _referencia(objeto),
                   _referencia(objeto.auditoria_titular()), campos)


def historico_de(psicologo, *titulares):
    """A trilha de um ou mais titulares — o paciente e os atendimentos dele."""
    filtro = Q()
    for titular in titulares:
        rotulo, pk = _referencia(titular)
        filtro |= Q(titular=rotulo, titular_id=pk)
    return RegistroAuditoria.objetos.do(psicologo).filter(filtro)


class Auditado(models.Model):
    """Model de dado clínico ou financeiro: criar, alterar e excluir entram na trilha.

    Herde **antes** de `ModeloDoPsicologo`: `class Paciente(Auditado, ModeloDoPsicologo)`.
    """

    class Meta:
        abstract = True

    def auditoria_titular(self):
        """De quem é o dado. O padrão é o próprio registro; o responsável
        legal devolve o paciente, a sessão devolve o atendimento."""
        return self

    def save(self, *args, **kwargs):
        criando = self._state.adding
        alterados = [] if criando else self._campos_alterados(kwargs.get('update_fields'))
        super().save(*args, **kwargs)
        if criando:
            registrar(Acao.CRIAR, self)
        elif alterados:
            registrar(Acao.ALTERAR, self, alterados)

    def delete(self, *args, **kwargs):
        # Capturados antes: depois do `delete()` o Django zera a chave.
        alvo, titular = _referencia(self), _referencia(self.auditoria_titular())
        resultado = super().delete(*args, **kwargs)
        _gravar(self.psicologo_id, Acao.EXCLUIR, alvo, titular)
        return resultado

    def _campos_alterados(self, update_fields) -> list[str]:
        """Nomes dos campos que diferem do que está no banco — nunca os valores."""
        campos = [f for f in self._meta.concrete_fields if f.name not in _FORA_DA_TRILHA]
        if update_fields is not None:
            nomes = set(update_fields)
            campos = [f for f in campos if f.name in nomes or f.attname in nomes]
        anterior = (type(self).todos.filter(pk=self.pk)
                    .values(*[f.attname for f in campos]).first())
        if anterior is None:
            return [f.name for f in campos]
        return [f.name for f in campos if anterior[f.attname] != getattr(self, f.attname)]
