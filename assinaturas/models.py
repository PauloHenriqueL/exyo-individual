"""A assinatura do psicólogo: se a conta pode usar o sistema — e nada sobre o
que há dentro dela.

`assinaturas` **não toca dado clínico**: sabe em que estado a conta está, não
lê paciente, sessão nem prontuário. Depende só de `core`, `auditoria` e
`contas`, e nenhum app de domínio o importa.

A conta começa por um teste grátis de 7 dias, sem dado de pagamento, ou assina
de uma vez. Os estados são os dois que o produto tem hoje; tolerância e
somente-leitura entram junto com a cobrança de verdade, que é quem os aciona.

São dois portões, e eles não se misturam: a assinatura responde se a **conta**
entra no sistema, e quem a consulta é o `AssinaturaMiddleware`, uma vez por
requisição; `Psicologo.pode()`/`consumir()` respondem se uma **funcionalidade**
está liberada (hoje, só `nfse`). Plano com cota, quando existir, é lido por
`pode()` a partir daqui.
"""

from datetime import timedelta
from math import ceil

from django.db import models
from django.utils import timezone

from core.models import GerenciadorComEscopo, ModeloDoPsicologo

DIAS_DE_TESTE = 7


class Assinatura(ModeloDoPsicologo):
    class Estado(models.TextChoices):
        TESTE = 'teste', 'Teste grátis'
        ATIVA = 'ativa', 'Ativa'

    class Meio(models.TextChoices):
        # Só meios que cobram sozinhos. Boleto fica de fora.
        CARTAO = 'cartao', 'Cartão de crédito'
        PIX_AUTOMATICO = 'pix_automatico', 'PIX Automático'

    estado = models.CharField('estado', max_length=20, choices=Estado.choices)
    teste_termina_em = models.DateTimeField('teste termina em', null=True, blank=True)
    ativa_desde = models.DateTimeField('ativa desde', null=True, blank=True)
    meio = models.CharField('meio de pagamento', max_length=20, choices=Meio.choices, blank=True)
    # Dado de cartão nunca passa por aqui nem por lugar nenhum do sistema: ele
    # é digitado na página do gateway, e o que volta é este identificador.
    id_no_gateway = models.CharField('identificador no gateway', max_length=64, blank=True)

    objetos = GerenciadorComEscopo()
    todos = models.Manager()

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'assinatura'
        verbose_name = 'assinatura'
        verbose_name_plural = 'assinaturas'
        # A unicidade abaixo já indexa o dono.
        indexes = []
        constraints = [
            models.UniqueConstraint(fields=['psicologo'], name='uma_assinatura_por_psicologo'),
            models.CheckConstraint(
                condition=models.Q(estado='teste', teste_termina_em__isnull=False)
                | (models.Q(estado='ativa', ativa_desde__isnull=False) & ~models.Q(meio='')),
                name='assinatura_com_os_dados_do_estado'),
        ]

    def __str__(self):
        return f'{self.get_estado_display()} · psicólogo {self.psicologo_id}'

    # O fim do teste é calculado, e não um estado gravado por tarefa agendada:
    # na hora em que o prazo passa a conta já está com o teste encerrado, sem
    # depender de nada ter rodado.
    def teste_encerrado(self, agora=None) -> bool:
        return (self.estado == self.Estado.TESTE
                and (agora or timezone.now()) >= self.teste_termina_em)

    def em_teste(self, agora=None) -> bool:
        return self.estado == self.Estado.TESTE and not self.teste_encerrado(agora)

    def libera_o_sistema(self, agora=None) -> bool:
        return self.estado == self.Estado.ATIVA or self.em_teste(agora)

    def dias_de_teste_restantes(self, agora=None) -> int:
        """Dias cheios ou começados: faltando 6 dias e 3 horas, a tela diz 7."""
        if not self.em_teste(agora):
            return 0
        return ceil((self.teste_termina_em - (agora or timezone.now())) / timedelta(days=1))
