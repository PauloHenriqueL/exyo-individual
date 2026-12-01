"""Contas a receber, recebimentos, despesas e outros ganhos.

Este app é o topo da cadeia de domínio: pode importar `agenda`, e `agenda`
nunca importa daqui — a `Sessao` aponta para a conta por referência textual.
"""

from calendar import monthrange
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from auditoria.api import Auditado
from core.models import GerenciadorComEscopo, ModeloDoPsicologo, QuerySetComEscopo

SITUACOES = [
    ('aberta', 'Aberta'),
    ('quitada', 'Quitada'),
    ('isenta', 'Isenta'),
    ('cancelada', 'Cancelada'),
]

ORIGENS = [('sessao', 'Sessão'), ('mensalidade', 'Mensalidade')]

FORMAS = [
    ('pix', 'Pix'), ('dinheiro', 'Dinheiro'),
    ('transferencia', 'Transferência'), ('cartao', 'Cartão'), ('outro', 'Outro'),
]

CENTAVO = Decimal('0.01')


class QuerySetDeConta(QuerySetComEscopo):
    def abertas(self):
        return self.filter(situacao='aberta')

    def vencidas(self, ate=None):
        from core.datas import hoje
        return self.abertas().filter(vencimento__lt=ate or hoje())

    def na_competencia(self, ano: int, mes: int):
        return self.filter(competencia__year=ano, competencia__month=mes)

    def total(self) -> Decimal:
        return self.aggregate(t=models.Sum('valor'))['t'] or Decimal('0.00')

    def do_paciente(self, paciente):
        """As contas de todos os atendimentos de que o paciente participa."""
        return self.filter(caso__participacoes__paciente=paciente)

    def com_caso(self):
        return (self.select_related('caso')
                    .prefetch_related('caso__participacoes__paciente'))

    def saldo_devedor(self) -> Decimal:
        soma = self.abertas().aggregate(
            t=models.Sum(models.F('valor') - models.F('valor_pago')))['t']
        return soma or Decimal('0.00')


class GerenciadorDeConta(GerenciadorComEscopo):
    def do(self, psicologo):
        return QuerySetDeConta(self.model, using=self._db).do(psicologo)


class ContaAReceber(Auditado, ModeloDoPsicologo):
    """O que o atendimento deve — quem paga é o pagador do caso.

    P18: nasce quando a sessão é **pontuada**, não quando é agendada. Sessão
    marcada é previsão; sessão pontuada é dívida.

    `valor_pago` é desnormalizado de propósito — somar recebimentos a cada
    listagem seria caro. O preço disso é ter **um escritor só**:
    `financeiro.servicos`. Nunca escreva neste campo de outro lugar.
    """

    caso = models.ForeignKey(
        'pacientes.Caso', on_delete=models.PROTECT,
        verbose_name='atendimento', related_name='contas')
    competencia = models.DateField(
        'competência', help_text='Primeiro dia do mês a que a conta se refere.')
    origem = models.CharField('origem', max_length=12, choices=ORIGENS, default='sessao')
    descricao = models.CharField('descrição', max_length=150, blank=True)
    valor = models.DecimalField('valor', max_digits=10, decimal_places=2)
    vencimento = models.DateField('vencimento')
    situacao = models.CharField(
        'situação', max_length=10, choices=SITUACOES, default='aberta')
    valor_pago = models.DecimalField(
        'valor pago', max_digits=10, decimal_places=2, default=Decimal('0.00'))
    motivo_isencao = models.CharField('motivo da isenção', max_length=150, blank=True)

    objetos = GerenciadorDeConta()
    todos = models.Manager()

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'conta_a_receber'
        verbose_name = 'conta a receber'
        verbose_name_plural = 'contas a receber'
        ordering = ['vencimento', 'pk']
        indexes = [
            models.Index(fields=['psicologo', 'situacao']),
            models.Index(fields=['psicologo', 'competencia']),
        ]

    def auditoria_titular(self):
        return self.caso

    def __str__(self):
        return f'{self.caso} — R$ {self.valor} ({self.get_situacao_display()})'


    @property
    def saldo(self) -> Decimal:
        return (self.valor - self.valor_pago).quantize(CENTAVO)

    @property
    def quitada(self) -> bool:
        return self.situacao == 'quitada'

    @property
    def vencida(self) -> bool:
        from core.datas import hoje
        return self.situacao == 'aberta' and self.vencimento < hoje()

    @property
    def dias_em_atraso(self) -> int:
        from core.datas import hoje
        return (hoje() - self.vencimento).days if self.vencida else 0


