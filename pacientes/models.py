"""Pacientes do psicólogo e o vínculo terapêutico (o caso).

O que é da **pessoa** — dados pessoais, responsável, contato de emergência —
mora em `Paciente`. O que é do **vínculo** — quem participa, quem paga, quanto
e como se cobra, como terminou — mora em `Caso`. Agenda e financeiro apontam
para o caso; prontuário e documentos, para o paciente.
"""

from calendar import monthrange
from collections import namedtuple
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.urls import reverse
from django.utils import timezone

from core.datas import hoje
from auditoria.api import Auditado
from core.enderecos import UFS, formatar_cep, no_brasil, validar_cep, validar_telefone
from core.models import GerenciadorComEscopo, ModeloDoPsicologo, QuerySetComEscopo
from core.validadores import apenas_digitos, formatar_cpf, validar_cpf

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

ESTADOS_CIVIS = [
    ('solteiro', 'Solteiro(a)'),
    ('casado', 'Casado(a)'),
    ('uniao_estavel', 'União estável'),
    ('separado', 'Separado(a)'),
    ('divorciado', 'Divorciado(a)'),
    ('viuvo', 'Viúvo(a)'),
]

TIPOS_DE_CASO = [
    ('individual', 'Individual'),
    ('casal', 'Casal'),
    ('familia', 'Família'),
    ('grupo', 'Grupo'),
]

# Tons usados nos avatares. A cor é decorativa: a identificação vem sempre do
# nome escrito ao lado.
CORES_AVATAR = [
    '#008f8f', '#B85A40', '#2E9E8F', '#E07A5F',
    '#14564E', '#c97a2a', '#1A7A6D', '#3cbbab',
]


def cor_do_nome(nome: str) -> str:
    return CORES_AVATAR[sum(nome.encode()) % len(CORES_AVATAR)]


def iniciais_de(nome: str) -> str:
    partes = [p for p in nome.split() if len(p) > 2]
    if not partes:
        return nome[:2].upper()
    return (partes[0][0] + (partes[-1][0] if len(partes) > 1 else '')).upper()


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


