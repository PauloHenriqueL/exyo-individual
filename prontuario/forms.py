from datetime import date

from django import forms

from core.formularios import FormularioDoPsicologo
from pacientes.models import Paciente

from .models import RegistroDeSessao


class FormularioDeNovoRegistro(FormularioDoPsicologo):
    """Abre um registro de sessão. A numeração é do serviço, não do formulário."""

    class Meta:
        model = RegistroDeSessao
        fields = ['paciente', 'data_sessao']
        widgets = {
            'data_sessao': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['paciente'].queryset = (
            Paciente.objetos.do(self.psicologo).exclude(status='inativo')
            if self.psicologo else Paciente.objetos.nenhum())
        self.fields['paciente'].label_from_instance = lambda p: p.rotulo
        self.fields['data_sessao'].initial = date.today()