class Recebimento(Auditado, ModeloDoPsicologo):
    """O que entrou.

    Registro do que o psicólogo recebeu por fora — Pix, dinheiro, cartão. Nós
    não intermediamos: não há identificador de cobrança nem link de pagamento.
    """

    caso = models.ForeignKey(
        'pacientes.Caso', on_delete=models.PROTECT,
        verbose_name='atendimento', related_name='recebimentos')
    valor = models.DecimalField('valor', max_digits=10, decimal_places=2)
    data = models.DateField('data')
    forma = models.CharField('forma', max_length=15, choices=FORMAS, default='pix')
    observacao = models.CharField('observação', max_length=200, blank=True)
    estornado_em = models.DateTimeField('estornado em', null=True, blank=True)

    objetos = GerenciadorComEscopo()
    todos = models.Manager()

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'recebimento'
        verbose_name = 'recebimento'
        verbose_name_plural = 'recebimentos'
        ordering = ['-data', '-pk']

    def auditoria_titular(self):
        return self.caso

    def __str__(self):
        return f'{self.caso} — R$ {self.valor} em {self.data:%d/%m/%Y}'


    @property
    def estornado(self) -> bool:
        return self.estornado_em is not None


class AplicacaoDeRecebimento(ModeloDoPsicologo):
    """Quanto de um recebimento foi para cada conta.

    N:N com valor: um Pix de R$ 800 pode quitar quatro sessões de R$ 200, e
    metade de um pagamento pode ficar como adiantamento numa conta futura.
    """

    recebimento = models.ForeignKey(
        Recebimento, on_delete=models.CASCADE,
        verbose_name='recebimento', related_name='aplicacoes')
    conta = models.ForeignKey(
        ContaAReceber, on_delete=models.PROTECT,
        verbose_name='conta', related_name='aplicacoes')
    valor_aplicado = models.DecimalField(
        'valor aplicado', max_digits=10, decimal_places=2)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'aplicacao_de_recebimento'
        verbose_name = 'aplicação de recebimento'
        verbose_name_plural = 'aplicações de recebimento'
        constraints = [
            models.UniqueConstraint(
                fields=['recebimento', 'conta'],
                name='uma_aplicacao_por_conta',
                violation_error_message='Este recebimento já foi aplicado nesta conta.',
            ),
        ]


class CategoriaDespesa(ModeloDoPsicologo):
    nome = models.CharField('nome', max_length=60)
    dedutivel = models.BooleanField(
        'dedutível', default=True,
        help_text='Entra no livro caixa: abate do rendimento na previsão do carnê-leão.')

    objetos = GerenciadorComEscopo()
    todos = models.Manager()

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'categoria_despesa'
        verbose_name = 'categoria de despesa'
        verbose_name_plural = 'categorias de despesa'
        ordering = ['nome']
        constraints = [
            models.UniqueConstraint(
                fields=['psicologo', 'nome'], name='categoria_unica_por_psicologo',
                violation_error_message='Já existe uma categoria com este nome.',
            ),
        ]

    def __str__(self):
        return self.nome


