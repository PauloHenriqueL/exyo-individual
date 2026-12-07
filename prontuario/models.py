"""Prontuário: a ficha clínica, o registro de cada sessão e a anamnese.

O registro é numerado por paciente e existe sem agendamento (P41); quando há
sessão na agenda, ele aponta para ela por referência textual — este app não
importa `agenda`. Nada é importado de `referencia/`; o que veio de lá é
conhecimento de domínio (as cinco perguntas, a separação entre prontuário
oficial e notas privativas), reescrito aqui.

O que vale como prova **não muda**: a versão assinada do registro e cada linha
da ficha clínica só se acrescentam — pelo model e por gatilho no banco
(`migrations/0005_imutavel.py`).
"""

from django.db import models
from django.db.models.functions import Lower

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
# O relato da sessão é uma caixa só de texto livre, guardada na resposta 1.
# As outras quatro existem em registros antigos, do tempo das cinco perguntas.
NUMERO_DO_RELATO = 1


class RegistroCongelado(Exception):
    """Tentativa de alterar ou apagar o que o prontuário já congelou."""


class Origem(models.TextChoices):
    """De onde veio o texto da evolução. Quem assina é sempre o psicólogo; o
    prontuário é peça de defesa em processo disciplinar, e como o texto nasceu
    é informação que vale ter guardada."""

    MAO = 'mao', 'Escrito à mão'
    IA = 'ia', 'Gerado com apoio de IA'


class FichaClinica(Auditado, ModeloDoPsicologo):
    """As partes do prontuário que são do atendimento, e não de uma sessão.

    A Res. CFP nº 001/2009 (Art. 2º) pede identificação, avaliação da demanda
    e objetivos, evolução e registro de encaminhamento ou encerramento. A
    identificação vive em `pacientes` e a evolução são os registros de sessão;
    aqui ficam as outras duas.

    **Só se acrescenta.** Cada alteração grava uma linha nova, e a que vale é
    a mais recente (`servicos.ficha_vigente`). Nenhuma linha se altera nem se
    apaga.
    """

    paciente = models.ForeignKey(
        Paciente, on_delete=models.PROTECT,
        verbose_name='paciente', related_name='fichas_clinicas')
    demanda_inicial = models.TextField('demanda inicial', blank=True)
    objetivos = models.TextField('objetivos do trabalho', blank=True)
    encerramento = models.TextField('encaminhamento ou encerramento', blank=True)
    registrada_em = models.DateTimeField('registrada em', auto_now_add=True)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'ficha_clinica'
        verbose_name = 'ficha clínica'
        verbose_name_plural = 'fichas clínicas'
        ordering = ['-registrada_em', '-pk']

    def auditoria_titular(self):
        return self.paciente

    def __str__(self):
        return f'Ficha de {self.paciente} · {self.registrada_em:%d/%m/%Y %H:%M}'

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RegistroCongelado('A ficha clínica não se altera. Editar grava uma nova.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RegistroCongelado('A ficha clínica não se apaga.')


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

    O registro é o **rascunho de trabalho**: assinar congela o texto numa
    `VersaoProntuario`, e corrigir reabre o rascunho — a próxima assinatura
    grava a versão seguinte, sem duplicar a numeração das sessões.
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
    # Opcional: registro existe sem agendamento. `PROTECT`, porque sessão com
    # prontuário escrito não some da agenda em silêncio.
    sessao = models.ForeignKey(
        'agenda.Sessao', on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='sessão da agenda', related_name='registros')
    numero_sessao = models.PositiveIntegerField('número da sessão')
    data_sessao = models.DateField('data da sessão')
    estado = models.CharField(
        'estado', max_length=12, choices=ESTADOS, default=RASCUNHO)

    evolucao = models.TextField('evolução (prontuário oficial)', blank=True)
    notas_privativas = models.TextField('notas privativas', blank=True)

    # Editar o que a IA propôs não apaga a marca: editar não é escrever do zero.
    origem = models.CharField(
        'origem do texto', max_length=3, choices=Origem, default=Origem.MAO)
    modelo_usado = models.CharField('modelo de IA usado', max_length=80, blank=True)
    sintetizado_em = models.DateTimeField('sintetizado em', null=True, blank=True)
    # Preenchido só enquanto o registro está assinado (PRO-06): corrigir o
    # esvazia, e a data de cada assinatura fica na versão.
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
            # O prontuário é individual mesmo em atendimento coletivo: a
            # sessão de um casal tem um registro para cada um.
            models.UniqueConstraint(
                fields=['sessao', 'paciente'],
                condition=models.Q(sessao__isnull=False),
                name='um_registro_por_participante_por_sessao',
                violation_error_message='Esta sessão já tem registro deste paciente.'),
        ]

    def auditoria_titular(self):
        return self.paciente

    def __str__(self):
        return f'Sessão {self.numero_sessao} de {self.paciente}'

    @property
    def assinado(self) -> bool:
        return self.estado == self.ASSINADO

    @property
    def versao_vigente(self):
        """A última versão assinada — a que vale, mesmo com correção aberta."""
        return self.versoes.last()


