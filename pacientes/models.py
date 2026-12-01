"""Pacientes do psicólogo."""

from decimal import Decimal

from django.db import models

from core.models import GerenciadorComEscopo, ModeloDoPsicologo, QuerySetComEscopo
from core.validadores import formatar_cpf, validar_cpf

MODALIDADES = [('presencial', 'Presencial'), ('online', 'Online')]

STATUS = [
    ('ativo', 'Ativo'),
    ('espera', 'Em espera'),
    ('inativo', 'Inativo'),
]

MODELOS_COBRANCA = [
    ('por_sessao', 'Por sessão'),
    ('mensalidade', 'Mensalidade'),
    # `pacote` existe no enum mas ainda não tem tela (P19).
    ('pacote', 'Pacote'),
]

# Tons da identidade Allos usados nos avatares. A cor é decorativa: a
# identificação vem sempre do nome escrito ao lado.
CORES_AVATAR = [
    '#008f8f', '#B85A40', '#2E9E8F', '#E07A5F',
    '#14564E', '#c97a2a', '#1A7A6D', '#3cbbab',
]


class Grupo(ModeloDoPsicologo):
    """Agrupamento livre — adulto, infantil, casal, avaliação."""

    nome = models.CharField('nome', max_length=60)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'grupo'
        verbose_name = 'grupo'
        verbose_name_plural = 'grupos'
        ordering = ['nome']
        constraints = [
            models.UniqueConstraint(
                fields=['psicologo', 'nome'], name='grupo_unico_por_psicologo',
                violation_error_message='Já existe um grupo com este nome.',
            ),
        ]

    def __str__(self):
        return self.nome


class QuerySetDePaciente(QuerySetComEscopo):
    def ativos(self):
        return self.filter(status='ativo')

    def em_espera(self):
        return self.filter(status='espera')

    def com_status(self, status: str):
        if not status or status == 'todos':
            return self
        return self.filter(status=status)

    def contar_por_status(self) -> dict[str, int]:
        """Uma consulta agregada, em vez de uma contagem por status."""
        linhas = self.values('status').annotate(total=models.Count('pk'))
        return {linha['status']: linha['total'] for linha in linhas}

    def buscar(self, termo: str):
        """Busca por nome ignorando maiúscula **e acento**.

        `icontains` sozinho não acha "José" quando se digita "Jose" — e é
        exatamente assim que a pessoa digita com pressa entre uma sessão e
        outra. Por isso a extensão `unaccent` do Postgres.
        """
        termo = (termo or '').strip()
        if not termo:
            return self
        return self.filter(
            models.Q(nome_completo__unaccent__icontains=termo)
            | models.Q(nome_social__unaccent__icontains=termo)
        )


class GerenciadorDePaciente(GerenciadorComEscopo):
    def do(self, psicologo):
        return QuerySetDePaciente(self.model, using=self._db).do(psicologo)


