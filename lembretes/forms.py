from django import forms
from django.contrib.auth import get_user_model

from core.datas import hoje
from pacientes.models import Paciente


class FormularioDeLembretes(forms.ModelForm):
    """O que o psicólogo recebe por WhatsApp e o interruptor-mestre da conta."""

    class Meta:
        model = get_user_model()
        fields = [
            'whatsapp_ligado', 'whatsapp_confirmacoes',
            'whatsapp_agenda_manha', 'whatsapp_agenda_manha_hora',
            'whatsapp_pendencias_semana', 'whatsapp_pendencias_dia',
            'whatsapp_pendencias_hora',
        ]
        widgets = {
            'whatsapp_agenda_manha_hora': forms.TimeInput(
                attrs={'type': 'time'}, format='%H:%M'),
            'whatsapp_pendencias_hora': forms.TimeInput(
                attrs={'type': 'time'}, format='%H:%M'),
        }


class FormularioDeAdesao(forms.ModelForm):
    """A adesão de um paciente aos lembretes.

    São três chaves independentes: registrar o consentimento não liga aviso
    nenhum. O contrário não vale — sem consentimento nada pode sair, então
    retirá-lo desliga os dois avisos e apaga a data.
    """

    # Os atributos do Alpine travam os dois avisos na tela enquanto o
    # consentimento está desmarcado. Sem JavaScript, quem garante é o `save()`.
    consentimento = forms.BooleanField(
        label='O paciente consentiu em receber mensagens por WhatsApp', required=False,
        widget=forms.CheckboxInput(attrs={'x-model': 'consentiu'}))

    class Meta:
        model = Paciente
        fields = ['whatsapp_lembrete_sessao', 'whatsapp_aviso_pagamento',
                  'whatsapp_antecedencia_horas']
        widgets = {
            'whatsapp_lembrete_sessao': forms.CheckboxInput(attrs={':disabled': '!consentiu'}),
            'whatsapp_aviso_pagamento': forms.CheckboxInput(attrs={':disabled': '!consentiu'}),
            'whatsapp_antecedencia_horas': forms.NumberInput(attrs={'min': 1, 'max': 168}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['consentimento'].initial = (
            self.instance.whatsapp_consentimento_em is not None)

    def save(self, commit=True):
        paciente = super().save(commit=False)
        if not self.cleaned_data['consentimento']:
            paciente.whatsapp_consentimento_em = None
            paciente.whatsapp_lembrete_sessao = False
            paciente.whatsapp_aviso_pagamento = False
        elif paciente.whatsapp_consentimento_em is None:
            paciente.whatsapp_consentimento_em = hoje()
        if commit:
            paciente.save()
        return paciente