class Paciente(Auditado, ModeloDoPsicologo):
    nome_completo = models.CharField('nome completo', max_length=150)
    nome_social = models.CharField('nome social', max_length=150, blank=True)
    usa_nome_social = models.BooleanField('usa nome social', default=False)

    cpf = models.CharField('CPF', max_length=14, blank=True, validators=[validar_cpf])
    rg = models.CharField('RG', max_length=20, blank=True)
    documento_estrangeiro = models.CharField(
        'documento (estrangeiro)', max_length=40, blank=True,
        help_text='Passaporte ou RNM, para quem não tem CPF.')
    data_nascimento = models.DateField('data de nascimento', null=True, blank=True)
    genero = models.CharField('gênero', max_length=30, blank=True)
    estado_civil = models.CharField(
        'estado civil', max_length=15, choices=ESTADOS_CIVIS, blank=True)
    profissao = models.CharField('profissão', max_length=120, blank=True)

    # Telefones e CEP são conferidos em `clean()`, e não no campo: o formato
    # depende do país.
    email = models.EmailField('e-mail', blank=True)
    celular = models.CharField('celular', max_length=20, blank=True)
    telefone = models.CharField('telefone', max_length=20, blank=True)

    cep = models.CharField('CEP', max_length=12, blank=True)
    logradouro = models.CharField('logradouro', max_length=150, blank=True)
    numero = models.CharField('número', max_length=20, blank=True)
    complemento = models.CharField('complemento', max_length=80, blank=True)
    bairro = models.CharField('bairro', max_length=80, blank=True)
    cidade = models.CharField('cidade', max_length=80, blank=True)
    uf = models.CharField('estado', max_length=2, choices=UFS, blank=True)
    pais = models.CharField('país', max_length=60, blank=True, default='Brasil')
    # A UF é a lista fechada dos estados brasileiros; quem mora fora escreve
    # o estado ou a província à mão.
    estado_exterior = models.CharField(
        'estado ou província', max_length=60, blank=True,
        help_text='Só para endereço fora do Brasil.')

    # Texto livre, e não um catálogo: o psicólogo não prescreve, registra o
    # que o paciente relata usar.
    medicamento = models.TextField('medicamento em uso', blank=True)
    data_primeira_sessao = models.DateField(
        'data da primeira sessão', null=True, blank=True)

    modalidade = models.CharField(
        'modalidade', max_length=12, choices=MODALIDADES, default='presencial')
    status = models.CharField('status', max_length=10, choices=STATUS, default='ativo')
    grupo = models.ForeignKey(
        Grupo, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='grupo', related_name='pacientes')

    observacoes = models.TextField('observações', max_length=400, blank=True)
    cor_avatar = models.CharField('cor do avatar', max_length=7, blank=True)
    data_cadastro = models.DateField('data do cadastro', auto_now_add=True)

    # Lembretes por WhatsApp. As duas mensagens nascem ligadas, mas nada sai
    # sem o consentimento registrado: esse o sistema nunca marca sozinho —
    # quem atesta que o paciente consentiu é o psicólogo, controlador do dado
    # (LGPD).
    whatsapp_lembrete_sessao = models.BooleanField(
        'lembrete de sessão por WhatsApp', default=True)
    whatsapp_aviso_pagamento = models.BooleanField(
        'aviso de pagamento por WhatsApp', default=True)
    whatsapp_antecedencia_horas = models.PositiveSmallIntegerField(
        'antecedência do lembrete (horas)', default=24,
        validators=[MinValueValidator(1), MaxValueValidator(168)])
    whatsapp_consentimento_em = models.DateField(
        'consentimento para WhatsApp em', null=True, blank=True,
        help_text='Data em que o paciente consentiu receber lembretes.')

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

    def clean(self):
        """Telefone e CEP seguem o formato do país (ver `core/enderecos.py`)."""
        erros = {}
        for campo, validar in (('celular', validar_telefone),
                               ('telefone', validar_telefone), ('cep', validar_cep)):
            try:
                validar(getattr(self, campo), self.pais)
            except ValidationError as erro:
                erros[campo] = erro
        if erros:
            raise ValidationError(erros)
        if no_brasil(self.pais):
            # Só os números, como o CPF: '30140-071' e '30140071' são o mesmo.
            self.cep = apenas_digitos(self.cep)
            self.estado_exterior = ''
        else:
            self.uf = ''

    def save(self, *args, **kwargs):
        if not self.cor_avatar:
            # Determinístico pelo nome: o mesmo paciente mantém a mesma cor
            # entre ambientes, o que evita "mudou de cor" ser lido como bug.
            self.cor_avatar = cor_do_nome(self.nome_completo)
        novo = self._state.adding
        with transaction.atomic():
            super().save(*args, **kwargs)
            if novo:
                # Todo paciente tem um caso individual, criado em silêncio: é
                # o que dá um caminho só para agenda e cobrança, e deixa a
                # mesma pessoa entrar depois num casal sem migrar nada.
                caso = Caso.todos.create(psicologo_id=self.psicologo_id)
                Participacao.todos.create(
                    psicologo_id=self.psicologo_id, caso=caso, paciente=self)
                CondicaoDeCobranca.todos.create(
                    psicologo_id=self.psicologo_id, caso=caso,
                    vigente_desde=hoje())

    @property
    def caso_individual(self):
        return Caso.todos.get(tipo='individual', participacoes__paciente=self)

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
        return iniciais_de(self.nome_de_tratamento)

    @property
    def cpf_formatado(self) -> str:
        return formatar_cpf(self.cpf)

    @property
    def endereco_em_uma_linha(self) -> str:
        """Pula o que estiver vazio; o país só aparece quando não é o Brasil."""
        rua = ', '.join(p for p in [self.logradouro, self.numero] if p)
        cidade = ' - '.join(p for p in [self.cidade, self.uf or self.estado_exterior] if p)
        pais = '' if no_brasil(self.pais) else self.pais
        partes = [rua, self.complemento, self.bairro, cidade, formatar_cep(self.cep), pais]
        return ' · '.join(p for p in partes if p)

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