class VersaoProntuario(Auditado, ModeloDoPsicologo):
    """O texto de um registro como estava quando foi assinado.

    É o que faz do prontuário meio de prova (Res. CFP 001/2009, Art. 4º, §2º):
    a versão não se altera nem se apaga, e a correção entra como versão nova,
    com a anterior guardada.
    """

    registro = models.ForeignKey(
        RegistroDeSessao, on_delete=models.PROTECT,
        verbose_name='registro', related_name='versoes')
    numero = models.PositiveSmallIntegerField('versão')
    evolucao = models.TextField('evolução (prontuário oficial)')
    notas_privativas = models.TextField('notas privativas', blank=True)
    origem = models.CharField('origem do texto', max_length=3, choices=Origem)
    modelo_usado = models.CharField('modelo de IA usado', max_length=80, blank=True)
    assinada_em = models.DateTimeField('assinada em')

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'versao_prontuario'
        verbose_name = 'versão de prontuário'
        verbose_name_plural = 'versões de prontuário'
        ordering = ['numero']
        constraints = [
            models.UniqueConstraint(
                fields=['registro', 'numero'], name='numero_de_versao_unico'),
        ]

    def auditoria_titular(self):
        return self.registro.paciente

    def __str__(self):
        return f'Versão {self.numero} · {self.registro}'

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RegistroCongelado('Versão assinada não se altera. Corrigir grava outra.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RegistroCongelado('Versão assinada de prontuário não se apaga.')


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


class TemaDeAnamnese(ModeloDoPsicologo):
    """Um bloco do roteiro de anamnese **do psicólogo**.

    Cada conta começa com os temas sugeridos em `temas.py` e mexe neles à
    vontade. O roteiro vale para todos os pacientes dele; o que é de cada
    paciente é a resposta.

    Arquiva-se em vez de apagar: o tema que sai do roteiro pode ter resposta
    escrita em pacientes antigos. Arquivado, some da anamnese em branco e
    continua aparecendo onde já foi respondido.
    """

    titulo = models.CharField('tema', max_length=120)
    ajuda = models.CharField('o que anotar aqui', max_length=255, blank=True)
    ordem = models.PositiveSmallIntegerField('ordem', default=0)
    arquivado = models.BooleanField('arquivado', default=False)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'tema_de_anamnese'
        verbose_name = 'tema de anamnese'
        verbose_name_plural = 'temas de anamnese'
        ordering = ['ordem', 'pk']
        constraints = [
            # Sem olhar a caixa: "Sono" e "sono" são o mesmo tema.
            models.UniqueConstraint(
                'psicologo', Lower('titulo'), name='tema_de_anamnese_sem_repetir',
                violation_error_message='Você já tem um tema com este nome.'),
        ]

    def __str__(self):
        return self.titulo


class Anamnese(Auditado, ModeloDoPsicologo):
    """A anamnese do paciente — opcional, para quem trabalha com ela.

    Uma por paciente, preenchida na entrevista inicial e retomada quando o
    psicólogo quiser: é roteiro de trabalho, e por isso **se edita**, ao
    contrário do registro de sessão. O texto de cada tema mora em
    `RespostaDeAnamnese`.
    """

    paciente = models.OneToOneField(
        Paciente, on_delete=models.PROTECT,
        verbose_name='paciente', related_name='anamnese')

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'anamnese'
        verbose_name = 'anamnese'
        verbose_name_plural = 'anamneses'

    def auditoria_titular(self):
        return self.paciente

    def __str__(self):
        return f'Anamnese de {self.paciente}'


class RespostaDeAnamnese(Auditado, ModeloDoPsicologo):
    """O que foi escrito sobre um tema, na anamnese de um paciente."""

    anamnese = models.ForeignKey(
        Anamnese, on_delete=models.CASCADE,
        verbose_name='anamnese', related_name='respostas')
    tema = models.ForeignKey(
        TemaDeAnamnese, on_delete=models.PROTECT,
        verbose_name='tema', related_name='respostas')
    texto = models.TextField('texto', blank=True)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'resposta_de_anamnese'
        verbose_name = 'resposta de anamnese'
        verbose_name_plural = 'respostas de anamnese'
        ordering = ['tema__ordem', 'tema__pk']
        constraints = [
            models.UniqueConstraint(
                fields=['anamnese', 'tema'], name='uma_resposta_por_tema'),
        ]

    def auditoria_titular(self):
        return self.anamnese.paciente

    def __str__(self):
        return f'{self.tema} · {self.anamnese}'
