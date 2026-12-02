from datetime import timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, BaseUserCreationForm
from django.forms import EmailInput, PasswordInput
from django.utils import timezone

from core.datas import hoje
from core.formularios import CampoDinheiro, FormularioDoPsicologo

from . import abordagens as catalogo
from . import servicos
from .models import HorarioAtendimento, RegimeFiscal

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


class FormularioDeCriarConta(BaseUserCreationForm):
    """A porta de entrada (ADR-094): o login e o CRP, e mais nada.

    O CRP fica aqui porque é condição de entrada: sem registro não há conta.
    Nome, CPF e telefone saíram para o quiz — pedir documento antes de a pessoa
    ver o produto era o maior atrito do cadastro.
    """

    # Dentro dela um segundo envio idêntico ainda é o mesmo gesto (ADR-126).
    JANELA_DO_DUPLO_ENVIO = timedelta(minutes=5)

    class Meta:
        model = Psicologo
        fields = ['email', 'crp']
        widgets = {
            'email': EmailInput(attrs={
                'autocomplete': 'email', 'placeholder': 'voce@exemplo.com.br'}),
            'crp': forms.TextInput(attrs={'placeholder': '04/12345'}),
        }
        error_messages = {
            # "Psicólogo com este e-mail já existe" é verdade e não ajuda quem
            # acabou de criar a conta e acha que falhou.
            'email': {'unique': (
                'Este e-mail já tem uma conta. Entre com ela — e, se não lembrar '
                'a senha, use “Esqueci minha senha”. Se você acabou de se '
                'cadastrar, deu certo: é só entrar.')},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['crp'].required = True
        # Só esta tela cria conta incompleta: é ela que tem o quiz em seguida.
        self.instance.quiz_concluido_em = None

    def clean_email(self):
        return self.cleaned_data['email'].lower()

    def envio_repetido(self):
        """A conta que este mesmo envio acabou de criar, se for o caso (ADR-126).

        Dois cliques no botão criam a conta no primeiro e recebem "e-mail já
        cadastrado" no segundo, que chega sem o cookie de sessão do primeiro.
        A assinatura do duplo clique é **tudo** igual — e-mail, senha e CRP —
        numa conta recém-criada. Fora da janela isto viraria um login paralelo;
        com o CRP diferente, jogaria fora a correção que a pessoa digitou.
        """
        email = (self.data.get('email') or '').strip().lower()
        conta = Psicologo.objects.filter(email=email).first()
        if (conta is not None
                and timezone.now() - conta.criado_em <= self.JANELA_DO_DUPLO_ENVIO
                and conta.crp == (self.data.get('crp') or '').strip()
                and conta.check_password(self.data.get('password1') or '')):
            return conta
        return None


# ── Campos compartilhados entre o quiz e Configurações ──────────────────────

_ESCREVA_QUAL = forms.TextInput(attrs={'placeholder': 'Escreva qual'})

_WIDGETS_DE_CONTATO = {
    'cpf': forms.TextInput(attrs={'placeholder': '000.000.000-00'}),
    'telefone': forms.TextInput(attrs={'placeholder': '(00) 00000-0000'}),
}

_WIDGETS_DA_CLINICA = {
    'telefone_clinica': forms.TextInput(attrs={'placeholder': '(00) 0000-0000'}),
    'cep': forms.TextInput(attrs={'placeholder': '00000-000'}),
    'uf': forms.TextInput(attrs={'maxlength': 2, 'placeholder': 'MG'}),
}

CAMPOS_DA_CLINICA = [
    'nome_clinica', 'telefone_clinica',
    'cep', 'logradouro', 'numero', 'complemento', 'bairro', 'cidade', 'uf',
]


class CamposDeComoAtende(forms.Form):
    """Abordagens, outras áreas e formas de atendimento (ADR-107).

    Liga cada catálogo ao seu campo de texto: marcou "Outra", escreve;
    desmarcou, o texto some. Ele não é limpo só na tela — gravado com a opção
    desmarcada, `abordagem_descrita` continuaria mostrando algo que a pessoa
    tirou.
    """

    CAMPOS = ['abordagens', 'abordagem_outra', 'outras_areas', 'area_outra',
              'atende_online', 'atende_presencial']
    WIDGETS = {'abordagem_outra': _ESCREVA_QUAL, 'area_outra': _ESCREVA_QUAL}
    _TEXTO_DE_OUTRA = {'abordagens': 'abordagem_outra', 'outras_areas': 'area_outra'}

    abordagens = forms.MultipleChoiceField(
        label='Abordagens', choices=catalogo.ABORDAGENS, required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text='Marque quantas quiser. Não achou a sua? Marque “Outra” e escreva.')
    outras_areas = forms.MultipleChoiceField(
        label='Outras áreas de atuação', choices=catalogo.AREAS, required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text='O que você faz além da clínica. Deixe em branco se atende só '
                  'no consultório.')

    def clean(self):
        dados = super().clean()
        for lista, escrito in self._TEXTO_DE_OUTRA.items():
            if catalogo.OUTRA not in dados.get(lista, []):
                dados[escrito] = ''
            elif not dados.get(escrito):
                self.add_error(escrito, 'Escreva qual, ou desmarque “Outra”.')
        if not dados.get('atende_online') and not dados.get('atende_presencial'):
            self.add_error('atende_presencial', 'Marque pelo menos uma forma de atendimento.')
        return dados


class NormalizaUF:
    def clean_uf(self):
        return (self.cleaned_data.get('uf') or '').upper()


# ── Quiz de cadastro (ADR-071, ADR-094) ─────────────────────────────────────

class FormularioQuemEVoce(forms.ModelForm):
    """O que vai impresso em todo documento. Vazio no banco até aqui (ADR-094)."""

    class Meta:
        model = Psicologo
        fields = ['nome_completo', 'cpf', 'telefone']
        widgets = _WIDGETS_DE_CONTATO

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.required = True


class FormularioComoAtende(CamposDeComoAtende, forms.ModelForm):
    class Meta:
        model = Psicologo
        fields = CamposDeComoAtende.CAMPOS
        widgets = CamposDeComoAtende.WIDGETS

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['abordagens'].label = 'Qual é a sua abordagem?'
        self.fields['abordagens'].required = True
        self.fields['outras_areas'].label = 'Atua em alguma outra área?'
        # Na primeira vez nada vem marcado: o "presencial" que o banco tem por
        # padrão não é resposta de ninguém.
        if not self.instance.abordagens:
            self.initial['atende_presencial'] = False


class FormularioRegimeEOpcoes(forms.ModelForm):
    """Regime fiscal e os dois recursos que só ligam por escolha.

    A escrita assistida (ADR-127) e os lembretes (ADR-144) são perguntados
    aqui, e não só escondidos em Configurações — e nascem desmarcados:
    perguntar não é inscrever.
    """

    regime = forms.ChoiceField(
        label='Você atende como', choices=RegimeFiscal.choices,
        widget=forms.RadioSelect)
    lembretes_whatsapp = forms.BooleanField(
        label='Quero receber meus lembretes por WhatsApp', required=False)

    class Meta:
        model = Psicologo
        fields = ['usa_ia_no_prontuario']
        labels = {
            'usa_ia_no_prontuario': 'Quero escrever o prontuário falando, com apoio de IA',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        perfil = self.instance.perfil_fiscal
        if perfil is not None:
            self.initial['regime'] = perfil.regime
        self.initial['lembretes_whatsapp'] = self.instance.whatsapp_ligado

    def save(self, commit=True):
        psicologo = super().save(commit=False)
        # O interruptor-mestre e os dois resumos do próprio psicólogo, nos
        # horários padrão do model. O lembrete ao paciente não é tocado: ele
        # depende do consentimento de cada um.
        ligar = self.cleaned_data['lembretes_whatsapp']
        psicologo.whatsapp_ligado = ligar
        psicologo.whatsapp_agenda_manha = ligar
        psicologo.whatsapp_pendencias_semana = ligar
        if commit:
            psicologo.save()
            servicos.definir_regime_inicial(psicologo, self.cleaned_data['regime'])
        return psicologo


class FormularioDePadroes(forms.ModelForm):
    """O que a agenda e o financeiro propõem quando o paciente não tem regra própria."""

    valor_sessao_padrao = CampoDinheiro(label='Valor padrão da sessão')

    class Meta:
        model = Psicologo
        fields = ['valor_sessao_padrao', 'duracao_sessao_padrao', 'cobrar_falta']


class FormularioDaClinica(NormalizaUF, forms.ModelForm):
    class Meta:
        model = Psicologo
        fields = CAMPOS_DA_CLINICA
        widgets = _WIDGETS_DA_CLINICA

    def clean(self):
        dados = super().clean()
        # Quem atende só online não tem endereço de consultório para dar, e
        # travar o cadastro nele seria inventar uma exigência que a profissão
        # não faz.
        if self.instance.atende_presencial:
            for campo in ['cep', 'logradouro', 'numero', 'bairro', 'cidade', 'uf']:
                if not dados.get(campo):
                    self.add_error(
                        campo, 'Quem atende presencialmente precisa informar o endereço.')
        return dados


PASSOS_DO_QUIZ = [
    (FormularioQuemEVoce, 'Quem é você'),
    (FormularioComoAtende, 'Sua abordagem e como você atende'),
    (FormularioRegimeEOpcoes, 'Regime fiscal e recursos'),
    (FormularioDePadroes, 'Padrões do consultório'),
    (FormularioDaClinica, 'Onde você atende'),
]


# ── Configurações ───────────────────────────────────────────────────────────

class FormularioDoConsultorio(CamposDeComoAtende, NormalizaUF, forms.ModelForm):
    """CONT-04 — dados do profissional e padrões que a agenda e o financeiro usam."""

    class Meta:
        model = Psicologo
        fields = [
            'nome_completo', 'crp', 'cpf', 'telefone',
            *CamposDeComoAtende.CAMPOS, *CAMPOS_DA_CLINICA,
            'valor_sessao_padrao', 'duracao_sessao_padrao', 'cobrar_falta',
            'formato_titulo_evento', 'usa_ia_no_prontuario',
        ]
        labels = {'usa_ia_no_prontuario': 'Escrever o prontuário falando, com apoio de IA'}
        widgets = {
            'crp': forms.TextInput(attrs={'placeholder': '04/12345'}),
            **_WIDGETS_DE_CONTATO, **CamposDeComoAtende.WIDGETS, **_WIDGETS_DA_CLINICA,
            'formato_titulo_evento': forms.TextInput(
                attrs={'placeholder': 'Consulta'}),
        }

    # Sem isto o Django recusa "180,00" e exige "180.00" — o contrário do que
    # uma pessoa no Brasil digita.
    valor_sessao_padrao = CampoDinheiro(label='Valor padrão da sessão')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['nome_completo'].required = True


class FormularioDeTrocaDeRegime(forms.Form):
    """A troca de regime tem data: o passado continua lido com o regime da época."""

    regime = forms.ChoiceField(
        label='Passar a atender como', choices=RegimeFiscal.choices,
        widget=forms.RadioSelect)
    a_partir_de = forms.DateField(
        label='A partir de', initial=hoje,
        widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        help_text='O financeiro anterior a esta data continua como está.')

    def clean_a_partir_de(self):
        dia = self.cleaned_data['a_partir_de']
        # O passado não se reescreve por tela (ADR-022).
        if dia < hoje():
            raise forms.ValidationError('A troca vale de hoje em diante.')
        return dia


class FormularioDeHorario(FormularioDoPsicologo):
    """CONT-05 — uma faixa de atendimento."""

    class Meta:
        model = HorarioAtendimento
        fields = ['dia_semana', 'inicio', 'fim']
        widgets = {
            'inicio': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'fim': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
        }