class ResponsavelLegal(Auditado, ModeloDoPsicologo):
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

    def auditoria_titular(self):
        return self.paciente

    def __str__(self):
        return f'{self.nome} ({self.get_parentesco_display()})'

    @property
    def cpf_formatado(self) -> str:
        return formatar_cpf(self.cpf)


class ContatoDeEmergencia(Auditado, ModeloDoPsicologo):
    """Quem avisar se algo acontecer com o paciente. Até dois por paciente.

    Não é responsável legal nem pagador: é um nome e um telefone, para uma
    situação de risco.
    """

    paciente = models.ForeignKey(
        Paciente, on_delete=models.CASCADE,
        verbose_name='paciente', related_name='contatos_de_emergencia')
    nome = models.CharField('nome', max_length=150)
    parentesco = models.CharField(
        'parentesco', max_length=60, blank=True, help_text='Mãe, irmão, amiga…')
    telefone = models.CharField('telefone', max_length=20)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'contato_de_emergencia'
        verbose_name = 'contato de emergência'
        verbose_name_plural = 'contatos de emergência'
        ordering = ['pk']

    def auditoria_titular(self):
        return self.paciente

    def __str__(self):
        return f'{self.nome} ({self.parentesco})' if self.parentesco else self.nome



# ──────────────────────────────────────────────────────────────────────────
# O caso: o vínculo terapêutico
# ──────────────────────────────────────────────────────────────────────────

Pagador = namedtuple('Pagador', 'nome cpf email')


class QuerySetDeCaso(QuerySetComEscopo):
    def abertos(self):
        """Em atendimento: sem desfecho à espera de retomada."""
        encerrado = Desfecho.todos.filter(
            caso=models.OuterRef('pk'), retomado_em__isnull=True)
        return self.filter(~models.Exists(encerrado))

    def coletivos(self):
        return self.exclude(tipo='individual')

    def do_paciente(self, paciente):
        return self.filter(participacoes__paciente=paciente)

    def com_participantes(self):
        return self.prefetch_related('participacoes__paciente')


class GerenciadorDeCaso(GerenciadorComEscopo):
    def do(self, psicologo):
        return QuerySetDeCaso(self.model, using=self._db).do(psicologo)


