from django import forms

from core.formularios import CampoDinheiro, FormularioDoPsicologo

from core.validadores import apenas_digitos, formatar_cpf

from .models import Grupo, Paciente, ResponsavelLegal


class FormularioDePaciente(FormularioDoPsicologo):
    """PAC-02 e PAC-03 — o mesmo formulário cria e edita.

    O grupo é digitado, não escolhido numa lista: não existe tela de gestão de
    grupos, e um campo que só oferece opções vazias é um campo morto. O nome
    digitado encontra o grupo existente ou cria um novo, sempre no escopo do
    psicólogo.
    """

    grupo_nome = forms.CharField(
        label='Grupo', max_length=60, required=False,
        help_text='Adulto, infantil, casal… Um grupo novo é criado ao digitar.',
    )
    valor_sessao = CampoDinheiro(
        label='Valor da sessão', required=False,
        help_text='Em branco usa o valor padrão do consultório.',
    )

    class Meta:
        model = Paciente
        fields = [
            'nome_completo', 'nome_social', 'usa_nome_social',
            'cpf', 'rg', 'data_nascimento', 'genero',
            'email', 'celular', 'telefone',
            'modalidade', 'status', 'observacoes',
            'modelo_cobranca', 'valor_sessao', 'dia_vencimento',
        ]
        widgets = {
            'cpf': forms.TextInput(attrs={'placeholder': '000.000.000-00'}),
            'celular': forms.TextInput(attrs={'placeholder': '(00) 00000-0000'}),
            'telefone': forms.TextInput(attrs={'placeholder': '(00) 0000-0000'}),
            'data_nascimento': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'observacoes': forms.Textarea(attrs={'rows': 4, 'maxlength': 400}),
            'genero': forms.Select(choices=[
                ('', '--Selecione--'),
                ('Feminino', 'Feminino'), ('Masculino', 'Masculino'),
                ('Não-binário', 'Não-binário'),
                ('Prefiro não informar', 'Prefiro não informar'),
            ]),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['nome_completo'].required = True
        # Sem isto o Django responde "Este campo é obrigatório", que não diz
        # qual campo é numa tela com dezesseis deles.
        self.fields['nome_completo'].error_messages['required'] = (
            'Informe o nome completo do paciente.')

        if self.instance.pk and self.instance.grupo_id:
            self.fields['grupo_nome'].initial = self.instance.grupo.nome

        # Guardamos só dígitos, mas ninguém lê "52998224725".
        if self.instance.pk and self.instance.cpf:
            self.initial['cpf'] = formatar_cpf(self.instance.cpf)

        # Sugere os grupos que já existem sem impedir um nome novo.
        if self.psicologo is not None:
            self.grupos_existentes = list(
                Grupo.objetos.do(self.psicologo).values_list('nome', flat=True))
        else:
            self.grupos_existentes = []

    def clean_cpf(self):
        """CPF é guardado só com dígitos: assim '529.982.247-25' e
        '52998224725' não viram dois cadastros do mesmo paciente."""
        return apenas_digitos(self.cleaned_data.get('cpf'))

    def clean(self):
        dados = super().clean()
        if dados.get('modelo_cobranca') == 'mensalidade' and not dados.get('dia_vencimento'):
            self.add_error('dia_vencimento',
                           'Informe o dia do vencimento para cobrança mensal.')
        if dados.get('usa_nome_social') and not (dados.get('nome_social') or '').strip():
            self.add_error('nome_social',
                           'Informe o nome social ou desmarque a opção acima.')
        return dados

    def save(self, commit=True):
        paciente = super().save(commit=False)

        nome_do_grupo = (self.cleaned_data.get('grupo_nome') or '').strip()
        if nome_do_grupo:
            # Pelo manager com escopo, não pelo `todos`: a busca já nasce
            # limitada ao psicólogo, então não há como encontrar o grupo de
            # outra pessoa por coincidência de nome.
            paciente.grupo, _ = Grupo.objetos.do(self.psicologo).get_or_create(
                nome=nome_do_grupo, defaults={'psicologo': self.psicologo})
        else:
            paciente.grupo = None

        if commit:
            paciente.save()
        return paciente


class FormularioDeResponsavel(forms.ModelForm):
    class Meta:
        model = ResponsavelLegal
        fields = ['nome', 'parentesco', 'cpf', 'telefone', 'email']
        widgets = {
            'cpf': forms.TextInput(attrs={'placeholder': '000.000.000-00'}),
            'telefone': forms.TextInput(attrs={'placeholder': '(00) 00000-0000'}),
        }

    def clean_cpf(self):
        return apenas_digitos(self.cleaned_data.get('cpf'))


class ConjuntoDeResponsaveis(forms.BaseInlineFormSet):
    """PAC-04 — exige ao menos um responsável quando o paciente é menor.

    A obrigatoriedade depende da data de nascimento **que está sendo enviada**,
    não da que está no banco: quem corrige a data de um adulto para uma de
    menor precisa ser cobrado na mesma submissão.
    """

    def __init__(self, *args, e_menor=False, psicologo=None, **kwargs):
        self.e_menor = e_menor
        self.psicologo = psicologo
        super().__init__(*args, **kwargs)

    def clean(self):
        super().clean()
        if not self.e_menor:
            return

        preenchidos = [
            f for f in self.forms
            if f.cleaned_data
            and not f.cleaned_data.get('DELETE')
            and (f.cleaned_data.get('nome') or '').strip()
        ]
        if not preenchidos:
            raise forms.ValidationError(
                'Paciente menor de 18 anos precisa de ao menos um responsável legal.')

    def save(self, commit=True):
        for formulario in self.forms:
            if formulario.instance and self.psicologo is not None:
                formulario.instance.psicologo = self.psicologo
        return super().save(commit=commit)


def construir_conjunto_de_responsaveis(*, dados=None, paciente=None, e_menor=False,
                                       psicologo=None):
    Conjunto = forms.inlineformset_factory(
        Paciente, ResponsavelLegal,
        form=FormularioDeResponsavel, formset=ConjuntoDeResponsaveis,
        extra=1, can_delete=True,
    )
    return Conjunto(dados, instance=paciente, e_menor=e_menor, psicologo=psicologo)
