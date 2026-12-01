from django import forms

from .models import Assinatura


class FormularioDePagamento(forms.Form):
    """Só o meio. Dado de cartão é digitado na página do gateway, nunca aqui."""

    meio = forms.ChoiceField(
        label='Como você quer pagar', choices=Assinatura.Meio.choices,
        widget=forms.RadioSelect, initial=Assinatura.Meio.CARTAO)