class Caso(Auditado, ModeloDoPsicologo):
    """O vínculo terapêutico — de 1 a N pacientes.

    Uma forma só no banco, duas na tela: o caso individual nasce junto com o
    paciente e nunca aparece com esse nome; a palavra "atendimento" só surge
    para quem atende casal, família ou grupo. Sessão, conta a receber e
    recebimento apontam para cá, e é isso que deixa uma sessão de casal ser
    **uma** sessão e gerar **uma** conta.
    """

    tipo = models.CharField(
        'tipo', max_length=10, choices=TIPOS_DE_CASO, default='individual')
    nome = models.CharField(
        'nome', max_length=120, blank=True,
        help_text='Como você chama este atendimento. Ex.: "Maria e João".')

    # Quem paga é eixo diferente de quem é atendido: o pai pelo filho, um
    # cônjuge pelo casal. É um participante **ou** alguém de fora, nunca os
    # dois. Vazio: paga o próprio paciente (o primeiro participante).
    pagador_paciente = models.ForeignKey(
        Paciente, on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='pagador (participante)', related_name='casos_que_paga')
    pagador_nome = models.CharField('nome do pagador', max_length=150, blank=True)
    pagador_cpf = models.CharField(
        'CPF do pagador', max_length=14, blank=True, validators=[validar_cpf])
    pagador_email = models.EmailField('e-mail do pagador', blank=True)

    objetos = GerenciadorDeCaso()
    todos = models.Manager()

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'caso'
        verbose_name = 'atendimento'
        verbose_name_plural = 'atendimentos'
        ordering = ['pk']
        indexes = [models.Index(fields=['psicologo', 'tipo'])]

    def __str__(self):
        return self.rotulo

    def clean(self):
        if self.pagador_paciente_id and (self.pagador_nome or self.pagador_cpf):
            raise ValidationError(
                'O pagador é um participante ou uma pessoa de fora, não os dois.')
        if self.pagador_cpf and not self.pagador_nome:
            raise ValidationError({'pagador_nome': 'Informe o nome de quem paga.'})

    # ── Quem participa ────────────────────────────────────────────────────

    @property
    def pacientes(self) -> list:
        """Os participantes, na ordem em que entraram. Aproveita o
        `prefetch_related` de `com_participantes()`."""
        return [p.paciente for p in self.participacoes.all()]

    @property
    def individual(self) -> bool:
        return self.tipo == 'individual'

    @property
    def titular(self):
        """O paciente do caso individual; no coletivo, o primeiro a entrar."""
        return self.pacientes[0]

    @property
    def rotulo(self) -> str:
        """O que a agenda e o financeiro escrevem. No individual é o rótulo do
        paciente — "(On) Fulano" —, e ninguém vê que existe um caso."""
        if self.individual:
            return self.titular.rotulo
        return self.nome or ' e '.join(p.nome_de_tratamento for p in self.pacientes)

    @property
    def nome_de_tratamento(self) -> str:
        return self.titular.nome_de_tratamento if self.individual else self.rotulo

    @property
    def iniciais(self) -> str:
        return self.titular.iniciais if self.individual else iniciais_de(self.rotulo)

    @property
    def cor_avatar(self) -> str:
        return self.titular.cor_avatar if self.individual else cor_do_nome(self.rotulo)

    @property
    def modalidade(self) -> str:
        return self.titular.modalidade

    def get_absolute_url(self) -> str:
        if self.individual:
            return reverse('ficha_paciente', args=[self.titular.pk])
        return reverse('ficha_caso', args=[self.pk])

    @property
    def pagador(self) -> Pagador:
        if self.pagador_nome:
            return Pagador(self.pagador_nome, self.pagador_cpf, self.pagador_email)
        quem = self.pagador_paciente or self.titular
        return Pagador(quem.nome_completo, quem.cpf, quem.email)

    # ── Cobrança ──────────────────────────────────────────────────────────

    def condicao_em(self, dia: date = None):
        """A condição de cobrança que valia num dia — por padrão, hoje."""
        dia = dia or hoje()
        condicoes = sorted(self.condicoes.all(), key=lambda c: c.vigente_desde)
        vigentes = [c for c in condicoes if c.vigente_desde <= dia]
        # Antes da primeira condição vale a primeira: ela é o combinado desde
        # o começo, e sessão lançada com data passada não fica sem preço.
        return vigentes[-1] if vigentes else (condicoes[0] if condicoes else None)

    def valor_da_sessao(self, dia: date = None) -> Decimal:
        """O combinado, caindo no padrão do consultório se vazio (P11)."""
        condicao = self.condicao_em(dia)
        if condicao is not None and condicao.valor is not None:
            return condicao.valor
        return self.psicologo.valor_sessao_padrao

    def e_mensalista(self, dia: date = None) -> bool:
        condicao = self.condicao_em(dia)
        return condicao is not None and condicao.modelo == 'mensalidade'

    def vencimento_para(self, referencia: date) -> date:
        """Mensalista vence no dia combinado; por sessão vence no dia dela."""
        condicao = self.condicao_em(referencia)
        if condicao is None or condicao.modelo != 'mensalidade' or not condicao.dia_vencimento:
            return referencia
        ultimo = monthrange(referencia.year, referencia.month)[1]
        return referencia.replace(day=min(condicao.dia_vencimento, ultimo))

    # ── Encerramento ──────────────────────────────────────────────────────

    @property
    def desfecho_aberto(self):
        """O desfecho ainda não retomado — é o que faz o caso estar encerrado."""
        return next((d for d in self.desfechos.all() if d.retomado_em is None), None)

    @property
    def encerrado(self) -> bool:
        return self.desfecho_aberto is not None


