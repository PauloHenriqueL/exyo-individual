"""O psicólogo — usuário e tenant ao mesmo tempo.

P1 fechou mono-usuário e P4 escolheu `AbstractUser` em vez de `User` + perfil:
como só existe um tipo de gente no sistema, separar em duas tabelas seria um join
em toda query e uma ambiguidade permanente sobre quem é o tenant.

P11 trouxe os padrões do consultório para cá como colunas, em vez de uma tabela
`PerfilProfissional` 1:1 que nunca teria mais de uma linha.
"""

from datetime import time
from decimal import Decimal

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from core.datas import hoje
from auditoria.api import Auditado
from core.models import ModeloDoPsicologo
from core.validadores import formatar_cpf, validar_cpf

from . import abordagens as catalogo


class GerenciadorDePsicologo(BaseUserManager):
    """Cria usuários por e-mail, já que não existe `username`."""

    use_in_migrations = True

    def _criar(self, email, password, **extras):
        if not email:
            raise ValueError('O e-mail é obrigatório.')
        psicologo = self.model(email=self.normalize_email(email), **extras)
        psicologo.set_password(password)
        psicologo.save(using=self._db)
        return psicologo

    def create_user(self, email, password=None, **extras):
        extras.setdefault('is_staff', False)
        extras.setdefault('is_superuser', False)
        return self._criar(email, password, **extras)

    def create_superuser(self, email, password=None, **extras):
        extras.setdefault('is_staff', True)
        extras.setdefault('is_superuser', True)
        if not extras['is_staff'] or not extras['is_superuser']:
            raise ValueError('Superusuário precisa de is_staff e is_superuser.')
        return self._criar(email, password, **extras)


DIAS_DA_SEMANA = [
    (0, 'Segunda-feira'), (1, 'Terça-feira'), (2, 'Quarta-feira'),
    (3, 'Quinta-feira'), (4, 'Sexta-feira'), (5, 'Sábado'), (6, 'Domingo'),
]


validar_crp = RegexValidator(
    r'^\d{2}/\d{4,6}$',
    'Informe o CRP no formato região/número, por exemplo 04/12345.',
)

CRP_UNICO = 'crp_unico_quando_preenchido'
CRP_REPETIDO = 'Já existe uma conta com este CRP.'


