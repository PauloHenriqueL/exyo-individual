from datetime import date, datetime, time, timedelta

from django import forms
from django.utils import timezone

from core.formularios import CampoDinheiro, FormularioDoPsicologo
from pacientes.models import INICIATIVA_DO_TIPO, Caso, Desfecho

from . import servicos
from .models import Bloqueio, Recorrencia, Sessao


def _aware(dia, hora):
    return timezone.make_aware(
        datetime.combine(dia, hora), timezone.get_current_timezone())


def _campo_de_caso(formulario) -> None:
    """Quem pode ser agendado: atendimento em curso, de paciente não inativo.

    Agendar para quem saiu é engano, não opção. O rótulo do caso individual é
    o do paciente, então a lista continua parecendo uma lista de pacientes.
    """
    campo = formulario.fields['caso']
    campo.label = 'Paciente ou atendimento'
    campo.queryset = (
        Caso.objetos.do(formulario.psicologo).abertos()
        .exclude(tipo='individual', participacoes__paciente__status='inativo')
        .com_participantes()
        if formulario.psicologo else Caso.objetos.nenhum())
    campo.label_from_instance = lambda caso: caso.rotulo


class FormularioDeRecorrencia(FormularioDoPsicologo):
    """AGD-03 — o horário fixo de um atendimento."""

    class Meta:
        model = Recorrencia
        fields = ['caso', 'dia_semana', 'hora', 'duracao_min',
                  'modalidade', 'frequencia', 'data_inicio', 'data_fim']
        widgets = {
            'hora': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'data_inicio': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'data_fim': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from contas.models import DIAS_DA_SEMANA
        self.fields['dia_semana'].widget = forms.Select(choices=DIAS_DA_SEMANA)
        _campo_de_caso(self)
        if self.psicologo:
            self.fields['duracao_min'].initial = self.psicologo.duracao_sessao_padrao
        self.fields['data_inicio'].initial = date.today()


class FormularioDeSessao(FormularioDoPsicologo):
    """AGD-02 — agendar sessão.

    Data e hora são campos separados, e não um `datetime-local`: é assim que se
    pensa ao marcar ("quinta às 14h"), e o seletor nativo de datetime é ruim.
    """

    data = forms.DateField(label='Data', widget=forms.DateInput(
        attrs={'type': 'date'}, format='%Y-%m-%d'))
    hora = forms.TimeField(label='Hora', widget=forms.TimeInput(
        attrs={'type': 'time'}, format='%H:%M'))
    valor = CampoDinheiro(label='Valor da sessão', required=False)
    confirmar_conflito = forms.BooleanField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Sessao
        fields = ['caso', 'duracao_min', 'modalidade', 'valor']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _campo_de_caso(self)

        if self.psicologo:
            self.fields['duracao_min'].initial = self.psicologo.duracao_sessao_padrao

        if self.instance.pk:
            local = timezone.localtime(self.instance.inicio)
            self.initial.setdefault('data', local.date())
            self.initial.setdefault('hora', local.time())

        # Mostra, já preenchido, o valor que a sessão terá — o combinado do
        # paciente ou o padrão do consultório (P11) — em vez do campo vazio.
        # Fica editável; em branco, o `clean` recalcula ao salvar.
        if not self.is_bound and self.initial.get('valor') is None:
            caso = self._caso_das_iniciais()
            if caso is not None:
                self.initial['valor'] = caso.valor_da_sessao()

        self.avisos = []

    def _caso_das_iniciais(self):
        bruto = self.initial.get('caso')
        if not bruto:
            return None
        try:
            return self.fields['caso'].queryset.get(pk=bruto)
        except (Caso.DoesNotExist, ValueError, TypeError):
            return None

    def clean(self):
        dados = super().clean()
        dia, hora = dados.get('data'), dados.get('hora')
        duracao = dados.get('duracao_min')
        caso = dados.get('caso')

        if not (dia and hora and duracao):
            return dados

        inicio = _aware(dia, hora)
        fim = inicio + timedelta(minutes=duracao)
        self.instance.inicio = inicio

        # Valor congelado agora: reajuste futuro não reescreve o combinado (P11).
        if dados.get('valor') is None and caso:
            dados['valor'] = caso.valor_da_sessao(dia)
            self.instance.valor = dados['valor']

        colisoes = servicos.conflitos(
            self.psicologo, inicio, fim, ignorar_sessao=self.instance.pk)
        if colisoes and not dados.get('confirmar_conflito'):
            raise forms.ValidationError(
                'Este horário já tem: ' + '; '.join(colisoes)
                + '. Confirme abaixo se quiser marcar mesmo assim.')

        if servicos.fora_do_horario_de_atendimento(self.psicologo, inicio, fim):
            self.avisos.append(
                'Este horário está fora do seu expediente cadastrado em '
                'Meu consultório. A sessão foi marcada assim mesmo.')

        return dados

    def save(self, commit=True):
        sessao = super().save(commit=False)
        sessao.inicio = _aware(self.cleaned_data['data'], self.cleaned_data['hora'])
        # Editar uma ocorrência de série a torna intocável pelo gerador: quem
        # remarcou "só a semana que vem" não pode perder isso no próximo cron.
        if sessao.pk and sessao.recorrencia_id:
            sessao.editada_manualmente = True
        if commit:
            sessao.save()
        return sessao


class FormularioDeBloqueio(FormularioDoPsicologo):
    """AGD-05 — bloquear tempo."""

    data = forms.DateField(label='Data', widget=forms.DateInput(
        attrs={'type': 'date'}, format='%Y-%m-%d'))
    hora_inicio = forms.TimeField(label='Início', required=False,
                                  widget=forms.TimeInput(attrs={'type': 'time'}))
    hora_fim = forms.TimeField(label='Fim', required=False,
                               widget=forms.TimeInput(attrs={'type': 'time'}))

    class Meta:
        model = Bloqueio
        fields = ['titulo', 'tipo', 'dia_todo']

    def clean(self):
        dados = super().clean()
        dia = dados.get('data')
        if not dia:
            return dados

        if dados.get('dia_todo'):
            inicio, fim = _aware(dia, time.min), _aware(dia, time.max)
        else:
            if not dados.get('hora_inicio') or not dados.get('hora_fim'):
                raise forms.ValidationError(
                    'Informe início e fim, ou marque "dia todo".')
            inicio = _aware(dia, dados['hora_inicio'])
            fim = _aware(dia, dados['hora_fim'])
            if inicio >= fim:
                self.add_error('hora_fim', 'O fim precisa ser depois do início.')
                return dados

        self.instance.inicio = inicio
        self.instance.fim = fim
        return dados


class FormularioDeDesfecho(forms.ModelForm):
    """Como o atendimento terminou. A regra de escrita está em
    `servicos.encerrar_caso`; aqui só se colhem os dados."""

    class Meta:
        model = Desfecho
        fields = ['tipo', 'iniciativa', 'data', 'motivo']
        widgets = {
            'data': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'motivo': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['data'].initial = date.today()
        # Desistência e interrupção já dizem de quem partiu.
        self.fields['iniciativa'].required = False

    def clean(self):
        dados = super().clean()
        dados['iniciativa'] = (
            INICIATIVA_DO_TIPO.get(dados.get('tipo')) or dados.get('iniciativa'))
        if not dados['iniciativa']:
            self.add_error('iniciativa', 'Informe de quem partiu.')
        return dados