class QuerySetDeRegra(QuerySetComEscopo):
    def que_ocorrem_entre(self, de: date, ate: date):
        """As regras com alguma ocorrência entre o mês de `de` e o de `ate`,
        já com as baixas — o período inteiro custa duas consultas."""
        de = de.replace(day=1)
        # Até o último dia do mês de `ate`: chamada com o dia 1º, a avulsa que
        # vence no dia 12 sumiria do próprio mês.
        ate = ate.replace(day=monthrange(ate.year, ate.month)[1])
        avulsas = models.Q(mensal=False, vencimento__gte=de, vencimento__lte=ate)
        mensais = (models.Q(mensal=True, vencimento__lte=ate)
                   & (models.Q(fim__isnull=True) | models.Q(fim__gte=de)))
        return self.filter(avulsas | mensais).prefetch_related('baixas')


class GerenciadorDeRegra(GerenciadorComEscopo):
    def do(self, psicologo):
        return QuerySetDeRegra(self.model, using=self._db).do(psicologo)


class RegraMensal(Auditado, ModeloDoPsicologo):
    """O que a despesa e o ganho de fora da clínica têm em comum: são a regra.

    **Uma linha só.** "Aluguel da sala, todo dia 5" não vira doze registros: o
    que a regra gera em cada mês é **calculado** (`servicos_caixa.ocorrencias`).
    Gravado é só o que o psicólogo informa — a regra, e a baixa de cada mês em
    que o dinheiro andou. Parar é pôr `fim`; mudar o valor só alcança os meses
    ainda sem baixa, porque o que já saiu do caixa está guardado nela.
    """

    descricao = models.CharField('descrição', max_length=150)
    valor = models.DecimalField(
        'valor', max_digits=10, decimal_places=2,
        validators=[MinValueValidator(CENTAVO)])
    # No que é de um mês só, a data em que vence. No mensal, o **primeiro**
    # vencimento: o dia vale para os meses seguintes.
    vencimento = models.DateField('vencimento')
    mensal = models.BooleanField('repete todo mês', default=False)
    fim = models.DateField(
        'último mês', null=True, blank=True,
        help_text='Só para o que repete e tem mês para acabar: qualquer dia do último mês.')

    class Meta(ModeloDoPsicologo.Meta):
        abstract = True
        ordering = ['vencimento', 'descricao']

    def __str__(self):
        return f'{self.descricao} — R$ {self.valor}'

    def clean(self):
        if self.fim and not self.mensal:
            raise ValidationError({'fim': 'Só o que repete todo mês tem último mês.'})
        if self.fim and self.vencimento and self.fim < self.vencimento.replace(day=1):
            raise ValidationError(
                {'fim': 'O último mês não pode ser anterior ao primeiro vencimento.'})
        # A baixa de um mês que a regra deixou de alcançar sumiria da tela e
        # continuaria no caixa: dinheiro contado que ninguém acha para conferir.
        if self.pk and self.vencimento and any(
                not self.ocorre_em(baixa.mes) for baixa in self.baixas.all()):
            raise ValidationError(
                'Há mês já marcado fora deste período. Desfaça a marcação antes '
                'de mudar as datas.')

    def ocorre_em(self, mes: date) -> bool:
        """`mes` é o primeiro dia do mês."""
        primeiro = self.vencimento.replace(day=1)
        if not self.mensal:
            return primeiro == mes
        return primeiro <= mes and (self.fim is None or self.fim >= mes)

    def vencimento_em(self, mes: date) -> date:
        """O dia do vencimento levado ao mês pedido; 31 em fevereiro vira o último dia."""
        return mes.replace(day=min(self.vencimento.day, monthrange(mes.year, mes.month)[1]))


class Despesa(RegraMensal):
    """O que o consultório gasta. A dedutibilidade vem da categoria."""

    categoria = models.ForeignKey(
        CategoriaDespesa, on_delete=models.PROTECT,
        verbose_name='categoria', related_name='despesas')

    objetos = GerenciadorDeRegra()
    todos = models.Manager()

    class Meta(RegraMensal.Meta):
        db_table = 'despesa'
        verbose_name = 'despesa'
        verbose_name_plural = 'despesas'
        indexes = [models.Index(fields=['psicologo', 'vencimento'])]