class Participacao(Auditado, ModeloDoPsicologo):
    """Um paciente dentro de um caso.

    Tabela de junção **com dono**, e não o `ManyToManyField` automático: a
    tabela automática não teria `psicologo_id`, e portanto ficaria fora do
    isolamento por linha.
    """

    caso = models.ForeignKey(
        Caso, on_delete=models.CASCADE,
        verbose_name='atendimento', related_name='participacoes')
    paciente = models.ForeignKey(
        Paciente, on_delete=models.PROTECT,
        verbose_name='paciente', related_name='participacoes')

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'participacao'
        verbose_name = 'participação'
        verbose_name_plural = 'participações'
        ordering = ['pk']
        constraints = [
            models.UniqueConstraint(
                fields=['caso', 'paciente'], name='paciente_uma_vez_por_caso',
                violation_error_message='Este paciente já participa do atendimento.'),
        ]

    def auditoria_titular(self):
        return self.caso

    def __str__(self):
        return f'{self.paciente} em {self.caso_id}'



class CondicaoDeCobranca(Auditado, ModeloDoPsicologo):
    """Quanto e como um caso é cobrado, **a partir de uma data**.

    Com vigência, e nunca sobrescrita: conta já gerada pode ter recebimento em
    cima, e reescrever a condição que a originou desfaria a conta. Trocar o
    combinado é abrir uma condição nova.
    """

    caso = models.ForeignKey(
        Caso, on_delete=models.CASCADE,
        verbose_name='atendimento', related_name='condicoes')
    modelo = models.CharField(
        'modelo de cobrança', max_length=12,
        choices=MODELOS_COBRANCA, default='por_sessao')
    valor = models.DecimalField(
        'valor', max_digits=10, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal('0'))],
        help_text='Em branco usa o valor padrão do consultório.')
    dia_vencimento = models.PositiveSmallIntegerField(
        'dia do vencimento', null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(31)],
        help_text='Usado na mensalidade. Em mês mais curto, vale o último dia.')
    vigente_desde = models.DateField('vale a partir de')

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'condicao_de_cobranca'
        verbose_name = 'condição de cobrança'
        verbose_name_plural = 'condições de cobrança'
        ordering = ['-vigente_desde']
        constraints = [
            models.UniqueConstraint(
                fields=['caso', 'vigente_desde'], name='uma_condicao_por_data'),
        ]

    def auditoria_titular(self):
        return self.caso

    def __str__(self):
        return f'{self.get_modelo_display()} desde {self.vigente_desde:%d/%m/%Y}'

    def clean(self):
        if self.modelo == 'mensalidade' and not self.dia_vencimento:
            raise ValidationError(
                {'dia_vencimento': 'Informe o dia do vencimento para cobrança mensal.'})


TIPOS_DE_DESFECHO = [
    ('alta', 'Alta'),
    ('desistencia', 'Desistência'),
    ('encaminhamento', 'Encaminhamento'),
    ('interrupcao', 'Interrupção pelo psicólogo'),
]
INICIATIVAS = [('paciente', 'Do paciente'), ('psicologo', 'Do psicólogo')]

# Os dois tipos que já dizem de quem partiu. Alta e encaminhamento podem vir
# de qualquer lado.
INICIATIVA_DO_TIPO = {'desistencia': 'paciente', 'interrupcao': 'psicologo'}


