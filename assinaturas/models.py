"""A assinatura do psicólogo: se a conta pode usar o sistema — e nada sobre o
que há dentro dela.

`assinaturas` **não toca dado clínico**: sabe em que estado a conta está, não
lê paciente, sessão nem prontuário. Depende só de `core`, `auditoria` e
`contas`, e nenhum app de domínio o importa.

A conta começa por um teste grátis de 7 dias, sem dado de pagamento, ou assina
de uma vez. A cobrança é do Asaas (`asaas.py`): quem ativa e quem cancela a
assinatura é o aviso dele (webhook). Tolerância para cobrança atrasada e
somente-leitura ainda não existem.

São dois portões, e eles não se misturam: a assinatura responde se a **conta**
entra no sistema, e quem a consulta é o `AssinaturaMiddleware`, uma vez por
requisição; `Psicologo.pode()`/`consumir()` respondem se uma **funcionalidade**
está liberada (hoje, só `nfse`). Plano com cota, quando existir, é lido por
`pode()` a partir daqui.
"""

from datetime import timedelta
from decimal import Decimal
from math import ceil

from django.db import models
from django.utils import timezone

from core.models import GerenciadorComEscopo, ModeloDoPsicologo

DIAS_DE_TESTE = 7


class Assinatura(ModeloDoPsicologo):
    class Estado(models.TextChoices):
        TESTE = 'teste', 'Teste grátis'
        ATIVA = 'ativa', 'Ativa'
        # O dado fica; a porta fecha, como no fim do teste. Assinar de novo
        # reabre.
        CANCELADA = 'cancelada', 'Cancelada'

    class Meio(models.TextChoices):
        # Só meios que cobram sozinhos. Boleto fica de fora.
        CARTAO = 'cartao', 'Cartão de crédito'
        # O valor guarda o nome de quando era PIX Automático; hoje é a cobrança
        # PIX mensal do Asaas (ver `asaas.py`).
        PIX_AUTOMATICO = 'pix_automatico', 'PIX'

    estado = models.CharField('estado', max_length=20, choices=Estado.choices)
    teste_termina_em = models.DateTimeField('teste termina em', null=True, blank=True)
    ativa_desde = models.DateTimeField('ativa desde', null=True, blank=True)
    meio = models.CharField('meio de pagamento', max_length=20, choices=Meio.choices, blank=True)
    # Dado de cartão nunca passa por aqui nem por lugar nenhum do sistema: ele
    # é digitado na página do gateway, e o que volta é este identificador.
    id_no_gateway = models.CharField('identificador no gateway', max_length=64, blank=True)
    cancelada_em = models.DateTimeField('cancelada em', null=True, blank=True)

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
                | (models.Q(estado='ativa', ativa_desde__isnull=False) & ~models.Q(meio=''))
                | models.Q(estado='cancelada', cancelada_em__isnull=False),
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


class CobrancaDaAssinatura(ModeloDoPsicologo):
    """A assinatura criada no Asaas e ainda à espera do primeiro pagamento.

    Existe à parte da `Assinatura` porque quem assina de cara ainda não tem
    uma: ela nasce quando o Asaas avisa que o pagamento foi confirmado. É por
    aqui que o aviso descobre de quem é o pagamento, e é o `link` que a tela
    oferece para retomar um pagamento que ficou pela metade.
    """

    meio = models.CharField('meio de pagamento', max_length=20, choices=Assinatura.Meio.choices)
    id_do_cliente = models.CharField('cliente no Asaas', max_length=64)
    id_da_assinatura = models.CharField('assinatura no Asaas', max_length=64, unique=True)
    link = models.URLField('página de pagamento', max_length=300)
    valor = models.DecimalField('valor mensal', max_digits=8, decimal_places=2)
    criada_em = models.DateTimeField('criada em', auto_now_add=True)

    objetos = GerenciadorComEscopo()
    todos = models.Manager()

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'cobranca_da_assinatura'
        verbose_name = 'cobrança da assinatura'
        verbose_name_plural = 'cobranças da assinatura'
        ordering = ['-criada_em']

    def __str__(self):
        return f'{self.id_da_assinatura} · psicólogo {self.psicologo_id}'


class PrecoDaAssinatura(models.Model):
    """O preço mensal, um só para a plataforma inteira, mudado pelo `/admin/`.

    Tabela de uma linha (`id = 1`). Todo psicólogo a lê; só superusuário a
    altera, e quem garante isso é a policy do banco (migration de RLS), não só
    a permissão do admin. Mudar o preço vale para quem assinar dali em diante:
    a assinatura já criada no Asaas guarda o valor com que nasceu.
    """

    valor_mensal = models.DecimalField(
        'valor mensal (R$)', max_digits=8, decimal_places=2, null=True, blank=True,
        help_text='Vazio: a tela não mostra preço e a assinatura pelo Asaas fica fechada.')
    atualizado_em = models.DateTimeField('atualizado em', auto_now=True)

    class Meta:
        db_table = 'preco_da_assinatura'
        verbose_name = 'preço da assinatura'
        verbose_name_plural = 'preço da assinatura'
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name='preco_da_assinatura_linha_unica'),
            models.CheckConstraint(condition=models.Q(valor_mensal__gt=0), name='preco_da_assinatura_positivo'),
        ]

    def __str__(self):
        if not self.valor_mensal:
            return 'sem preço definido'
        return 'R$ ' + f'{self.valor_mensal:.2f}'.replace('.', ',')

    @classmethod
    def atual(cls) -> Decimal | None:
        linha = cls.objects.filter(pk=1).first()
        return linha.valor_mensal if linha else None
