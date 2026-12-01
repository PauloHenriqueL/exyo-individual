"""SES-01 — sessões do dia e pendências no painel."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda.models import Sessao
from pacientes.models import Paciente

Psicologo = get_user_model()


def aware(dia, hora):
    return timezone.make_aware(
        datetime.combine(dia, hora), timezone.get_current_timezone())


class Painel(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'))
        self.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno')
        self.paciente = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Joana Prado')
        self.client.force_login(self.ana)
        self.hoje = date.today()

    def _sessao(self, dia, hora, **extra):
        return Sessao.todos.create(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            inicio=aware(dia, hora), duracao_min=50,
            valor=Decimal('200'), **extra)

    def test_mostra_as_sessoes_do_dia(self):
        self._sessao(self.hoje, time(10))
        self._sessao(self.hoje + timedelta(days=1), time(10))
        sessoes = self.client.get(reverse('painel')).context['sessoes']
        self.assertEqual(len(sessoes), 1)

    def test_ordena_por_horario(self):
        self._sessao(self.hoje, time(15))
        self._sessao(self.hoje, time(9))
        horas = [timezone.localtime(s.inicio).hour
                 for s in self.client.get(reverse('painel')).context['sessoes']]
        self.assertEqual(horas, [9, 15])

    def test_sessao_cancelada_nao_aparece(self):
        self._sessao(self.hoje, time(10), status='cancelada_paciente')
        self.assertEqual(len(self.client.get(reverse('painel')).context['sessoes']), 0)

    def test_navega_entre_dias(self):
        amanha = self.hoje + timedelta(days=1)
        self._sessao(amanha, time(10))
        resposta = self.client.get(reverse('painel'), {'dia': amanha.isoformat()})
        self.assertEqual(len(resposta.context['sessoes']), 1)
        self.assertFalse(resposta.context['e_hoje'])

    def test_dia_invalido_cai_em_hoje(self):
        resposta = self.client.get(reverse('painel'), {'dia': 'nao-e-data'})
        self.assertEqual(resposta.context['dia'], self.hoje)

    def test_dia_sem_sessao_mostra_estado_vazio(self):
        self.assertContains(self.client.get(reverse('painel')),
                            'Nenhuma sessão neste dia')

    def test_nao_vejo_sessao_de_outro_psicologo(self):
        dele = Paciente.todos.create(psicologo=self.bruno, nome_completo='Do Bruno')
        Sessao.todos.create(psicologo=self.bruno, caso=dele.caso_individual,
                            inicio=aware(self.hoje, time(10)),
                            duracao_min=50, valor=Decimal('100'))
        self.assertEqual(len(self.client.get(reverse('painel')).context['sessoes']), 0)

    def test_pendencia_de_frequencia_nao_pontuada(self):
        self._sessao(self.hoje - timedelta(days=3), time(10))  # passou, agendada
        textos = [p.texto for p in
                  self.client.get(reverse('painel')).context['pendencias']]
        self.assertTrue(any('sem frequência pontuada' in t for t in textos))

    def test_sessao_ja_realizada_nao_vira_pendencia(self):
        self._sessao(self.hoje - timedelta(days=3), time(10), status='realizada')
        self.assertEqual(self.client.get(reverse('painel')).context['pendencias'], [])

    def test_sessao_antiga_demais_sai_da_janela_de_45_dias(self):
        self._sessao(self.hoje - timedelta(days=60), time(10))
        self.assertEqual(self.client.get(reverse('painel')).context['pendencias'], [])

    def test_pendencia_de_lista_de_espera(self):
        Paciente.todos.create(psicologo=self.ana, nome_completo='Esperando',
                              status='espera')
        textos = [p.texto for p in
                  self.client.get(reverse('painel')).context['pendencias']]
        self.assertTrue(any('lista de espera' in t for t in textos))

    def test_sem_nada_pendente_mostra_estado_vazio(self):
        self.assertContains(self.client.get(reverse('painel')), 'Nada pendente')