class Paciente(ModeloDoPsicologo):
    nome_completo = models.CharField('nome completo', max_length=150)
    nome_social = models.CharField('nome social', max_length=150, blank=True)
    usa_nome_social = models.BooleanField('usa nome social', default=False)

    cpf = models.CharField('CPF', max_length=14, blank=True, validators=[validar_cpf])
    rg = models.CharField('RG', max_length=20, blank=True)
    data_nascimento = models.DateField('data de nascimento', null=True, blank=True)
    genero = models.CharField('gênero', max_length=30, blank=True)

    email = models.EmailField('e-mail', blank=True)
    celular = models.CharField('celular', max_length=20, blank=True)
    telefone = models.CharField('telefone', max_length=20, blank=True)

    modalidade = models.CharField(
        'modalidade', max_length=12, choices=MODALIDADES, default='presencial')
    status = models.CharField('status', max_length=10, choices=STATUS, default='ativo')
    grupo = models.ForeignKey(
        Grupo, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='grupo', related_name='pacientes')

    observacoes = models.TextField('observações', max_length=400, blank=True)
    cor_avatar = models.CharField('cor do avatar', max_length=7, blank=True)
    data_cadastro = models.DateField('data do cadastro', auto_now_add=True)

    # Cobrança (P11): valor vazio herda o padrão do consultório, e a sessão
    # congela o valor no momento em que é criada.
    modelo_cobranca = models.CharField(
        'modelo de cobrança', max_length=12,
        choices=MODELOS_COBRANCA, default='por_sessao')
    valor_sessao = models.DecimalField(
        'valor da sessão', max_digits=10, decimal_places=2, null=True, blank=True,
        help_text='Em branco usa o valor padrão do consultório.')
    dia_vencimento = models.PositiveSmallIntegerField(
        'dia do vencimento', null=True, blank=True,
        help_text='Usado quando o modelo de cobrança é mensalidade.')

    objetos = GerenciadorDePaciente()
    todos = models.Manager()

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'paciente'
        verbose_name = 'paciente'
        verbose_name_plural = 'pacientes'
        ordering = ['nome_completo']
        constraints = [
            models.UniqueConstraint(
                fields=['psicologo', 'cpf'],
                condition=~models.Q(cpf=''),
                name='cpf_unico_por_psicologo',
                # Sem isto o Django mostra o nome da restrição do banco ao
                # usuário: 'Restrição "cpf_unico_por_psicologo" foi violada.'
                violation_error_message='Já existe um paciente com este CPF.',
            ),
        ]
        indexes = [
            models.Index(fields=['psicologo', 'status']),
            models.Index(fields=['psicologo', 'nome_completo']),
        ]

    def __str__(self):
        return self.nome_de_tratamento

    def save(self, *args, **kwargs):
        if not self.cor_avatar:
            # Determinístico pelo nome: o mesmo paciente mantém a mesma cor
            # entre ambientes, o que evita "mudou de cor" ser lido como bug.
            self.cor_avatar = CORES_AVATAR[
                sum(self.nome_completo.encode()) % len(CORES_AVATAR)]
        super().save(*args, **kwargs)

    @property
    def nome_de_tratamento(self) -> str:
        """O nome social vence sempre que existir e estiver marcado."""
        if self.usa_nome_social and self.nome_social:
            return self.nome_social
        return self.nome_completo

    @property
    def rotulo(self) -> str:
        """"(On) Fulano" — a modalidade aparece antes do nome, como na clínica."""
        prefixo = '(On) ' if self.modalidade == 'online' else ''
        return f'{prefixo}{self.nome_de_tratamento}'

    @property
    def iniciais(self) -> str:
        partes = [p for p in self.nome_de_tratamento.split() if len(p) > 2]
        if not partes:
            return self.nome_de_tratamento[:2].upper()
        return (partes[0][0] + (partes[-1][0] if len(partes) > 1 else '')).upper()

    @property
    def cpf_formatado(self) -> str:
        return formatar_cpf(self.cpf)

    @property
    def valor_efetivo(self) -> Decimal:
        """O valor do paciente, caindo no padrão do consultório se vazio."""
        if self.valor_sessao is not None:
            return self.valor_sessao
        return self.psicologo.valor_sessao_padrao

    @property
    def e_menor_de_idade(self) -> bool:
        if not self.data_nascimento:
            return False
        from core.datas import idade_em_anos
        return idade_em_anos(self.data_nascimento) < 18


PARENTESCOS = [
    ('mae', 'Mãe'), ('pai', 'Pai'), ('avo', 'Avó ou avô'),
    ('tutor', 'Tutor ou guardião'), ('outro', 'Outro'),
]


class ResponsavelLegal(ModeloDoPsicologo):
    """Quem responde por um paciente menor de idade.

    É FK e não 1:1 de propósito: mãe e pai podem estar ambos cadastrados, e a
    clínica precisa saber com quem falar.
    """

    paciente = models.ForeignKey(
        Paciente, on_delete=models.CASCADE,
        verbose_name='paciente', related_name='responsaveis')
    nome = models.CharField('nome', max_length=150)
    parentesco = models.CharField(
        'parentesco', max_length=10, choices=PARENTESCOS, default='mae')
    cpf = models.CharField('CPF', max_length=14, blank=True, validators=[validar_cpf])
    telefone = models.CharField('telefone', max_length=20, blank=True)
    email = models.EmailField('e-mail', blank=True)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'responsavel_legal'
        verbose_name = 'responsável legal'
        verbose_name_plural = 'responsáveis legais'
        ordering = ['nome']

    def __str__(self):
        return f'{self.nome} ({self.get_parentesco_display()})'

    @property
    def cpf_formatado(self) -> str:
        return formatar_cpf(self.cpf)
