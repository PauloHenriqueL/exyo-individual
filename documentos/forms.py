from django import forms

from pacientes.models import Paciente

from . import modelos
from .models import TIPOS_DE_ARQUIVO


def _widget(campo: modelos.Campo) -> forms.Widget:
    if campo.tipo == modelos.TEXTO:
        return forms.Textarea(attrs={'rows': campo.linhas})
    if campo.tipo == modelos.DATA:
        return forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')
    return forms.TextInput()


class FormularioDeDocumento(forms.Form):
    """Montado a partir do modelo do catálogo: um campo por item do documento.

    Nenhum campo é obrigatório **no formulário**: rascunho se salva pela
    metade. Quem exige é a emissão (`servicos.emitir`), e por isso o rótulo
    marca o que é opcional, em vez de o formulário marcar o que é exigido.
    """

    paciente = forms.ModelChoiceField(
        label='Paciente', queryset=Paciente.objetos.nenhum(), required=False,
        empty_label='— nenhum —',
        help_text='O documento fica guardado junto do paciente escolhido.')

    def __init__(self, *args, modelo: modelos.ModeloDeDocumento, psicologo, **kwargs):
        super().__init__(*args, **kwargs)
        self.modelo = modelo
        self.fields['paciente'].queryset = Paciente.objetos.do(psicologo)
        for campo in modelo.campos:
            self.fields[campo.nome] = forms.CharField(
                label=campo.rotulo if campo.obrigatorio else f'{campo.rotulo} (opcional)',
                help_text=campo.ajuda, required=False, widget=_widget(campo))

    def secoes(self) -> list:
        """As seções do modelo, cada uma com os seus campos, na ordem do documento."""
        return [(secao, [self[campo.nome] for campo in secao.campos])
                for secao in self.modelo.secoes]


class FormularioDeArquivo(forms.Form):
    """O arquivo em si é conferido em `guarda.conferir`."""

    arquivo = forms.FileField(
        label='Arquivo', help_text='PDF, JPG ou PNG, até 10 MB.',
        widget=forms.ClearableFileInput(attrs={'accept': '.pdf,.jpg,.jpeg,.png'}))
    titulo = forms.CharField(
        label='Título', max_length=160,
        widget=forms.TextInput(attrs={'placeholder': 'Ex.: contrato assinado em março'}))
    tipo = forms.ChoiceField(label='Tipo', choices=TIPOS_DE_ARQUIVO)
    restrito = forms.BooleanField(
        label='Somente eu vejo', required=False,
        help_text='Para anexo de avaliação e material que não compõe o que o '
                  'paciente pode solicitar (Res. CFP 01/2009, Art. 2º, V).')
