"""Campos de formulário compartilhados."""

import re
from decimal import Decimal, InvalidOperation

from django import forms


class CampoDinheiro(forms.DecimalField):
    """Aceita dinheiro do jeito que se digita no Brasil.

    `1.234,56`, `1234,56` e `1234.56` viram todos `Decimal('1234.56')`.

    Ligar `USE_THOUSAND_SEPARATOR` resolveria a entrada, mas passaria a
    formatar **todo** número localizado na saída — inclusive chaves primárias em
    templates, que virariam "1.234" e quebrariam URLs. Sanitizar aqui limita o
    efeito ao campo de dinheiro.
    """

    # `DecimalField` usa `NumberInput` por padrão, que vira <input type="number">
    # — e input numérico **recusa a vírgula no navegador**. O campo aceitaria
    # "1.234,56" no servidor e o usuário jamais conseguiria digitar.
    widget = forms.TextInput

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('max_digits', 10)
        kwargs.setdefault('decimal_places', 2)
        super().__init__(*args, **kwargs)
        self.widget.attrs.setdefault('inputmode', 'decimal')
        self.widget.attrs.setdefault('placeholder', '0,00')
        # O validador de passo do HTML também não entende formato brasileiro.
        self.widget.attrs.pop('step', None)

    def to_python(self, valor):
        if isinstance(valor, str):
            limpo = re.sub(r'[^\d,.\-]', '', valor).strip()
            if ',' in limpo:
                # Vírgula presente: ela é o decimal, o ponto é milhar.
                limpo = limpo.replace('.', '').replace(',', '.')
            try:
                return Decimal(limpo) if limpo else None
            except InvalidOperation:
                raise forms.ValidationError(
                    'Informe um valor como 1.234,56.', code='invalid')
        return super().to_python(valor)

    def prepare_value(self, valor):
        """Mostra de volta no formato brasileiro, para não confundir na edição."""
        if isinstance(valor, Decimal):
            inteiro, _, centavos = f'{valor:.2f}'.partition('.')
            negativo = inteiro.startswith('-')
            inteiro = inteiro.lstrip('-')
            grupos = []
            while len(inteiro) > 3:
                grupos.insert(0, inteiro[-3:])
                inteiro = inteiro[:-3]
            grupos.insert(0, inteiro)
            return ('-' if negativo else '') + '.'.join(grupos) + ',' + centavos
        return super().prepare_value(valor)


class FormularioDoPsicologo(forms.ModelForm):
    """Base para formulário de model que pertence a um psicólogo.

    Resolve dois problemas que aparecem em todo model de tenant:

    1. O `psicologo` não é campo do formulário — quem edita não escolhe de quem
       é o dado. Então precisa ser preenchido antes da validação do model.
    2. Como não é campo do formulário, o Django o **exclui** da validação, e
       toda `UniqueConstraint` ou `clean()` que dependa dele é silenciosamente
       ignorada. O erro então vaza como `IntegrityError` do banco em vez de
       virar mensagem no campo. Foi assim que "CPF duplicado" escapou.
    """

    def __init__(self, *args, psicologo=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.psicologo = psicologo

    def _post_clean(self):
        if self.psicologo is not None:
            self.instance.psicologo = self.psicologo
        super()._post_clean()

    def _get_validation_exclusions(self):
        excluidos = super()._get_validation_exclusions()
        # Já preenchemos o psicólogo acima; mantê-lo na exclusão desligaria as
        # restrições compostas que dependem dele.
        excluidos.discard('psicologo')
        return excluidos