class Desfecho(Auditado, ModeloDoPsicologo):
    """Como um atendimento terminou — e, se o paciente voltou, quando.

    Do **caso**, não do paciente: num casal, o desfecho é do atendimento
    inteiro. Um caso pode ter vários ao longo dos anos — alta, retorno, nova
    alta —, mas só um em aberto, que é o que o faz contar como encerrado.
    """

    # `PROTECT`: o desfecho é histórico que os relatórios usam.
    caso = models.ForeignKey(
        Caso, on_delete=models.PROTECT,
        verbose_name='atendimento', related_name='desfechos')
    tipo = models.CharField('desfecho', max_length=15, choices=TIPOS_DE_DESFECHO)
    iniciativa = models.CharField('iniciativa', max_length=10, choices=INICIATIVAS)
    data = models.DateField('data')
    motivo = models.TextField('motivo', blank=True)
    retomado_em = models.DateField('retomado em', null=True, blank=True)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'desfecho'
        verbose_name = 'desfecho'
        verbose_name_plural = 'desfechos'
        ordering = ['-data', '-pk']
        constraints = [
            models.UniqueConstraint(
                fields=['caso'], condition=models.Q(retomado_em__isnull=True),
                name='um_desfecho_em_aberto_por_caso',
                violation_error_message='Este atendimento já está encerrado.'),
            models.CheckConstraint(
                condition=models.Q(retomado_em__isnull=True)
                | models.Q(retomado_em__gte=models.F('data')),
                name='retomada_nao_antes_do_desfecho'),
        ]

    def auditoria_titular(self):
        return self.caso

    def __str__(self):
        return f'{self.get_tipo_display()} em {self.data:%d/%m/%Y}'

    def clean(self):
        if self.data and self.data > hoje():
            raise ValidationError({'data': 'O encerramento não pode ter data futura.'})
        esperada = INICIATIVA_DO_TIPO.get(self.tipo)
        if esperada and self.iniciativa and self.iniciativa != esperada:
            raise ValidationError({'iniciativa': (
                f'{self.get_tipo_display()} é sempre '
                f'{dict(INICIATIVAS)[esperada].lower()}.')})


# ──────────────────────────────────────────────────────────────────────────
# O link para o paciente se cadastrar sozinho
# ──────────────────────────────────────────────────────────────────────────

class ConviteDeCadastro(ModeloDoPsicologo):
    """O link que o psicólogo manda para o paciente preencher o próprio cadastro.

    **O convite é uma sala de espera, e não um atalho para dentro do sistema.**
    Quem abre o link é anônimo e corre sob o papel da web, que não alcança
    tabela clínica nenhuma. O que ele preenche fica **aqui**, em `respostas`,
    e só vira paciente quando o psicólogo — autenticado — revisa e salva. Link
    vazado não cria paciente, não lê paciente e não revela nada além do nome
    de quem convidou.

    - **Só o hash do token é guardado.** O link aparece uma vez, na hora de
      gerar; quem lê o banco não o reconstrói.
    - **Uso único e com validade.** Respondido, o link morre. Sem resposta,
      expira.
    - **Sem cópia sobrando.** Ao virar paciente, `respostas` é esvaziado.
    - No banco, o papel da web enxerga **uma linha**: a do token que a
      requisição apresentou (ver a migration de RLS do convite).

    Não é `Auditado`: a trilha é gravada pelo papel da aplicação, que o
    visitante anônimo não tem. O que interessa auditar — a criação do
    paciente — acontece depois, pelo psicólogo.
    """

    token_hash = models.CharField('hash do token', max_length=64, unique=True, editable=False)
    rotulo = models.CharField(
        'para quem é', max_length=120, blank=True,
        help_text='Só para você reconhecer o link na lista. O paciente não vê.')
    expira_em = models.DateTimeField('expira em')
    respondido_em = models.DateTimeField('respondido em', null=True, blank=True)
    respostas = models.JSONField('respostas', default=dict, blank=True)
    aceito_em = models.DateTimeField('cadastrado em', null=True, blank=True)
    paciente = models.ForeignKey(
        Paciente, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='paciente', related_name='convites_de_cadastro')

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'convite_de_cadastro'
        verbose_name = 'convite de cadastro'
        verbose_name_plural = 'convites de cadastro'
        ordering = ['-criado_em']

    def __str__(self):
        return f'Convite {self.pk} · {self.situacao}'

    @property
    def situacao(self) -> str:
        if self.aceito_em is not None:
            return 'cadastrado'
        if self.respondido_em is not None:
            return 'respondido'
        return 'expirado' if self.expira_em <= timezone.now() else 'aguardando'

    @property
    def nome_informado(self) -> str:
        return self.respostas.get('nome_completo', '')