class BaixaDeDespesa(Auditado, ModeloDoPsicologo):
    """"Paguei": a despesa de um mês, paga.

    O valor e a data ficam aqui porque é isto que o regime de caixa lê — o que
    saiu, no dia em que saiu —, e não o que a regra previa.
    """

    # `PROTECT`: baixa é histórico financeiro. Despesa com baixa se encerra,
    # não se apaga.
    despesa = models.ForeignKey(
        Despesa, on_delete=models.PROTECT,
        verbose_name='despesa', related_name='baixas')
    mes = models.DateField('mês', help_text='Primeiro dia do mês da ocorrência.')
    pago_em = models.DateField('pago em')
    valor = models.DecimalField(
        'valor pago', max_digits=10, decimal_places=2,
        validators=[MinValueValidator(CENTAVO)])
    comprovante = models.FileField(
        'comprovante', upload_to='comprovantes/', blank=True, null=True)

    objetos = GerenciadorComEscopo()
    todos = models.Manager()

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'baixa_de_despesa'
        verbose_name = 'baixa de despesa'
        verbose_name_plural = 'baixas de despesa'
        constraints = [
            models.UniqueConstraint(
                fields=['despesa', 'mes'], name='uma_baixa_por_despesa_por_mes'),
        ]
        indexes = [models.Index(fields=['psicologo', 'pago_em'])]

    def auditoria_titular(self):
        return self.despesa

    def __str__(self):
        return f'{self.despesa.descricao} — {self.mes:%m/%Y}, pago em {self.pago_em:%d/%m/%Y}'


class ReceitaExterna(RegraMensal):
    """Um ganho que **não** vem da clínica: supervisão, ONG, emprego CLT.

    Espelha a `Despesa` do outro lado do caixa. É lançado à mão porque não há
    sessão de onde derivá-lo.
    """

    forma = models.CharField('forma', max_length=15, choices=FORMAS, default='pix')
    # Separa a renda de autônomo, que o carnê-leão tributa, da que já chega
    # tributada na fonte. Misturar as duas cobraria imposto duas vezes do CLT.
    entra_no_carne_leao = models.BooleanField(
        'entra no carnê-leão', default=True,
        help_text='Marque a renda de autônomo (supervisão, palestra). Desmarque '
                  'o que já é tributado na fonte, como salário CLT.')
    observacao = models.CharField('observação', max_length=200, blank=True)

    objetos = GerenciadorDeRegra()
    todos = models.Manager()

    class Meta(RegraMensal.Meta):
        db_table = 'receita_externa'
        verbose_name = 'ganho de fora da clínica'
        verbose_name_plural = 'ganhos de fora da clínica'
        indexes = [models.Index(fields=['psicologo', 'vencimento'])]


class RecebimentoExterno(Auditado, ModeloDoPsicologo):
    """"Recebi": o ganho de fora de um mês, recebido. É o que entrou no caixa."""

    # `baixas`, e não `recebimentos`: é o mesmo papel da baixa da despesa, e o
    # serviço trata as duas regras pelo mesmo caminho.
    receita = models.ForeignKey(
        ReceitaExterna, on_delete=models.PROTECT,
        verbose_name='ganho', related_name='baixas')
    mes = models.DateField('mês', help_text='Primeiro dia do mês da ocorrência.')
    recebido_em = models.DateField('recebido em')
    valor = models.DecimalField(
        'valor recebido', max_digits=10, decimal_places=2,
        validators=[MinValueValidator(CENTAVO)])

    objetos = GerenciadorComEscopo()
    todos = models.Manager()

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'recebimento_externo'
        verbose_name = 'recebimento de fora da clínica'
        verbose_name_plural = 'recebimentos de fora da clínica'
        constraints = [
            models.UniqueConstraint(
                fields=['receita', 'mes'], name='um_recebimento_por_receita_por_mes'),
        ]
        indexes = [models.Index(fields=['psicologo', 'recebido_em'])]

    def auditoria_titular(self):
        return self.receita

    def __str__(self):
        return (f'{self.receita.descricao} — {self.mes:%m/%Y}, '
                f'recebido em {self.recebido_em:%d/%m/%Y}')


