from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from core.datas import hoje
from core.enderecos import formatar_cep, no_brasil, validar_telefone
from core.formularios import CampoDinheiro, FormularioDoPsicologo

from core.validadores import apenas_digitos, formatar_cpf

from . import servicos
from .models import (
    MODELOS_COBRANCA, TIPOS_DE_CASO, ContatoDeEmergencia, Grupo, Paciente,
    ResponsavelLegal,
)


class CamposDeCobranca(forms.Form):
    """O combinado de cobrança — o mesmo trio no paciente e no atendimento coletivo.

    Não são campos de model do formulário que os usa: a cobrança mora no caso,
    com vigência, e quem grava é `servicos.definir_cobranca`.
    """

    modelo_cobranca = forms.ChoiceField(
        label='Modelo de cobrança', choices=MODELOS_COBRANCA, initial='por_sessao')
    valor_sessao = CampoDinheiro(
        label='Valor da sessão', required=False,
        help_text='Em branco usa o valor padrão do consultório. '
                  'Na mensalidade, é o valor do mês.')
    dia_vencimento = forms.IntegerField(
        label='Dia do vencimento', required=False, min_value=1, max_value=31,
        help_text='Usado quando o modelo de cobrança é mensalidade.')

    def _cobranca_inicial(self, caso):
        condicao = caso.condicao_em()
        if condicao is not None:
            self.initial.setdefault('modelo_cobranca', condicao.modelo)
            self.initial.setdefault('valor_sessao', condicao.valor)
            self.initial.setdefault('dia_vencimento', condicao.dia_vencimento)

    def _validar_cobranca(self, dados):
        if dados.get('modelo_cobranca') == 'mensalidade' and not dados.get('dia_vencimento'):
            self.add_error('dia_vencimento',
                           'Informe o dia do vencimento para cobrança mensal.')

    def _cobranca(self) -> dict:
        dados = self.cleaned_data
        return {'modelo': dados['modelo_cobranca'], 'valor': dados.get('valor_sessao'),
                'dia_vencimento': dados.get('dia_vencimento')}


CAMPOS_DE_ENDERECO = [
    'pais', 'cep', 'logradouro', 'numero', 'complemento', 'bairro', 'cidade',
    'uf', 'estado_exterior',
]
CAMPOS_DE_PERFIL = [
    'profissao', 'estado_civil', 'documento_estrangeiro', 'medicamento',
    'data_primeira_sessao',
]


