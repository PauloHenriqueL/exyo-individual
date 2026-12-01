from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.forms import EmailInput, PasswordInput

from core.formularios import CampoDinheiro, FormularioDoPsicologo

from .models import HorarioAtendimento

Psicologo = get_user_model()


class FormularioDeLogin(AuthenticationForm):
    """Login por e-mail.

    A mensagem de erro é deliberadamente genérica: dizer "e-mail não cadastrado"
    revelaria quem tem conta no sistema para quem só está tentando adivinhar.
    """

    error_messages = {
        'invalid_login': 'E-mail ou senha incorretos.',
        'inactive': 'Esta conta está desativada.',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'E-mail'
        self.fields['username'].widget = EmailInput(attrs={
            'autofocus': True, 'autocomplete': 'email',
            'placeholder': 'voce@exemplo.com.br',
        })
        self.fields['password'].label = 'Senha'
        self.fields['password'].widget = PasswordInput(attrs={
            'autocomplete': 'current-password', 'placeholder': '••••••••',
        })


class FormularioDoConsultorio(forms.ModelForm):
    """CONT-04 — dados do profissional e padrões que a agenda e o financeiro usam."""

    class Meta:
        model = Psicologo
        fields = [
            'nome_completo', 'crp', 'cpf', 'telefone', 'abordagem',
            'cep', 'logradouro', 'numero', 'complemento', 'bairro', 'cidade', 'uf',
            'valor_sessao_padrao', 'duracao_sessao_padrao', 'cobrar_falta',
            'formato_titulo_evento',
        ]
        widgets = {
            'crp': forms.TextInput(attrs={'placeholder': '04/12345'}),
            'cpf': forms.TextInput(attrs={'placeholder': '000.000.000-00'}),
            'telefone': forms.TextInput(attrs={'placeholder': '(00) 00000-0000'}),
            'abordagem': forms.TextInput(attrs={'placeholder': 'TCC, Psicanálise, Gestalt…'}),
            'cep': forms.TextInput(attrs={'placeholder': '00000-000'}),
            'uf': forms.TextInput(attrs={'maxlength': 2, 'placeholder': 'MG'}),
            'formato_titulo_evento': forms.TextInput(
                attrs={'placeholder': 'Consulta'}),
        }

    # Sem isto o Django recusa "180,00" e exige "180.00" — o contrário do que
    # uma pessoa no Brasil digita.
    valor_sessao_padrao = CampoDinheiro(label='Valor padrão da sessão')

    def clean_uf(self):
        return (self.cleaned_data.get('uf') or '').upper()


class FormularioDeHorario(FormularioDoPsicologo):
    """CONT-05 — uma faixa de atendimento."""

    class Meta:
        model = HorarioAtendimento
        fields = ['dia_semana', 'inicio', 'fim']
        widgets = {
            'inicio': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'fim': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
        }

