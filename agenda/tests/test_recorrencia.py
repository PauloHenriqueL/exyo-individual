"""AGD-03 (recorrência materializada) e AGD-04 (o cron que estende)."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda import servicos
from agenda.models import SEMANAS_MATERIALIZADAS, Recorrencia, Sessao
from pacientes.models import Paciente
from pacientes.servicos import definir_cobranca

Psicologo = get_user_model()


class BaseDeRecorrencia(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'))
        self.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        self.paciente = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Joana Prado')
        self.client.force_login(self.ana)

    def criar(self, **extra):
        campos = dict(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            dia_semana=2, hora=time(10), duracao_min=50,
            frequencia='semanal', data_inicio=date.today(), ativa=True)
        campos.update(extra)
        return Recorrencia.todos.create(**campos)


class Materializacao(BaseDeRecorrencia):
    def test_cria_a_janela_de_oito_semanas(self):
        """O número exato depende do dia da semana em que hoje cai; o que
        importa é cobrir a janela sem passar dela."""
        r = self.criar()
        criadas = servicos.materializar(r)
        limite = date.today() + timedelta(weeks=SEMANAS_MATERIALIZADAS)

        self.assertGreaterEqual(criadas, SEMANAS_MATERIALIZADAS)
        ultima = timezone.localtime(r.sessoes.order_by('-inicio').first().inicio).date()
        self.assertLessEqual(ultima, limite)
        self.assertGreaterEqual(ultima, limite - timedelta(days=7),
                                'a janela precisa chegar perto do limite')

    def test_e_idempotente(self):
        r = self.criar()
        primeira = servicos.materializar(r)
        segunda = servicos.materializar(r)
        self.assertGreater(primeira, 0)
        self.assertEqual(segunda, 0, 'rodar de novo não pode duplicar')

    def test_quinzenal_cria_metade(self):
        semanal = servicos.materializar(self.criar())
        Sessao.todos.all().delete()
        quinzenal = servicos.materializar(self.criar(frequencia='quinzenal'))
        self.assertLess(quinzenal, semanal)

    def test_respeita_a_data_final(self):
        r = self.criar(data_fim=date.today() + timedelta(weeks=2))
        criadas = servicos.materializar(r)
        self.assertLessEqual(criadas, 3)

    def test_recorrencia_inativa_nao_gera(self):
        self.assertEqual(servicos.materializar(self.criar(ativa=False)), 0)

    def test_sessoes_apontam_para_a_recorrencia(self):
        r = self.criar()
        servicos.materializar(r)
        self.assertTrue(all(s.recorrencia_id == r.pk for s in r.sessoes.all()))

    def test_valor_vem_do_paciente_no_momento_da_criacao(self):
        definir_cobranca(self.paciente.caso_individual, valor=Decimal('300.00'))
        r = self.criar()
        servicos.materializar(r)
        self.assertEqual(r.sessoes.first().valor, Decimal('300.00'))

    def test_primeira_ocorrencia_cai_no_dia_da_semana_pedido(self):
        r = self.criar(dia_semana=4)  # sexta
        servicos.materializar(r)
        locais = [timezone.localtime(s.inicio).weekday() for s in r.sessoes.all()]
        self.assertEqual(set(locais), {4})


class RemarcarUmaSemanaSo(BaseDeRecorrencia):
    """O caso que decidiu a P12: 'o paciente remarcou só a semana que vem'."""

    def test_remarcar_uma_ocorrencia_nao_move_as_outras(self):
        r = self.criar()
        servicos.materializar(r)
        alvo = r.sessoes.order_by('inicio')[1]
        antes = [s.pk for s in r.sessoes.exclude(pk=alvo.pk).order_by('inicio')]

        local = timezone.localtime(alvo.inicio)
        self.client.post(reverse('editar_sessao', args=[alvo.pk]), {
            'caso': self.paciente.caso_individual.pk,
            'data': local.date().isoformat(),
            'hora': '15:00',
            'duracao_min': '50', 'modalidade': 'presencial', 'valor': '',
            'confirmar_conflito': 'on',
        })

        alvo.refresh_from_db()
        self.assertEqual(timezone.localtime(alvo.inicio).hour, 15)
        depois = [s.pk for s in r.sessoes.exclude(pk=alvo.pk).order_by('inicio')]
        self.assertEqual(antes, depois, 'as demais ocorrências ficam onde estavam')

    def test_ocorrencia_editada_vira_intocavel_pelo_gerador(self):
        r = self.criar()
        servicos.materializar(r)
        alvo = r.sessoes.order_by('inicio')[1]
        local = timezone.localtime(alvo.inicio)

        self.client.post(reverse('editar_sessao', args=[alvo.pk]), {
            'caso': self.paciente.caso_individual.pk,
            'data': local.date().isoformat(), 'hora': '15:00',
            'duracao_min': '50', 'modalidade': 'presencial', 'valor': '',
            'confirmar_conflito': 'on',
        })
        alvo.refresh_from_db()
        self.assertTrue(alvo.editada_manualmente)

    def test_encerrar_preserva_o_passado_e_o_que_foi_remarcado(self):
        r = self.criar(data_inicio=date.today() - timedelta(weeks=4))
        servicos.materializar(r)

        passadas = r.sessoes.filter(inicio__lt=timezone.now()).count()
        remarcada = r.sessoes.filter(inicio__gte=timezone.now()).order_by('inicio')[1]
        remarcada.editada_manualmente = True
        remarcada.save()

        servicos.encerrar(r)
        r.refresh_from_db()

        self.assertFalse(r.ativa)
        self.assertEqual(r.sessoes.filter(inicio__lt=timezone.now()).count(),
                         passadas, 'o passado permanece')
        self.assertTrue(Sessao.todos.filter(pk=remarcada.pk).exists(),
                        'o que foi remarcado à mão permanece')


class ComandoDoCron(BaseDeRecorrencia):
    def test_estende_a_janela(self):
        r = self.criar()
        servicos.materializar(r, ate=date.today() + timedelta(weeks=2))
        antes = r.sessoes.count()

        saida = StringIO()
        call_command('estender_recorrencias', stdout=saida)

        self.assertGreater(r.sessoes.count(), antes)
        self.assertIn('sessões criadas', saida.getvalue())

    def test_rodar_duas_vezes_no_mesmo_dia_nao_duplica(self):
        servicos.materializar(self.criar())
        call_command('estender_recorrencias', stdout=StringIO())
        antes = Sessao.todos.count()
        call_command('estender_recorrencias', stdout=StringIO())
        self.assertEqual(Sessao.todos.count(), antes)

    def test_ignora_recorrencia_encerrada(self):
        r = self.criar(ativa=False)
        call_command('estender_recorrencias', stdout=StringIO())
        self.assertEqual(r.sessoes.count(), 0)


class PelaTela(BaseDeRecorrencia):
    def test_criar_pela_tela_ja_marca_as_sessoes(self):
        resposta = self.client.post(reverse('nova_recorrencia'), {
            'caso': self.paciente.caso_individual.pk, 'dia_semana': '2', 'hora': '10:00',
            'duracao_min': '50', 'modalidade': 'presencial',
            'frequencia': 'semanal', 'data_inicio': date.today().isoformat(),
            'data_fim': '',
        }, follow=True)
        self.assertEqual(Recorrencia.objetos.do(self.ana).count(), 1)
        self.assertGreater(Sessao.objetos.do(self.ana).count(), 0)
        self.assertContains(resposta, 'sessões foram marcadas')

    def test_nao_encerro_recorrencia_de_outro_psicologo(self):
        dele_paciente = Paciente.todos.create(
            psicologo=self.bruno, nome_completo='Do Bruno')
        dele = Recorrencia.todos.create(
            psicologo=self.bruno, caso=dele_paciente.caso_individual, dia_semana=1,
            hora=time(9), data_inicio=date.today())
        resposta = self.client.post(reverse('encerrar_recorrencia', args=[dele.pk]))
        self.assertEqual(resposta.status_code, 404)
        dele.refresh_from_db()
        self.assertTrue(dele.ativa)
