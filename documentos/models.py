"""Documentos clínicos e arquivos do paciente.

Dois ciclos de vida, e por isso dois models:

- **`Documento`** é o que o sistema **gera** a partir de um modelo do catálogo
  (`modelos.py`): rascunho até emitir, congelado depois. A cópia do documento
  entregue compõe o registro documental obrigatório (Res. CFP nº 01/2009,
  Art. 2º, VI), e o Conselho pode pedir a fundamentação de um atestado em até
  cinco anos. O que foi entregue é o que foi entregue: o model recusa alterar
  e apagar o emitido, e um gatilho no banco recusa também por SQL cru.
  Corrigir é emitir outro ("novo a partir deste").
- **`ArquivoDoPaciente`** é o que o psicólogo **traz de fora** — contrato
  assinado, autorização, anexo de avaliação. Pode ser trocado e apagado.
"""

from django.db import models

from auditoria.api import Auditado
from core.models import ModeloDoPsicologo
from pacientes.models import Paciente

from . import modelos


class DocumentoEmitido(Exception):
    """Tentativa de alterar ou apagar um documento já emitido."""


class Documento(Auditado, ModeloDoPsicologo):
    modelo = models.CharField('modelo', max_length=40)
    # `PROTECT`: documento tem guarda obrigatória e não sai junto com o
    # paciente em silêncio. Opcional porque o parecer pode não tratar de
    # paciente nenhum.
    paciente = models.ForeignKey(
        Paciente, on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='paciente', related_name='documentos')
    # Um valor por campo do modelo. Não é coluna porque cada modalidade tem os
    # seus itens, e eles mudam com a norma — quem sabe quais são é o catálogo.
    dados = models.JSONField('conteúdo', default=dict, blank=True)
    emitido_em = models.DateTimeField('emitido em', null=True, blank=True)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'documento'
        verbose_name = 'documento'
        verbose_name_plural = 'documentos'
        ordering = ['-atualizado_em']
        indexes = [models.Index(fields=['psicologo', 'paciente'])]

    def __str__(self):
        return f'{self.nome} · {self.atendido or "sem identificação"}'

    def auditoria_titular(self):
        return self.paciente if self.paciente_id else self

    @property
    def definicao(self) -> modelos.ModeloDeDocumento:
        return modelos.obter(self.modelo)

    @property
    def nome(self) -> str:
        return self.definicao.nome

    @property
    def rascunho(self) -> bool:
        return self.emitido_em is None

    # O que a cópia guardada precisa dizer: a quem se refere, para quê e para quem.
    @property
    def atendido(self) -> str:
        return self.dados.get('atendido') or self.dados.get('recebedor') or ''

    @property
    def finalidade(self) -> str:
        return self.dados.get('finalidade') or self.dados.get('motivo') or ''

    @property
    def destinatario(self) -> str:
        return self.dados.get('solicitante') or self.dados.get('destino') or ''

    def save(self, *args, **kwargs):
        # Pelo que está no banco, e não pelo que está na memória: emitir é
        # justamente gravar `emitido_em` numa linha que ainda é rascunho.
        if not self._state.adding and type(self).todos.filter(
                pk=self.pk, emitido_em__isnull=False).exists():
            raise DocumentoEmitido(
                'Documento emitido não se altera. Crie um novo a partir dele.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if not self.rascunho:
            raise DocumentoEmitido(
                'Documento emitido faz parte do registro documental e não se apaga.')
        return super().delete(*args, **kwargs)


# O que se guarda é o que foi **assinado**, não o que se edita. Por isso não
# há .docx: formato de edição não é formato de guarda.
TIPOS_ACEITOS = {
    'application/pdf': '.pdf',
    'image/jpeg': '.jpg',
    'image/png': '.png',
}

# Cobre contrato escaneado e foto de celular com folga. Acima disso, bytes no
# Postgres deixam de ser a escolha certa.
TAMANHO_MAXIMO = 10 * 1024 * 1024

TIPOS_DE_ARQUIVO = [
    ('contrato', 'Contrato terapêutico'),
    ('autorizacao', 'Autorização ou consentimento'),
    ('avaliacao', 'Anexo de avaliação psicológica'),
    ('encaminhamento', 'Encaminhamento ou relatório de outro profissional'),
    ('outro', 'Outro'),
]


class ArquivoDoPaciente(Auditado, ModeloDoPsicologo):
    """O metadado do arquivo. Os bytes ficam em `ConteudoDeArquivo`."""

    paciente = models.ForeignKey(
        Paciente, on_delete=models.PROTECT,
        verbose_name='paciente', related_name='arquivos')
    tipo = models.CharField(
        'tipo', max_length=20, choices=TIPOS_DE_ARQUIVO, default='contrato')
    titulo = models.CharField('título', max_length=160)
    nome_do_arquivo = models.CharField('nome do arquivo', max_length=255)
    tipo_mime = models.CharField('formato', max_length=80)
    tamanho = models.PositiveIntegerField('tamanho em bytes')
    # Res. CFP 01/2009, Art. 2º, V: anexo de avaliação é de acesso exclusivo
    # do psicólogo — não entra no que a pessoa atendida pode pedir. É uma
    # marca, e não uma pasta, para não obrigar a mover arquivo entre lugares.
    restrito = models.BooleanField('somente eu vejo', default=False)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'arquivo_do_paciente'
        verbose_name = 'arquivo do paciente'
        verbose_name_plural = 'arquivos do paciente'
        ordering = ['-criado_em']
        indexes = [models.Index(fields=['psicologo', 'paciente'])]

    def __str__(self):
        return f'{self.titulo} · {self.get_tipo_display()}'

    def auditoria_titular(self):
        return self.paciente


class ConteudoDeArquivo(Auditado, ModeloDoPsicologo):
    """Os bytes, numa tabela só deles e dentro do Postgres.

    No banco, e não em `media/`: é pequeno, raro, tem valor de prova e fica
    sob o isolamento por linha. À parte do metadado porque listar arquivos é
    o que mais acontece, e a lista não deve carregar os bytes.

    Tem dono próprio, embora só se chegue a ele pelo arquivo: é o que o põe
    sob a policy comum, como todo dado clínico.
    """

    arquivo = models.OneToOneField(
        ArquivoDoPaciente, on_delete=models.CASCADE,
        verbose_name='arquivo', related_name='conteudo')
    bytes_do_arquivo = models.BinaryField('conteúdo')

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'conteudo_de_arquivo'
        verbose_name = 'conteúdo de arquivo'
        verbose_name_plural = 'conteúdos de arquivo'

    def auditoria_titular(self):
        return self.arquivo.paciente

    def __str__(self):
        return f'Conteúdo de {self.arquivo_id}'
