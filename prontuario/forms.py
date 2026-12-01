from datetime import date

from django import forms
from django.utils import timezone

from core.formularios import FormularioDoPsicologo
from pacientes.models import Paciente

from . import servicos
from .models import FichaClinica, RegistroDeSessao, TemaDeAnamnese


class FormularioDeNovoRegistro(FormularioDoPsicologo):
    """Abre um registro de sessão. A numeração é do serviço, não do formulário."""

    class Meta:
        model = RegistroDeSessao
        fields = ['paciente', 'data_sessao', 'sessao']
        widgets = {
            'data_sessao': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'sessao': forms.HiddenInput,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['paciente'].queryset = (
            Paciente.objetos.do(self.psicologo).exclude(status='inativo')
            if self.psicologo else Paciente.objetos.nenhum())
        self.fields['paciente'].label_from_instance = lambda p: p.rotulo
        self.fields['data_sessao'].initial = date.today()
        self.fields['sessao'].queryset = servicos.sessoes_da_agenda(self.psicologo)

    def clean(self):
        dados = super().clean()
        sessao, paciente = dados.get('sessao'), dados.get('paciente')
        if sessao and sessao.inicio > timezone.now():
            raise forms.ValidationError('Só dá para registrar sessão que já começou.')
        if sessao and paciente and not sessao.caso.participacoes.filter(paciente=paciente).exists():
            self.add_error('paciente', 'Este paciente não participa desta sessão.')
        return dados


class FormularioDeFicha(forms.ModelForm):
    """Os três textos da ficha clínica. Quem grava é `servicos.salvar_ficha`:
    a ficha só se acrescenta, e o formulário nunca edita uma linha."""

    class Meta:
        model = FichaClinica
        fields = ['demanda_inicial', 'objetivos', 'encerramento']
        widgets = {campo: forms.Textarea(attrs={'rows': 5}) for campo in fields}
        help_texts = {
            'demanda_inicial': 'O que trouxe a pessoa ao atendimento e como você avaliou essa demanda.',
            'objetivos': 'O que ficou definido como objetivo do trabalho. Atualize quando mudar.',
            'encerramento': 'Preencha quando houver encaminhamento ou quando o atendimento '
                            'terminar: data, motivo e orientações. Enquanto segue, fica em branco.',
        }


class FormularioDeTema(FormularioDoPsicologo):
    """Um tema do roteiro de anamnese: serve para criar e para renomear."""

    class Meta:
        model = TemaDeAnamnese
        fields = ['titulo', 'ajuda']

    def clean_titulo(self):
        return ' '.join(self.cleaned_data['titulo'].split())
