"""Registrar de uma vez as consultas que já aconteceram.

É o gesto do fim do mês: o psicólogo diz quantas foram, dá data, valor e o
relato de cada uma, e o sistema cria a sessão já pontuada como realizada (o
que gera a conta a receber) e o registro de prontuário ligado a ela.

Mora no `painel` porque costura agenda, financeiro e prontuário — os três não
se conhecem entre si (P23).
"""

from datetime import datetime, time

from django import forms
from django.db import transaction
from django.utils import timezone

from agenda.models import Sessao
from core.formularios import CampoDinheiro
from financeiro import servicos as financeiro
from prontuario import servicos as prontuario

MAXIMO_POR_VEZ = 12


class ConsultaRealizada(forms.Form):
    data = forms.DateField(label='Data')
    hora = forms.TimeField(label='Hora', required=False)
    valor = CampoDinheiro(label='Valor', required=False, min_value=0)
    relato = forms.CharField(label='Prontuário', required=False, strip=True)

    def clean(self):
        dados = super().clean()
        if dados.get('data'):
            dados['inicio'] = timezone.make_aware(
                datetime.combine(dados['data'], dados.get('hora') or time(9)))
            if dados['inicio'] > timezone.now():
                self.add_error('data', 'Esta data ainda não chegou. Para consulta '
                               'futura, use "Agendar próxima sessão".')
        return dados


ConsultasRealizadas = forms.formset_factory(
    ConsultaRealizada, extra=0, min_num=1, validate_min=True,
    max_num=MAXIMO_POR_VEZ, validate_max=True)


@transaction.atomic
def registrar(psicologo, paciente, consultas: list[dict]) -> list:
    """Cria sessão realizada, conta e registro de cada consulta, da mais antiga
    para a mais nova — é a ordem que numera as sessões do paciente."""
    caso = paciente.caso_individual
    registros = []
    for consulta in sorted(consultas, key=lambda c: c['inicio']):
        dia = consulta['inicio'].date()
        valor = consulta['valor']
        sessao = Sessao.todos.create(
            psicologo=psicologo, caso=caso, inicio=consulta['inicio'],
            duracao_min=psicologo.duracao_sessao_padrao, modalidade=caso.modalidade,
            valor=caso.valor_da_sessao(dia) if valor is None else valor)
        financeiro.pontuar_frequencia(sessao, 'realizada')
        registros.append(prontuario.criar_registro(
            psicologo, paciente, dia, sessao, consulta['relato']))
    return registros