# ──────────────────────────────────────────────────────────────────────────
# Documento fiscal (PJ-02)
# ──────────────────────────────────────────────────────────────────────────

SITUACOES_FISCAIS = [
    ('rascunho', 'Rascunho'),
    ('enfileirado', 'Enfileirado'),
    ('processando', 'Processando'),
    ('autorizada', 'Autorizada'),
    ('rejeitada', 'Rejeitada'),
    ('cancelada', 'Cancelada'),
    ('substituida', 'Substituída'),
]

# Depois destes estados a nota não volta a ser tentada sozinha.
FINAIS = {'autorizada', 'cancelada', 'substituida'}


class DocumentoFiscal(Auditado, ModeloDoPsicologo):
    """Uma NFS-e — a nossa, não a do fornecedor.

    **A linha nasce antes da chamada à API.** É esta ordem que impede a nota
    duplicada: quando o POST estoura timeout, não se sabe se o fornecedor
    recebeu, e o retry do usuário emitiria a segunda. Tendo a linha e a
    `referencia` gravadas, a dúvida se resolve **consultando**, nunca
    reemitindo (`complicacoes.md` F3). É o defeito que existe hoje no
    `../hamilton-api/`.

    Guardamos `xml` e `pdf` no nosso storage e não só o link: link de
    fornecedor expira, o XML é o documento legal com guarda obrigatória, e se
    trocarmos de fornecedor (F2) o cliente não pode perder o histórico dele.
    """

    # O tomador da nota é o pagador do caso.
    caso = models.ForeignKey(
        'pacientes.Caso', on_delete=models.PROTECT,
        verbose_name='atendimento', related_name='documentos_fiscais')

    # O perfil **da data de competência**, não o de hoje: quem virou PJ no meio
    # do ano tem notas lidas com o regime de cada época (F8).
    perfil_fiscal = models.ForeignKey(
        'contas.PerfilFiscal', on_delete=models.PROTECT,
        verbose_name='perfil fiscal', related_name='documentos')

    competencia = models.DateField(
        'competência',
        help_text='Primeiro dia do mês de referência (P28: uma nota por mês).')
    valor = models.DecimalField('valor', max_digits=10, decimal_places=2)
    discriminacao = models.TextField('discriminação', max_length=1000)

    situacao = models.CharField(
        'situação', max_length=12, choices=SITUACOES_FISCAIS, default='rascunho')

    # Identificador **nosso**, mandado ao fornecedor. É a chave da idempotência.
    referencia = models.CharField('referência', max_length=60, unique=True)
    id_externo = models.CharField('ID no fornecedor', max_length=120, blank=True)
    numero = models.CharField('número da nota', max_length=30, blank=True)

    tentativas = models.PositiveSmallIntegerField('tentativas', default=0)
    ultimo_erro = models.TextField('último erro', blank=True)
    # Guardado para o suporte: quando o psicólogo disser "a nota saiu errada",
    # é preciso saber o que foi mandado.
    payload_enviado = models.JSONField('payload enviado', null=True, blank=True)

    xml = models.FileField('XML', upload_to='fiscal/xml/', blank=True)
    pdf = models.FileField('PDF', upload_to='fiscal/pdf/', blank=True)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'documento_fiscal'
        verbose_name = 'documento fiscal'
        verbose_name_plural = 'documentos fiscais'
        ordering = ['-competencia', '-id']
        constraints = [
            # P28: uma nota por atendimento por competência. O banco recusa a
            # segunda mesmo que duas abas do navegador tentem ao mesmo tempo.
            models.UniqueConstraint(
                fields=['psicologo', 'caso', 'competencia'],
                condition=~models.Q(situacao__in=['cancelada', 'substituida']),
                name='uma_nota_por_caso_por_competencia',
            ),
        ]
        indexes = [
            models.Index(fields=['psicologo', 'competencia']),
            models.Index(fields=['situacao']),
        ]

    def auditoria_titular(self):
        return self.caso

    def __str__(self):
        return f'NFS-e {self.numero or self.referencia} — {self.caso}'

    @property
    def finalizado(self) -> bool:
        return self.situacao in FINAIS

    @property
    def pode_tentar_de_novo(self) -> bool:
        return self.situacao in ('rascunho', 'enfileirado', 'rejeitada')