class FormularioDePaciente(CamposDeCobranca, FormularioDoPsicologo):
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
    class Meta:
        model = Paciente
        fields = [
            'nome_completo', 'nome_social', 'usa_nome_social',
            'cpf', 'rg', 'data_nascimento', 'genero',
            'email', 'celular', 'telefone',
            *CAMPOS_DE_ENDERECO, *CAMPOS_DE_PERFIL,
            'modalidade', 'status', 'observacoes',
        ]
        widgets = {
            'cpf': forms.TextInput(attrs={'placeholder': '000.000.000-00'}),
            'celular': forms.TextInput(attrs={'placeholder': '(00) 00000-0000'}),
            'telefone': forms.TextInput(attrs={'placeholder': '(00) 0000-0000'}),
            'data_nascimento': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'data_primeira_sessao': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            # O `x-model` liga o país à troca entre a lista de UF e o estado
            # escrito à mão (`pacientes/_endereco.html`).
            'pais': forms.TextInput(attrs={'x-model': 'pais'}),
            'cep': forms.TextInput(attrs={'placeholder': '00000-000'}),
            'medicamento': forms.Textarea(attrs={'rows': 2}),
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
        if self.instance.pk:
            self._cobranca_inicial(self.instance.caso_individual)

        # Guardamos só dígitos, mas ninguém lê "52998224725".
        if self.instance.pk and self.instance.cpf:
            self.initial['cpf'] = formatar_cpf(self.instance.cpf)
        if self.instance.pk:
            self.initial['cep'] = formatar_cep(self.instance.cep)

        # Sugere os grupos que já existem sem impedir um nome novo.
        if self.psicologo is not None:
            self.grupos_existentes = list(
                Grupo.objetos.do(self.psicologo).values_list('nome', flat=True))
        else:
            self.grupos_existentes = []

    def _secao_preenchida(self, campos) -> bool:
        return any(self[c].errors or (c != 'pais' and self[c].value()) for c in campos)

    # Endereço e perfil são opcionais e ficam recolhidos na tela; a seção abre
    # sozinha quando tem algo para mostrar — um valor ou um erro.
    @property
    def endereco_preenchido(self) -> bool:
        return self._secao_preenchida(CAMPOS_DE_ENDERECO)

    @property
    def perfil_preenchido(self) -> bool:
        return self._secao_preenchida(CAMPOS_DE_PERFIL)

    def clean_cpf(self):
        """CPF é guardado só com dígitos: assim '529.982.247-25' e
        '52998224725' não viram dois cadastros do mesmo paciente."""
        return apenas_digitos(self.cleaned_data.get('cpf'))

    def clean(self):
        dados = super().clean()
        self._validar_cobranca(dados)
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
            servicos.definir_cobranca(paciente.caso_individual, **self._cobranca())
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


class ConjuntoDoPsicologo(forms.BaseInlineFormSet):
    """Conjunto de registros pendurados no paciente: o dono vem de quem edita."""

    def __init__(self, *args, psicologo=None, **kwargs):
        self.psicologo = psicologo
        super().__init__(*args, **kwargs)

    def save(self, commit=True):
        for formulario in self.forms:
            formulario.instance.psicologo = self.psicologo
        return super().save(commit=commit)


class ConjuntoDeResponsaveis(ConjuntoDoPsicologo):
    """PAC-04 — exige ao menos um responsável quando o paciente é menor.

    A obrigatoriedade depende da data de nascimento **que está sendo enviada**,
    não da que está no banco: quem corrige a data de um adulto para uma de
    menor precisa ser cobrado na mesma submissão.
    """

    def __init__(self, *args, e_menor=False, **kwargs):
        self.e_menor = e_menor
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


def construir_conjunto_de_responsaveis(*, dados=None, paciente=None, e_menor=False,
                                       psicologo=None):
    Conjunto = forms.inlineformset_factory(
        Paciente, ResponsavelLegal,
        form=FormularioDeResponsavel, formset=ConjuntoDeResponsaveis,
        extra=1, can_delete=True,
    )
    return Conjunto(dados, instance=paciente, e_menor=e_menor, psicologo=psicologo)


def construir_conjunto_de_contatos(*, dados=None, paciente=None, psicologo=None,
                                   iniciais=None):
    """Até dois contatos de emergência, na ordem em que foram dados.

    `iniciais` preenche as linhas em branco com o que veio do convite de
    cadastro, para o psicólogo revisar.
    """
    Conjunto = forms.inlineformset_factory(
        Paciente, ContatoDeEmergencia,
        fields=['nome', 'parentesco', 'telefone'], formset=ConjuntoDoPsicologo,
        extra=2, max_num=2, validate_max=True, can_delete=True,
        widgets={'telefone': forms.TextInput(attrs={'placeholder': '(00) 00000-0000'})},
    )
    return Conjunto(dados, instance=paciente, psicologo=psicologo, initial=iniciais)


class FormularioDeCaso(CamposDeCobranca):
    """Atendimento de casal, família ou grupo: quem participa, quem paga e
    como se cobra. O atendimento individual não passa por aqui — ele nasce
    com o cadastro do paciente."""

    tipo = forms.ChoiceField(
        label='Tipo', choices=[t for t in TIPOS_DE_CASO if t[0] != 'individual'])
    nome = forms.CharField(
        label='Nome do atendimento', max_length=120, required=False,
        help_text='Como você o chama. Em branco, usa os nomes de quem participa.')
    participantes = forms.ModelMultipleChoiceField(
        label='Quem participa', queryset=Paciente.objetos.nenhum(),
        widget=forms.CheckboxSelectMultiple)
    pagador_paciente = forms.ModelChoiceField(
        label='Quem paga', queryset=Paciente.objetos.nenhum(), required=False,
        empty_label='O primeiro participante',
        help_text='Um dos participantes, ou preencha abaixo se for alguém de fora.')
    pagador_nome = forms.CharField(
        label='Pagador de fora — nome', max_length=150, required=False)
    pagador_cpf = forms.CharField(
        label='Pagador de fora — CPF', max_length=14, required=False,
        widget=forms.TextInput(attrs={'placeholder': '000.000.000-00'}))
    pagador_email = forms.EmailField(label='Pagador de fora — e-mail', required=False)

    def __init__(self, *args, psicologo, caso=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.psicologo = psicologo
        self.caso = caso
        pacientes = Paciente.objetos.do(psicologo).exclude(status='inativo')
        if caso is not None:
            # Quem já participa continua na lista mesmo se ficou inativo.
            pacientes = Paciente.objetos.do(psicologo).filter(
                Q(pk__in=[p.pk for p in caso.pacientes]) | ~Q(status='inativo'))
            self.initial.update({
                'tipo': caso.tipo, 'nome': caso.nome,
                'participantes': [p.pk for p in caso.pacientes],
                'pagador_paciente': caso.pagador_paciente_id,
                'pagador_nome': caso.pagador_nome,
                'pagador_cpf': formatar_cpf(caso.pagador_cpf),
                'pagador_email': caso.pagador_email,
            })
            self._cobranca_inicial(caso)
        for campo in ('participantes', 'pagador_paciente'):
            self.fields[campo].queryset = pacientes
            self.fields[campo].label_from_instance = lambda p: p.rotulo

    def clean_pagador_cpf(self):
        return apenas_digitos(self.cleaned_data.get('pagador_cpf'))

    def clean(self):
        dados = super().clean()
        self._validar_cobranca(dados)
        participantes = dados.get('participantes')
        if participantes is not None and len(participantes) < 2:
            self.add_error('participantes',
                           'Um atendimento coletivo tem ao menos duas pessoas.')
        pagador = dados.get('pagador_paciente')
        if pagador and participantes is not None and pagador not in participantes:
            self.add_error('pagador_paciente', 'Quem paga precisa ser um dos participantes.')
        if pagador and (dados.get('pagador_nome') or dados.get('pagador_cpf')):
            self.add_error('pagador_nome',
                           'O pagador é um participante ou uma pessoa de fora, não os dois.')
        if dados.get('pagador_cpf') and not dados.get('pagador_nome'):
            self.add_error('pagador_nome', 'Informe o nome de quem paga.')
        return dados

    def save(self):
        dados = self.cleaned_data
        identidade = {
            'tipo': dados['tipo'], 'nome': dados['nome'].strip(),
            'pagador_paciente': dados['pagador_paciente'],
            'pagador_nome': dados['pagador_nome'].strip(),
            'pagador_cpf': dados['pagador_cpf'], 'pagador_email': dados['pagador_email'],
        }
        if self.caso is None:
            return servicos.abrir_caso(
                self.psicologo, dados['participantes'], **identidade, **self._cobranca())
        return servicos.alterar_caso(
            self.caso, dados['participantes'], **identidade, **self._cobranca())


class FormularioDoConvite(forms.Form):
    """O que o **paciente** preenche pelo link de cadastro.

    `Form`, e não `ModelForm`: nada aqui grava paciente nem consulta o banco —
    quem preenche é anônimo e não alcança tabela clínica. O resultado é um
    dicionário que espera no convite a revisão do psicólogo. Os campos e as
    regras de formato, porém, são os do `Paciente`: o que entra pela porta
    pública não pode ser mais frouxo do que o que entra pela de dentro.

    Pede o mínimo (LGPD): só o que a pessoa sabe de si. Gênero, cobrança e o
    que é do atendimento ficam para o psicólogo completar na revisão.
    """

    CAMPOS_DO_PACIENTE = [
        'nome_completo', 'nome_social', 'cpf', 'documento_estrangeiro',
        'data_nascimento', 'estado_civil', 'profissao', 'celular', 'email',
        *CAMPOS_DE_ENDERECO,
    ]
    OBRIGATORIOS = ['nome_completo', 'data_nascimento', 'celular',
                    'pais', 'logradouro', 'numero', 'cidade']
    # Endereço de fora não tem CEP de oito números, bairro nem UF.
    OBRIGATORIOS_NO_BRASIL = ['cep', 'bairro', 'uf']

    emergencia1_nome = forms.CharField(label='Nome', max_length=150)
    emergencia1_parentesco = forms.CharField(
        label='Parentesco', max_length=60, required=False,
        widget=forms.TextInput(attrs={'placeholder': 'Mãe, irmão, amiga…'}))
    emergencia1_telefone = forms.CharField(label='Telefone', max_length=20)
    emergencia2_nome = forms.CharField(label='Nome', max_length=150, required=False)
    emergencia2_parentesco = forms.CharField(
        label='Parentesco', max_length=60, required=False)
    emergencia2_telefone = forms.CharField(label='Telefone', max_length=20, required=False)
    consentimento = forms.BooleanField(
        label='Li o aviso de privacidade e concordo em enviar estes dados',
        error_messages={'required': 'Para enviar o cadastro, é preciso concordar '
                                    'com o aviso de privacidade.'})

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields.update(forms.fields_for_model(
            Paciente, fields=self.CAMPOS_DO_PACIENTE,
            widgets=FormularioDePaciente.Meta.widgets))
        obrigatorios = self.OBRIGATORIOS + (
            self.OBRIGATORIOS_NO_BRASIL if no_brasil(self['pais'].value()) else [])
        for campo in obrigatorios:
            self.fields[campo].required = True

    def clean_cpf(self):
        return apenas_digitos(self.cleaned_data.get('cpf'))

    def clean_data_nascimento(self):
        nascimento = self.cleaned_data['data_nascimento']
        if nascimento > hoje():
            raise ValidationError('A data de nascimento não pode estar no futuro.')
        return nascimento

    def clean(self):
        dados = super().clean()
        for campo in ('emergencia1_telefone', 'emergencia2_telefone'):
            try:
                validar_telefone(dados.get(campo), dados.get('pais'))
            except ValidationError as erro:
                self.add_error(campo, erro)
        if dados.get('emergencia2_nome') and not dados.get('emergencia2_telefone'):
            self.add_error('emergencia2_telefone', 'Informe o telefone deste contato.')

        # As regras de país do cadastro, pelo próprio model — só em memória.
        paciente = Paciente(**{c: dados[c] for c in self.CAMPOS_DO_PACIENTE if c in dados})
        try:
            paciente.clean()
        except ValidationError as erro:
            self.add_error(None, erro)
        return {**dados, **forms.model_to_dict(paciente, fields=CAMPOS_DE_ENDERECO)}

    def respostas(self) -> dict:
        """O que fica guardado no convite: só texto, nos nomes que o
        formulário de paciente do psicólogo entende."""
        dados = self.cleaned_data
        return {
            **{c: dados[c] for c in self.CAMPOS_DO_PACIENTE},
            'data_nascimento': dados['data_nascimento'].isoformat(),
            'contatos_de_emergencia': [
                {campo: dados[f'emergencia{n}_{campo}']
                 for campo in ('nome', 'parentesco', 'telefone')}
                for n in (1, 2) if dados[f'emergencia{n}_nome']],
            'consentimento_em': timezone.now().isoformat(),
        }
