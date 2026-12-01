"""Casos que a grade e o redirecionamento erravam. Cada um foi um bug real."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda.models import Bloqueio, Sessao
from contas.models import HorarioAtendimento
from core.datas import inicio_da_semana
from pacientes.models import Paciente

Psicologo = get_user_model()


def aware(dia, hora):
    return timezone.make_aware(
        datetime.combine(dia, hora), timezone.get_current_timezone())


class GradeCobreOsDados(TestCase):
    """A janela da grade precisa cobrir o que existe, não só o que foi configurado."""

    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'))
        self.paciente = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Joana Prado')
        # Expediente estreito: segunda a sexta, 10h às 16h.
        for dia in range(5):
            HorarioAtendimento.todos.create(
                psicologo=self.ana, dia_semana=dia, inicio=time(10), fim=time(16))
        self.segunda = inicio_da_semana(date.today())
        self.client.force_login(self.ana)

    def _titulos(self):
        grade = self.client.get(reverse('agenda')).context['grade']
        return [e.titulo for c in grade['colunas'] for e, _ in c['blocos']] + \
               [e.titulo for c in grade['colunas'] for e in c['dia_todo']]

    def test_sessao_antes_da_janela_continua_visivel(self):
        """Encaixe às 7h com expediente às 10h não pode sumir da tela."""
        Sessao.todos.create(psicologo=self.ana, caso=self.paciente.caso_individual,
                            inicio=aware(self.segunda, time(7)),
                            duracao_min=50, valor=Decimal('200'))
        self.assertIn('Joana Prado', self._titulos())

    def test_sessao_depois_da_janela_continua_visivel(self):
        Sessao.todos.create(psicologo=self.ana, caso=self.paciente.caso_individual,
                            inicio=aware(self.segunda, time(21)),
                            duracao_min=50, valor=Decimal('200'))
        self.assertIn('Joana Prado', self._titulos())

    def test_sessao_em_dia_sem_expediente_continua_visivel(self):
        """Sábado não é dia de expediente, mas a sessão de sábado existe."""
        sabado = self.segunda + timedelta(days=5)
        Sessao.todos.create(psicologo=self.ana, caso=self.paciente.caso_individual,
                            inicio=aware(sabado, time(11)),
                            duracao_min=50, valor=Decimal('200'))
        self.assertIn('Joana Prado', self._titulos())

    def test_bloqueio_em_dia_sem_expediente_continua_visivel(self):
        domingo = self.segunda + timedelta(days=6)
        Bloqueio.todos.create(
            psicologo=self.ana, titulo='Plantão', tipo='reserva',
            inicio=aware(domingo, time(9)), fim=aware(domingo, time(12)))
        self.assertIn('Plantão', self._titulos())

    def test_nenhum_evento_fica_com_posicao_negativa(self):
        """Topo negativo joga o bloco por cima do cabeçalho da grade."""
        Sessao.todos.create(psicologo=self.ana, caso=self.paciente.caso_individual,
                            inicio=aware(self.segunda, time(6)),
                            duracao_min=50, valor=Decimal('200'))
        grade = self.client.get(reverse('agenda')).context['grade']
        topos = [float(g['topo']) for c in grade['colunas'] for _, g in c['blocos']]
        self.assertTrue(all(t >= 0 for t in topos), f'posições negativas: {topos}')


class RedirecionaParaASemanaCerta(TestCase):
    """`inicio.date()` devolve a data em UTC, não a do consultório."""

    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana',
            valor_sessao_padrao=Decimal('200.00'))
        self.paciente = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Joana Prado')
        self.client.force_login(self.ana)

    def test_sessao_tarde_da_noite_volta_para_a_semana_local(self):
        """Domingo 22h em São Paulo é segunda 01h em UTC: semanas diferentes."""
        domingo = inicio_da_semana(date.today()) + timedelta(days=6)
        sessao = Sessao.todos.create(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            inicio=aware(domingo, time(22)), duracao_min=50, valor=Decimal('200'))

        resposta = self.client.post(reverse('cancelar_sessao', args=[sessao.pk]))
        esperado = f"/agenda/?semana={inicio_da_semana(domingo).isoformat()}"
        self.assertEqual(resposta['Location'], esperado)