# ──────────────────────────────────────────────────────────────────────────
# Tabela do IRPF — dado, nunca constante
# ──────────────────────────────────────────────────────────────────────────

class TabelaIRPF(models.Model):
    """A tabela progressiva mensal de um ano-calendário.

    **Não é `ModeloDoPsicologo`:** a tabela é a mesma para todo o país, e é o
    único model do `financeiro` sem dono.

    Existe como tabela no banco, e não como constante no código, porque o
    leiaute e as alíquotas mudam por ano-calendário — a Lei 15.270/2025 alterou
    o IRPF mensal a partir de 2026. Constante no código quebra silenciosamente
    na virada do ano, e o erro aparece no bolso do cliente
    (`complicacoes.md` C5).
    """

    ano = models.PositiveSmallIntegerField('ano-calendário', unique=True)
    deducao_por_dependente = models.DecimalField(
        'dedução mensal por dependente', max_digits=10, decimal_places=2)

    # Redutor da Lei 15.270/2025. Fica desligado por padrão de propósito — ver
    # a explicação em `servicos_irpf.py`: há divergência sobre ele valer para o
    # carnê-leão, e supor que vale quando não vale faz o cliente recolher a
    # menos e pagar multa.
    redutor_ativo = models.BooleanField(
        'aplicar o redutor da Lei 15.270/2025', default=False)
    redutor_isencao_ate = models.DecimalField(
        'rendimento isento pelo redutor', max_digits=10, decimal_places=2,
        null=True, blank=True)
    redutor_teto = models.DecimalField(
        'teto do redutor', max_digits=10, decimal_places=2, null=True, blank=True)
    redutor_constante = models.DecimalField(
        'constante do redutor', max_digits=10, decimal_places=2,
        null=True, blank=True)
    redutor_coeficiente = models.DecimalField(
        'coeficiente do redutor', max_digits=10, decimal_places=6,
        null=True, blank=True)

    fonte = models.CharField(
        'fonte', max_length=200, blank=True,
        help_text='De onde os valores vieram, para poder ser reconferido.')

    class Meta:
        db_table = 'tabela_irpf'
        verbose_name = 'tabela do IRPF'
        verbose_name_plural = 'tabelas do IRPF'
        ordering = ['-ano']

    def __str__(self):
        return f'IRPF {self.ano}'


class FaixaIRPF(models.Model):
    """Uma faixa da tabela progressiva.

    `limite` vazio é a última faixa, sem teto. A `parcela_deduzir` é o que
    transforma a progressividade em uma multiplicação só — e é por isso que ela
    vem tabelada em vez de calculada: é assim que a Receita publica.
    """

    tabela = models.ForeignKey(
        TabelaIRPF, on_delete=models.CASCADE,
        verbose_name='tabela', related_name='faixas')
    limite = models.DecimalField(
        'até', max_digits=10, decimal_places=2, null=True, blank=True,
        help_text='Vazio significa "sem teto" — a última faixa.')
    aliquota = models.DecimalField('alíquota (%)', max_digits=5, decimal_places=2)
    parcela_deduzir = models.DecimalField(
        'parcela a deduzir', max_digits=10, decimal_places=2)

    class Meta:
        db_table = 'faixa_irpf'
        verbose_name = 'faixa do IRPF'
        verbose_name_plural = 'faixas do IRPF'
        # `F('limite').asc(nulls_last=True)`: a faixa sem teto é sempre a
        # última, e ordenar por NULL primeiro faria o cálculo parar nela.
        ordering = [models.F('limite').asc(nulls_last=True)]

    def __str__(self):
        ate = f'até {self.limite}' if self.limite else 'acima da última faixa'
        return f'{self.tabela.ano}: {ate} — {self.aliquota}%'