class Psicologo(AbstractUser):
    # Sem `username`: quem identifica é o e-mail.
    username = None
    first_name = None
    last_name = None

    email = models.EmailField('e-mail', unique=True)
    # A conta nasce só com e-mail, senha e CRP (ADR-094); nome, CPF e telefone
    # chegam no quiz. Por isso o banco aceita o nome vazio — quem o torna
    # obrigatório são as telas que o gravam.
    nome_completo = models.CharField('nome completo', max_length=150, blank=True)
    crp = models.CharField(
        'CRP', max_length=12, blank=True, validators=[validar_crp],
        help_text='Formato região/número, por exemplo 04/12345.',
    )
    cpf = models.CharField('CPF', max_length=14, blank=True, validators=[validar_cpf])
    telefone = models.CharField('telefone', max_length=20, blank=True)
    foto = models.ImageField('foto', upload_to='psicologos/', blank=True, null=True)

    # Endereço de atendimento. Como é um por psicólogo, são colunas e não uma
    # tabela 1:1 que nunca teria mais de uma linha — mesma lógica da P11.
    cep = models.CharField('CEP', max_length=9, blank=True)
    logradouro = models.CharField('logradouro', max_length=150, blank=True)
    numero = models.CharField('número', max_length=20, blank=True)
    complemento = models.CharField('complemento', max_length=80, blank=True)
    bairro = models.CharField('bairro', max_length=80, blank=True)
    cidade = models.CharField('cidade', max_length=80, blank=True)
    uf = models.CharField('UF', max_length=2, blank=True)

    # Padrões do consultório (P11 e P17). Uma sessão nova herda daqui quando o
    # paciente não define valor próprio.
    valor_sessao_padrao = models.DecimalField(
        'valor padrão da sessão', max_digits=10, decimal_places=2,
        default=Decimal('0.00'),
    )
    duracao_sessao_padrao = models.PositiveSmallIntegerField(
        'duração padrão da sessão (min)', default=50,
    )
    cobrar_falta = models.BooleanField(
        'cobrar sessão em que o paciente falta', default=True,
        help_text='Falta gera conta a receber; cancelamento nunca gera.',
    )

    # Como atende (ADR-107). Abordagens e outras áreas são listas de códigos
    # do catálogo fechado (`contas.abordagens`); quem não está na lista marca
    # OUTRA e escreve no campo ao lado. O texto montado (`abordagem_descrita`)
    # entra no prompt da síntese do prontuário (P41).
    abordagens = models.JSONField('abordagens', default=list, blank=True)
    abordagem_outra = models.CharField('qual abordagem', max_length=120, blank=True)
    outras_areas = models.JSONField('outras áreas de atuação', default=list, blank=True)
    area_outra = models.CharField('qual área', max_length=120, blank=True)
    atende_online = models.BooleanField('atende online', default=False)
    atende_presencial = models.BooleanField('atende presencialmente', default=True)

    nome_clinica = models.CharField(
        'nome da clínica ou consultório', max_length=150, blank=True)
    telefone_clinica = models.CharField('telefone da clínica', max_length=20, blank=True)

    # A síntese manda o relato da sessão a um serviço de fora (OpenAI). Nasce
    # ligada (o quiz já mostra marcado, com a explicação de que o texto vai à
    # OpenAI, e quem não quiser desmarca ali ou em Configurações). Desligada, o
    # registro é escrito à mão.
    usa_ia_no_prontuario = models.BooleanField(
        'escrita assistida no registro de sessão', default=True)

    # Lembretes por WhatsApp. `whatsapp_ligado` é o interruptor-mestre da
    # conta: desligado, nada sai — nem para o psicólogo, nem para os pacientes
    # dele. Os avisos são independentes, cada um com o seu horário. Tudo nasce
    # ligado: o que segura a mensagem ao paciente é o consentimento dele.
    whatsapp_ligado = models.BooleanField('lembretes por WhatsApp ligados', default=True)
    whatsapp_confirmacoes = models.BooleanField(
        'receber as confirmações dos pacientes', default=True)
    whatsapp_agenda_manha = models.BooleanField('resumo da agenda toda manhã', default=True)
    whatsapp_agenda_manha_hora = models.TimeField(
        'horário do resumo da manhã', default=time(7, 0))
    whatsapp_pendencias_semana = models.BooleanField(
        'resumo das pendências toda semana', default=True)
    whatsapp_pendencias_dia = models.PositiveSmallIntegerField(
        'dia do resumo semanal', default=0, choices=DIAS_DA_SEMANA)
    whatsapp_pendencias_hora = models.TimeField(
        'horário do resumo semanal', default=time(8, 0))

    # P36: o que vai escrito no evento. O padrão é discreto porque o
    # calendário mora na conta Google dele e ele pode compartilhar aquela
    # agenda com quem quiser, sem nos avisar. Quem quiser o nome do paciente
    # ali escolhe explicitamente.
    formato_titulo_evento = models.CharField(
        'formato do título no Google', max_length=80, default='Consulta',
        blank=True,
        help_text=(
            'Use {paciente} para o nome completo e {iniciais} para as iniciais. '
            'O padrão, "Consulta", não revela quem é atendido.'
        ),
    )

    # Calendário dele na nossa conta Google (P31/P33: um por psicólogo).
    # Vazio significa "ainda não provisionado" — a agenda interna funciona
    # igual, só não espelha.
    google_calendar_id = models.CharField(
        'ID do calendário no Google', max_length=200, blank=True,
    )

    # Vazio: a conta existe, mas o quiz de cadastro não terminou, e o sistema
    # leva o psicólogo de volta a ele antes de qualquer tela. O padrão é
    # "concluído agora" porque conta criada por código — comando, semente,
    # admin, teste — já informa tudo de uma vez; só a tela de criar conta
    # grava vazio, e é ela que tem o quiz logo em seguida.
    quiz_concluido_em = models.DateTimeField(
        'cadastro concluído em', null=True, blank=True, default=timezone.now)
    # O tour de boas-vindas aparece uma vez, no primeiro painel (ADR-138).
    boas_vindas_vistas_em = models.DateTimeField(
        'boas-vindas vistas em', null=True, blank=True)

    criado_em = models.DateTimeField('criado em', auto_now_add=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['nome_completo']

    objects = GerenciadorDePsicologo()

    class Meta:
        db_table = 'psicologo'
        verbose_name = 'psicólogo'
        verbose_name_plural = 'psicólogos'
        ordering = ['nome_completo']
        constraints = [
            # Um CRP, uma conta — e um teste grátis por CRP. Condicional
            # porque conta criada por comando pode nascer sem ele.
            models.UniqueConstraint(
                fields=['crp'], condition=~Q(crp=''), name=CRP_UNICO,
                violation_error_code='unique', violation_error_message=CRP_REPETIDO),
        ]

    def __str__(self):
        return self.nome_completo or self.email

    # ------------------------------------------------------------------
    # Portão de funcionalidade (P37, ASS-04)
    #
    # Uma função só decide o que a conta libera. `if plano == 'pro'` espalhado
    # pelo código é o que transforma mudança comercial em refactor — por isso
    # todo caminho (view, template, serviço) pergunta aqui.
    #
    # No piloto não existe `Plano`: P16 tirou assinatura do escopo e P37
    # decidiu que PF/PJ é **natureza da conta**, não plano. Quando a cobrança
    # entrar, é o corpo destes dois métodos que muda — nenhum chamador.
    # ------------------------------------------------------------------

    def pode(self, chave: str) -> bool:
        """A conta libera esta funcionalidade?

        Chave desconhecida levanta erro em vez de devolver `False`: um `pode`
        com nome errado silenciosamente negando acesso é um bug que só aparece
        como "sumiu o botão", e ninguém acha.
        """
        if chave not in CAPACIDADES:
            raise ValueError(
                f'Capacidade desconhecida: {chave!r}. '
                f'Conhecidas: {", ".join(sorted(CAPACIDADES))}.'
            )
        if chave == 'nfse':
            perfil = self.perfil_fiscal
            return perfil is not None and perfil.pode_emitir
        return False

    def consumir(self, chave: str, quantidade: int = 1) -> bool:
        """Debita `quantidade` da cota e diz se a operação pode seguir.

        Existe agora porque a N4 definiu planos com **cota**, e cota é número,
        não booleano — quem chamar hoje já chama com a forma final. No piloto
        não há o que debitar: sempre autoriza, contanto que a capacidade esteja
        liberada. O registro de consumo nasce junto com o primeiro plano pago.
        """
        return self.pode(chave)

    # ------------------------------------------------------------------
    # Perfil fiscal (P24, P37)
    # ------------------------------------------------------------------

    def perfil_fiscal_em(self, data):
        """O perfil vigente numa data — **não** "o perfil atual".

        Quem vira PJ no meio do ano precisa de Carnê-Leão no primeiro semestre e
        DAS no segundo. Documento fiscal resolve o perfil pela data de
        competência dele, nunca pelo estado de hoje, senão o upgrade reescreve o
        passado (`complicacoes.md` F8).
        """
        return (
            PerfilFiscal.todos
            .filter(psicologo_id=self.pk, vigencia_inicio__lte=data)
            .filter(Q(vigencia_fim__isnull=True) | Q(vigencia_fim__gte=data))
            .first()
        )

    @property
    def perfil_fiscal(self):
        """Atalho para o perfil de hoje. Pode ser `None`: conta sem perfil
        definido não emite nada, que é o padrão seguro."""
        return self.perfil_fiscal_em(hoje())

    @property
    def cadastro_completo(self) -> bool:
        return self.quiz_concluido_em is not None

    @property
    def abordagem_descrita(self) -> str:
        """A abordagem como texto, para o prompt da síntese e os documentos."""
        return catalogo.descrever(self.abordagens, catalogo.ABORDAGENS, self.abordagem_outra)

    @property
    def iniciais(self) -> str:
        partes = [p for p in self.nome_completo.split() if len(p) > 2]
        if not partes:
            return self.email[:2].upper()
        return (partes[0][0] + (partes[-1][0] if len(partes) > 1 else '')).upper()

    @property
    def crp_formatado(self) -> str:
        return f'CRP {self.crp}' if self.crp else ''

    @property
    def cpf_formatado(self) -> str:
        return formatar_cpf(self.cpf)

    @property
    def endereco_em_uma_linha(self) -> str:
        parte_rua = ', '.join(p for p in [self.logradouro, self.numero] if p)
        parte_cidade = ' - '.join(p for p in [self.cidade, self.uf] if p)
        return ' · '.join(p for p in [parte_rua, self.bairro, parte_cidade] if p)


class HorarioAtendimento(ModeloDoPsicologo):
    """Faixa de horário em que o psicólogo atende.

    Duas linhas no mesmo dia significam manhã e tarde — e o almoço é o buraco
    entre elas (P20). Isso define quais dias e horas a grade da agenda mostra e
    é a base do cálculo de ocupação.
    """

    dia_semana = models.PositiveSmallIntegerField('dia da semana', choices=DIAS_DA_SEMANA)
    inicio = models.TimeField('início')
    fim = models.TimeField('fim')

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'horario_atendimento'
        verbose_name = 'horário de atendimento'
        verbose_name_plural = 'horários de atendimento'
        ordering = ['dia_semana', 'inicio']

    def __str__(self):
        return f'{self.get_dia_semana_display()} {self.inicio:%H:%M}–{self.fim:%H:%M}'

    def clean(self):
        if self.inicio and self.fim and self.inicio >= self.fim:
            raise ValidationError({'fim': 'O fim precisa ser depois do início.'})

        if self.dia_semana is None or not self.inicio or not self.fim:
            return

        # Faixas do mesmo dia não podem se sobrepor: senão a grade duplicaria
        # horas e a ocupação passaria de 100%.
        conflitantes = (
            HorarioAtendimento.todos
            .filter(psicologo_id=self.psicologo_id, dia_semana=self.dia_semana)
            .exclude(pk=self.pk)
            .filter(inicio__lt=self.fim, fim__gt=self.inicio)
        )
        if conflitantes.exists():
            existente = conflitantes.first()
            raise ValidationError(
                f'Este horário se sobrepõe a {existente.inicio:%H:%M}–'
                f'{existente.fim:%H:%M}, já cadastrado neste dia.'
            )


# ----------------------------------------------------------------------
# Natureza fiscal da conta
# ----------------------------------------------------------------------

CAPACIDADES = {
    'nfse': 'Emitir NFS-e — exclusivo da conta PJ (P24).',
}
"""Chaves que `Psicologo.pode()` aceita.

Só entra aqui capacidade que **alguma feature existente consulta**. A cota de
transcrição de voz da N4, por exemplo, fica de fora até o prontuário por áudio
existir — chave que ninguém lê é o scaffolding especulativo que a P2 proibiu.
"""


class RegimeFiscal(models.TextChoices):
    PF = 'PF', 'Pessoa física'
    PJ = 'PJ', 'Pessoa jurídica'


class PerfilFiscalEncerrado(ValidationError):
    """Tentativa de reescrever ou apagar um regime que já deixou de valer."""


class PerfilFiscal(Auditado, ModeloDoPsicologo):
    """Sob que regime o psicólogo atendeu — **num período**, não hoje.

    Poderia ser uma coluna `regime` no `Psicologo`, e seria errado: no dia em
    que ele virasse PJ, o Carnê-Leão do primeiro semestre desapareceria do
    painel, porque o passado passaria a ser lido com o regime novo. É a mesma
    razão pela qual a P11 congela `Sessao.valor` na criação.

    Por isso o upgrade PF→PJ **encerra** um perfil e **abre** outro; nunca faz
    `UPDATE` no regime. Ver `contas/servicos.py::definir_regime_fiscal`.

    `vigencia_fim` é **inclusiva** — o último dia em que o regime valeu. `None`
    significa "ainda vigente".

    A sequência de perfis é o histórico de troca de regime (ADR-100). Perfil
    **encerrado** é passado: o regime e a vigência dele não se editam, e ele
    não se apaga. Os dados fiscais continuam editáveis — corrigir um CNPJ
    digitado errado não muda sob que regime o período foi apurado.
    """

    regime = models.CharField('regime', max_length=2, choices=RegimeFiscal)
    vigencia_inicio = models.DateField('vigente desde')
    vigencia_fim = models.DateField(
        'vigente até', null=True, blank=True,
        help_text='Último dia de vigência. Vazio significa que ainda vale.',
    )

    # ------------------------------------------------------------------
    # Dados de emissão — só fazem sentido no regime PJ (PJ-01).
    #
    # São colunas aqui, e não uma tabela `DadosDeEmissao` 1:1, pela mesma razão
    # da P11. E ficam no perfil, não no `Psicologo`, porque **também** têm
    # vigência: quem muda de município ou de alíquota não pode ver as notas
    # antigas serem relidas com os dados novos.
    #
    # O bloco tributário é dado, nunca constante. O `../hamilton-api/` tem ISS
    # zerado hardcoded porque a Allos é entidade imune; psicólogo PJ paga ISS,
    # e copiar aquele bloco emitiria nota errada (`complicacoes.md` F4).
    # ------------------------------------------------------------------

    cnpj = models.CharField('CNPJ', max_length=18, blank=True)
    razao_social = models.CharField('razão social', max_length=150, blank=True)
    inscricao_municipal = models.CharField(
        'inscrição municipal', max_length=30, blank=True)
    municipio = models.CharField('município', max_length=80, blank=True)
    uf = models.CharField('UF', max_length=2, blank=True)
    codigo_servico = models.CharField(
        'código de serviço municipal', max_length=20, blank=True,
        help_text='Varia por prefeitura. Psicologia costuma cair no item 4.16 '
                  'da LC 116/2003, mas o código é municipal.')
    aliquota_iss = models.DecimalField(
        'alíquota de ISS (%)', max_digits=5, decimal_places=2,
        null=True, blank=True,
        help_text='Entre 2% e 5%, conforme o município. Nunca deixe em zero '
                  'sem que a prefeitura confirme isenção.')
    regime_tributario = models.CharField(
        'regime tributário', max_length=30, blank=True,
        help_text='Simples Nacional, anexo III ou V conforme o fator R. '
                  'Psicologia é profissão regulamentada: não pode ser MEI.')

    # Só fica verdadeiro depois de uma emissão de teste bem-sucedida em
    # homologação (PJ-01). Primeira nota real dando erro é cancelamento.
    habilitado_em = models.DateTimeField(
        'habilitado para emitir em', null=True, blank=True)

    # ------------------------------------------------------------------
    # Deduções do carnê-leão que não vêm do livro caixa (regime PF).
    #
    # Ficam no perfil, e não no `Psicologo`, porque também têm vigência: quem
    # tem um filho em março não pode ver o imposto de janeiro recalculado com
    # o dependente novo.
    # ------------------------------------------------------------------

    dependentes = models.PositiveSmallIntegerField(
        'dependentes', default=0,
        help_text='Cada dependente reduz a base de cálculo mensal.')
    inss_mensal = models.DecimalField(
        'INSS mensal', max_digits=10, decimal_places=2, default=Decimal('0.00'),
        help_text='Contribuição previdenciária própria. Deduz da base, e não '
                  'entra no livro caixa — seria dedução em dobro.')
    pensao_mensal = models.DecimalField(
        'pensão alimentícia mensal', max_digits=10, decimal_places=2,
        default=Decimal('0.00'),
        help_text='Só a determinada em decisão judicial ou acordo homologado.')

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'perfil_fiscal'
        verbose_name = 'perfil fiscal'
        verbose_name_plural = 'perfis fiscais'
        ordering = ['-vigencia_inicio']

    def __str__(self):
        ate = f'{self.vigencia_fim:%d/%m/%Y}' if self.vigencia_fim else 'hoje'
        return f'{self.get_regime_display()} ({self.vigencia_inicio:%d/%m/%Y} a {ate})'

    @property
    def vigente(self) -> bool:
        return self.vigencia_fim is None

    @property
    def pode_emitir(self) -> bool:
        """PJ com cadastro completo e emissão de teste aprovada.

        O gargalo do módulo fiscal não é a API, é o psicólogo ter inscrição
        municipal, código de serviço e alíquota certos (F6). Por isso a
        habilitação é um estado conquistado, não um campo preenchido.
        """
        return bool(
            self.regime == RegimeFiscal.PJ
            and self.habilitado_em
            and self.cnpj
            and self.inscricao_municipal
            and self.codigo_servico
            and self.aliquota_iss is not None
        )

    def campos_faltando(self) -> list[str]:
        """O que ainda impede a habilitação, em português, para a tela."""
        exigidos = {
            'cnpj': 'CNPJ',
            'razao_social': 'razão social',
            'inscricao_municipal': 'inscrição municipal',
            'municipio': 'município',
            'codigo_servico': 'código de serviço municipal',
        }
        faltando = [rotulo for campo, rotulo in exigidos.items() if not getattr(self, campo)]
        if self.aliquota_iss is None:
            faltando.append('alíquota de ISS')
        return faltando

    def _encerrado_como(self) -> dict | None:
        """O regime e a vigência gravados, se o perfil já encerrou no banco."""
        return (PerfilFiscal.todos.filter(pk=self.pk, vigencia_fim__isnull=False)
                .values('regime', 'vigencia_inicio', 'vigencia_fim').first())

    def _recusar_mudanca_no_encerrado(self, update_fields=None) -> None:
        gravado = self._encerrado_como()
        if gravado is None:
            return
        escritos = gravado if update_fields is None else set(update_fields) & set(gravado)
        if any(gravado[campo] != getattr(self, campo) for campo in escritos):
            raise PerfilFiscalEncerrado(
                'Perfil fiscal encerrado é histórico: o regime e a vigência não se alteram.')

    def save(self, *args, **kwargs):
        if not self._state.adding:
            self._recusar_mudanca_no_encerrado(kwargs.get('update_fields'))
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self._encerrado_como() is not None:
            raise PerfilFiscalEncerrado('Perfil fiscal encerrado é histórico: não se apaga.')
        return super().delete(*args, **kwargs)

    def clean(self):
        # Também aqui, para o admin mostrar a recusa no formulário em vez de
        # estourar na gravação.
        if not self._state.adding:
            self._recusar_mudanca_no_encerrado()

        if (
            self.vigencia_inicio and self.vigencia_fim
            and self.vigencia_fim < self.vigencia_inicio
        ):
            raise ValidationError(
                {'vigencia_fim': 'O fim da vigência não pode ser antes do início.'}
            )

        if not self.vigencia_inicio:
            return

        # Dois perfis vigentes na mesma data tornariam "qual regime valia em X"
        # ambíguo — e é justamente essa pergunta que o documento fiscal faz.
        conflitantes = (
            PerfilFiscal.todos
            .filter(psicologo_id=self.psicologo_id)
            .exclude(pk=self.pk)
            .filter(Q(vigencia_fim__isnull=True) | Q(vigencia_fim__gte=self.vigencia_inicio))
        )
        if self.vigencia_fim:
            conflitantes = conflitantes.filter(vigencia_inicio__lte=self.vigencia_fim)

        if conflitantes.exists():
            existente = conflitantes.first()
            raise ValidationError(
                f'Este período se sobrepõe ao perfil {existente}, já cadastrado.'
            )


class DispensaDeNotificacao(ModeloDoPsicologo):
    """O psicólogo silenciou um aviso do sino — NOT-02.

    A notificação em si **não é gravada**: ela é derivada do estado atual, para
    nunca mostrar algo que já deixou de ser verdade. O que se grava é só a
    decisão de silenciar, junto com a `assinatura` do estado no momento.

    A assinatura é o que faz o aviso **voltar** quando a situação muda. Quem
    dispensou "3 contas vencidas" não dispensou a quarta; quem dispensou uma
    nota rejeitada não dispensou a mesma nota rejeitada de novo depois de uma
    nova tentativa.

    Mora em `contas`, e não no `painel`, porque a P23 fez do `painel` uma camada
    só de apresentação, e isto é preferência do psicólogo.
    """

    chave = models.CharField('chave', max_length=120)
    assinatura = models.CharField('assinatura do estado', max_length=64)
    dispensado_em = models.DateTimeField('dispensado em', auto_now=True)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'dispensa_de_notificacao'
        verbose_name = 'notificação dispensada'
        verbose_name_plural = 'notificações dispensadas'
        constraints = [
            models.UniqueConstraint(
                fields=['psicologo', 'chave'], name='uma_dispensa_por_chave'),
        ]

    def __str__(self):
        return self.chave
