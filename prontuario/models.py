"""Prontuário por áudio (PRO-02).

Reusa `Paciente` — não a `Sessao` da agenda: o registro clínico é numerado por
paciente e independe do agendamento (P41). Nada é importado de `referencia/`; o
que veio de lá é conhecimento de domínio (as cinco perguntas, a separação entre
prontuário oficial e notas privativas), reescrito aqui.
"""

from django.db import models

from auditoria.api import Auditado
from core.models import (
    GerenciadorComEscopo, ModeloDoPsicologo, QuerySetComEscopo,
)
from pacientes.models import Paciente


# As cinco perguntas que guiam o registro da sessão, na ordem em que a Resolução
# CFP nº 01/2009 organiza a evolução. A quinta é privativa: alimenta as notas de
# supervisão, nunca o prontuário de acesso do paciente. Texto herdado do Exyo
# (SessionFlow.jsx), preservado por ser conhecimento de domínio.
PERGUNTAS = [
    {
        'numero': 1,
        'titulo': 'Demanda e tema central da sessão',
        'orientacao': 'Qual foi a queixa ativa, situação-problema ou tema '
                      'trabalhado hoje com o paciente?',
        'privativa': False,
    },
    {
        'numero': 2,
        'titulo': 'Intervenções e procedimentos técnicos adotados',
        'orientacao': 'Quais técnicas, instrumentos ou intervenções da sua '
                      'abordagem você utilizou? (acolhimento e escuta '
                      'qualificada, questionamento reflexivo, reestruturação, '
                      'interpretação, psicoeducação, regulação emocional, etc.)',
        'privativa': False,
    },
    {
        'numero': 3,
        'titulo': 'Evolução e resposta do paciente',
        'orientacao': 'Como o paciente reagiu às intervenções? Qual foi o '
                      'estado geral observado (humor, elaboração, compreensão, '
                      'adesão ou resistências manifestadas)?',
        'privativa': False,
    },
    {
        'numero': 4,
        'titulo': 'Encaminhamentos, intercorrências e próximos passos',
        'orientacao': 'Houve intercorrência ou encaminhamento externo (médico, '
                      'rede de apoio)? O que ficou combinado e qual o '
                      'planejamento para as próximas sessões?',
        'privativa': False,
    },
    {
        'numero': 5,
        'titulo': 'Notas de supervisão e hipóteses',
        'orientacao': 'Passo opcional e privativo. Hipóteses diagnósticas e '
                      'teórico-clínicas não compartilhadas com o paciente, '
                      'percepções da condução, contratransferência ou pontos '
                      'para levar ao supervisor. NÃO entra no prontuário de '
                      'acesso do paciente.',
        'privativa': True,
    },
]

NUMEROS_DE_PERGUNTA = [p['numero'] for p in PERGUNTAS]


class FichaClinica(Auditado, ModeloDoPsicologo):
    """Conteúdo clínico do paciente que o cadastro operacional não guarda.

    A identificação que o CFP exige (nome social, nascimento, CPF/RG,
    responsável legal) já vive em `pacientes`; aqui fica só o que é clínico.
    """

    paciente = models.OneToOneField(
        Paciente, on_delete=models.PROTECT,
        verbose_name='paciente', related_name='ficha_clinica')
    demanda_inicial = models.TextField('demanda inicial', blank=True)
    objetivos = models.TextField('objetivos do trabalho', blank=True)
    contato_emergencia = models.CharField(
        'contato de emergência', max_length=200, blank=True)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'ficha_clinica'
        verbose_name = 'ficha clínica'
        verbose_name_plural = 'fichas clínicas'

    def auditoria_titular(self):
        return self.paciente

    def __str__(self):
        return f'Ficha de {self.paciente}'


class QuerySetDeRegistro(QuerySetComEscopo):
    def rascunhos(self):
        return self.filter(estado=RegistroDeSessao.RASCUNHO)

    def do_paciente(self, paciente):
        return self.filter(paciente=paciente)


class GerenciadorDeRegistro(GerenciadorComEscopo):
    def do(self, psicologo):
        return QuerySetDeRegistro(self.model, using=self._db).do(psicologo)


class RegistroDeSessao(Auditado, ModeloDoPsicologo):
    """Um registro de evolução por sessão clínica, numerado por paciente.

    `evolucao` é o prontuário oficial; `notas_privativas`, o caderno de
    supervisão — nunca no documento de acesso do paciente. Misturar os dois é o
    erro mais delicado do registro clínico, e é por isso que são dois campos.
    """

    RASCUNHO = 'rascunho'
    SINTETIZADO = 'sintetizado'
    ASSINADO = 'assinado'
    ESTADOS = [
        (RASCUNHO, 'Rascunho'),
        (SINTETIZADO, 'Sintetizado'),
        (ASSINADO, 'Assinado'),
    ]

    paciente = models.ForeignKey(
        Paciente, on_delete=models.PROTECT,
        verbose_name='paciente', related_name='registros_de_sessao')
    numero_sessao = models.PositiveIntegerField('número da sessão')
    data_sessao = models.DateField('data da sessão')
    estado = models.CharField(
        'estado', max_length=12, choices=ESTADOS, default=RASCUNHO)

    evolucao = models.TextField('evolução (prontuário oficial)', blank=True)
    notas_privativas = models.TextField('notas privativas', blank=True)

    modelo_usado = models.CharField('modelo de IA usado', max_length=80, blank=True)
    sintetizado_em = models.DateTimeField('sintetizado em', null=True, blank=True)
    # Depois de assinado o registro não é mais editável (PRO-06); correção vira
    # registro novo.
    assinado_em = models.DateTimeField('assinado em', null=True, blank=True)

    objetos = GerenciadorDeRegistro()
    todos = models.Manager()

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'registro_de_sessao'
        verbose_name = 'registro de sessão'
        verbose_name_plural = 'registros de sessão'
        ordering = ['-data_sessao', '-numero_sessao']
        constraints = [
            models.UniqueConstraint(
                fields=['paciente', 'numero_sessao'],
                name='uma_numeracao_por_paciente'),
        ]

    def auditoria_titular(self):
        return self.paciente

    def __str__(self):
        return f'Sessão {self.numero_sessao} de {self.paciente}'

    @property
    def assinado(self) -> bool:
        return self.assinado_em is not None


class RespostaPosSessao(Auditado, ModeloDoPsicologo):
    """As cinco respostas de um registro. Acessório do registro (CASCADE, P21).

    Tem dono próprio, embora só se chegue a ela pelo registro: é o que a põe
    sob o isolamento por linha do banco, como todo dado clínico.
    """

    registro = models.ForeignKey(
        RegistroDeSessao, on_delete=models.CASCADE,
        verbose_name='registro', related_name='respostas')
    numero = models.PositiveSmallIntegerField('número da pergunta')
    texto = models.TextField('texto', blank=True)
    # O áudio nunca é persistido: vai à OpenAI, é transcrito e descartado na
    # mesma requisição (P41 / PRO-07). Guardamos só quando a transcrição rodou.
    transcrito_em = models.DateTimeField('transcrito em', null=True, blank=True)
    erro = models.CharField('erro de transcrição', max_length=200, blank=True)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'resposta_pos_sessao'
        verbose_name = 'resposta pós-sessão'
        verbose_name_plural = 'respostas pós-sessão'
        ordering = ['numero']
        constraints = [
            models.UniqueConstraint(
                fields=['registro', 'numero'],
                name='uma_resposta_por_pergunta'),
        ]

    def auditoria_titular(self):
        return self.registro.paciente

    def __str__(self):
        return f'Resposta {self.numero} de {self.registro}'
