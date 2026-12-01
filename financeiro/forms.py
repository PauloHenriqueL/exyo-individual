from datetime import date

from django import forms

from contas.models import PerfilFiscal
from core.datas import hoje
from core.formularios import CampoDinheiro, FormularioDoPsicologo
from pacientes.models import Caso

from .models import CENTAVO, FORMAS, CategoriaDespesa, Despesa, ReceitaExterna


def _campo_de_data():
    return forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')


class FormularioDeRecebimento(forms.Form):
    """FIN-02 — registrar o que entrou.

    Não é `ModelForm` de propósito: criar o recebimento envolve abater nas
    contas abertas, e isso é trabalho de `servicos.registrar_recebimento`. Um
    `ModelForm` convidaria alguém a chamar `.save()` e pular a regra.
    """

    caso = forms.ModelChoiceField(
        label='Paciente ou atendimento', queryset=Caso.objetos.nenhum())
    valor = CampoDinheiro(label='Valor recebido')
    data = forms.DateField(label='Data', widget=forms.DateInput(
        attrs={'type': 'date'}, format='%Y-%m-%d'), initial=date.today)
    forma = forms.ChoiceField(label='Forma', choices=FORMAS, initial='pix')
    observacao = forms.CharField(label='Observação', max_length=200, required=False)

    def __init__(self, *args, psicologo=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.psicologo = psicologo
        if psicologo is not None:
            self.fields['caso'].queryset = (
                Caso.objetos.do(psicologo).com_participantes())
        self.fields['caso'].label_from_instance = lambda caso: caso.rotulo

    def clean_valor(self):
        valor = self.cleaned_data['valor']
        if valor is None or valor <= 0:
            raise forms.ValidationError('O valor precisa ser maior que zero.')
        return valor


class FormularioDeDespesa(FormularioDoPsicologo):
    """FIN-04 — lançar despesa do consultório.

    "Já paguei" vem marcado porque o gesto mais comum é registrar o que já
    saiu: assim a despesa e a baixa nascem juntas, num passo só. Desmarcado,
    ela entra como conta a pagar.
    """

    categoria_nome = forms.CharField(
        label='Categoria', max_length=60,
        help_text='Aluguel, CRP, supervisão… Uma categoria nova é criada ao digitar.')
    valor = CampoDinheiro(label='Valor')
    dedutivel = forms.BooleanField(
        label='Dedutível no imposto', required=False, initial=True)
    ja_paguei = forms.BooleanField(label='Já paguei', required=False, initial=True)
    comprovante = forms.FileField(label='Comprovante', required=False)

    class Meta:
        model = Despesa
        fields = ['vencimento', 'descricao', 'valor', 'mensal', 'fim']
        labels = {'vencimento': 'Data'}
        help_texts = {
            'vencimento': 'Do pagamento, se já pagou; senão, do vencimento. Na que '
                          'repete, o dia vale para os meses seguintes.',
        }
        widgets = {'vencimento': _campo_de_data(), 'fim': _campo_de_data()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['vencimento'].initial = hoje()
        if self.instance.pk:
            # A baixa e o comprovante são de cada mês, e não da regra: depois
            # de lançada, pagar é na tela do mês.
            del self.fields['ja_paguei'], self.fields['comprovante']
            self.fields['categoria_nome'].initial = self.instance.categoria.nome
            self.fields['dedutivel'].initial = self.instance.categoria.dedutivel
        self.categorias_existentes = list(
            CategoriaDespesa.objetos.do(self.psicologo).values_list('nome', flat=True)
        ) if self.psicologo else []

    def clean(self):
        dados = super().clean()
        vencimento = dados.get('vencimento')
        if dados.get('ja_paguei') and vencimento and vencimento > hoje():
            self.add_error(
                'ja_paguei',
                'A data está no futuro, então ainda não foi paga. Desmarque para '
                'lançar como conta a pagar.')
        return dados

    def save(self, commit=True):
        despesa = super().save(commit=False)
        nome = self.cleaned_data['categoria_nome'].strip()
        categoria, criada = CategoriaDespesa.objetos.do(self.psicologo).get_or_create(
            nome=nome, defaults={'psicologo': self.psicologo,
                                 'dedutivel': self.cleaned_data['dedutivel']})
        if not criada and categoria.dedutivel != self.cleaned_data['dedutivel']:
            categoria.dedutivel = self.cleaned_data['dedutivel']
            categoria.save(update_fields=['dedutivel', 'atualizado_em'])
        despesa.categoria = categoria
        if commit:
            despesa.save()
        return despesa


class FormularioDeGanho(FormularioDoPsicologo):
    """Um ganho de fora da clínica: supervisão, ONG, emprego CLT."""

    valor = CampoDinheiro(label='Valor')

    class Meta:
        model = ReceitaExterna
        fields = ['descricao', 'valor', 'forma', 'vencimento', 'mensal', 'fim',
                  'entra_no_carne_leao', 'observacao']
        labels = {'descricao': 'Trabalho', 'vencimento': 'Previsto para receber em'}
        help_texts = {
            'descricao': 'De onde vem: a supervisão, a ONG, o emprego, uma palestra.',
            'vencimento': 'No que repete, o dia vale para os meses seguintes.',
        }
        widgets = {'vencimento': _campo_de_data(), 'fim': _campo_de_data()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['vencimento'].initial = hoje()


class FormularioDePagamento(forms.Form):
    """O "paguei" com detalhe: outra data, outro valor, o comprovante.

    Tudo opcional. Vazio vale hoje e o valor cadastrado — é o que o botão de um
    clique da lista manda.
    """

    pago_em = forms.DateField(label='Pago em', required=False, widget=_campo_de_data())
    valor = CampoDinheiro(label='Valor pago', required=False, min_value=CENTAVO)
    comprovante = forms.FileField(label='Comprovante', required=False)


class FormularioDeRecebimentoExterno(forms.Form):
    """O "recebi" com detalhe. Vazio vale hoje e o valor cadastrado."""

    recebido_em = forms.DateField(
        label='Recebido em', required=False, widget=_campo_de_data())
    valor = CampoDinheiro(label='Valor recebido', required=False, min_value=CENTAVO)


class FormularioDoPerfilFiscal(forms.ModelForm):
    """PJ-01 — os dados que a prefeitura exige para emitir.

    Não pede regime nem vigência: mudar de PF para PJ é decisão com data, e
    passa por `contas.servicos.definir_regime_fiscal` para encerrar um perfil e
    abrir outro. Deixar isso num campo de formulário convidaria alguém a
    sobrescrever o regime e apagar o passado (F8).
    """

    class Meta:
        model = PerfilFiscal
        fields = [
            'cnpj', 'razao_social', 'inscricao_municipal',
            'municipio', 'uf', 'codigo_servico', 'aliquota_iss',
            'regime_tributario',
        ]
        widgets = {
            'cnpj': forms.TextInput(attrs={'placeholder': '00.000.000/0000-00'}),
            'uf': forms.TextInput(attrs={'maxlength': 2, 'placeholder': 'MG'}),
            'codigo_servico': forms.TextInput(attrs={'placeholder': '041601'}),
            'aliquota_iss': forms.TextInput(attrs={'placeholder': '3,00'}),
        }

    def clean_uf(self):
        return (self.cleaned_data.get('uf') or '').upper()

    def clean_aliquota_iss(self):
        aliquota = self.cleaned_data.get('aliquota_iss')
        if aliquota is None:
            return aliquota
        # Zero não é impossível, mas quase sempre é engano: a Allos tem ISS
        # zerado por ser entidade imune, e psicólogo PJ não é (F4). Errar para
        # baixo é o cliente pagando multa com o nosso nome na tela.
        if aliquota <= 0:
            raise forms.ValidationError(
                'Alíquota zero só existe com isenção confirmada pela prefeitura. '
                'Psicologia costuma ficar entre 2% e 5%.')
        if aliquota > 5:
            raise forms.ValidationError('O ISS municipal não passa de 5%.')
        return aliquota
