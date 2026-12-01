"""AGD-01 (grade), AGD-02 (agendar) e AGD-05 (bloqueios)."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda.models import Bloqueio, Sessao
from agenda import servicos
from contas.models import HorarioAtendimento
from core.datas import inicio_da_semana
from pacientes.models import Paciente
from pacientes.servicos import definir_cobranca

Psicologo = get_user_model()


def aware(dia, hora):
    return timezone.make_aware(
        datetime.combine(dia, hora), timezone.get_current_timezone())


class BaseDaAgenda(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'), duracao_sessao_padrao=50)
        self.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        self.paciente = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Joana Prado')
        for dia in range(5):
            HorarioAtendimento.todos.create(
                psicologo=self.ana, dia_semana=dia, inicio=time(8), fim=time(18))

        self.segunda = inicio_da_semana(date.today())
        self.client.force_login(self.ana)

    def payload(self, **extra):
        base = {
            'caso': self.paciente.caso_individual.pk,
            'data': self.segunda.isoformat(),
            'hora': '10:00',
            'duracao_min': '50',
            'modalidade': 'presencial',
            'valor': '',
        }
        base.update(extra)
        return base


class Grade(BaseDaAgenda):
    def test_abre(self):
        self.assertEqual(self.client.get(reverse('agenda')).status_code, 200)

    def test_dias_e_horas_vem_do_horario_de_atendimento(self):
        grade = self.client.get(reverse('agenda')).context['grade']
        self.assertEqual(len(grade['dias']), 5, 'só os dias com atendimento')
        # Uma hora de folga em cada ponta.
        self.assertEqual(grade['horas'][0], 7)
        self.assertEqual(grade['horas'][-1], 18)

    def test_sem_horario_cadastrado_cai_no_padrao_e_avisa(self):
        HorarioAtendimento.todos.filter(psicologo=self.ana).delete()
        resposta = self.client.get(reverse('agenda'))
        self.assertFalse(resposta.context['grade']['janela_configurada'])
        self.assertContains(resposta, 'ainda não cadastrou horários')

    def test_sessao_aparece_na_grade(self):
        Sessao.todos.create(psicologo=self.ana, caso=self.paciente.caso_individual,
                            inicio=aware(self.segunda, time(10)),
                            duracao_min=50, valor=Decimal('200'))
        grade = self.client.get(reverse('agenda')).context['grade']
        titulos = [e.titulo for c in grade['colunas'] for e, _ in c['blocos']]
        self.assertIn('Joana Prado', titulos)

    def test_sessao_cancelada_some_da_grade(self):
        Sessao.todos.create(psicologo=self.ana, caso=self.paciente.caso_individual,
                            inicio=aware(self.segunda, time(10)),
                            duracao_min=50, valor=Decimal('200'),
                            status='cancelada_paciente')
        grade = self.client.get(reverse('agenda')).context['grade']
        self.assertEqual([e for c in grade['colunas'] for e, _ in c['blocos']], [])

    def test_sessoes_sobrepostas_dividem_a_coluna(self):
        for _ in range(2):
            Sessao.todos.create(psicologo=self.ana, caso=self.paciente.caso_individual,
                                inicio=aware(self.segunda, time(10)),
                                duracao_min=50, valor=Decimal('200'))
        grade = self.client.get(reverse('agenda')).context['grade']
        larguras = {g['largura'] for c in grade['colunas'] for _, g in c['blocos']}
        self.assertEqual(larguras, {'50.0000'})

    def test_medidas_de_css_nao_saem_localizadas(self):
        """`top:290,0px` é CSS inválido e some sem erro. Ver documentacao 5.1."""
        Sessao.todos.create(psicologo=self.ana, caso=self.paciente.caso_individual,
                            inicio=aware(self.segunda, time(10)),
                            duracao_min=50, valor=Decimal('200'))
        html = self.client.get(reverse('agenda')).content.decode()
        self.assertIn('top:174.0px', html)
        self.assertNotIn('top:174,0px', html)

    def test_nao_vejo_sessao_de_outro_psicologo(self):
        dele = Paciente.todos.create(psicologo=self.bruno, nome_completo='Do Bruno')
        Sessao.todos.create(psicologo=self.bruno, caso=dele.caso_individual,
                            inicio=aware(self.segunda, time(10)),
                            duracao_min=50, valor=Decimal('100'))
        grade = self.client.get(reverse('agenda')).context['grade']
        self.assertEqual([e for c in grade['colunas'] for e, _ in c['blocos']], [])

    def test_sessao_que_cruza_a_virada_do_dia_e_encontrada(self):
        """Filtrar só pelo início esconderia quem começou antes da janela."""
        comeco = aware(self.segunda, time(23, 30))
        Sessao.todos.create(psicologo=self.ana, caso=self.paciente.caso_individual,
                            inicio=comeco, duracao_min=50, valor=Decimal('200'))
        achadas = Sessao.objetos.do(self.ana).entre(
            aware(self.segunda, time(23, 45)), aware(self.segunda, time.max))
        self.assertEqual(achadas.count(), 1)


class Agendar(BaseDaAgenda):
    def test_agenda(self):
        self.client.post(reverse('nova_sessao'), self.payload())
        self.assertEqual(Sessao.objetos.do(self.ana).count(), 1)

    def test_valor_congela_do_paciente(self):
        definir_cobranca(self.paciente.caso_individual, valor=Decimal('250.00'))
        self.client.post(reverse('nova_sessao'), self.payload())
        self.assertEqual(Sessao.objetos.do(self.ana).get().valor, Decimal('250.00'))

    def test_valor_vazio_cai_no_padrao_do_consultorio(self):
        self.client.post(reverse('nova_sessao'), self.payload())
        self.assertEqual(Sessao.objetos.do(self.ana).get().valor, Decimal('200.00'))

    def test_reajuste_do_paciente_nao_reescreve_sessao_ja_marcada(self):
        """P11: o valor combinado fica congelado na sessão."""
        self.client.post(reverse('nova_sessao'), self.payload())
        definir_cobranca(self.paciente.caso_individual, valor=Decimal('400.00'))
        self.assertEqual(Sessao.objetos.do(self.ana).get().valor, Decimal('200.00'))

    def test_conflito_com_sessao_e_avisado_antes_de_salvar(self):
        self.client.post(reverse('nova_sessao'), self.payload())
        resposta = self.client.post(reverse('nova_sessao'), self.payload(hora='10:30'))
        self.assertEqual(Sessao.objetos.do(self.ana).count(), 1)
        self.assertContains(resposta, 'Este horário já tem')

    def test_conflito_pode_ser_confirmado(self):
        self.client.post(reverse('nova_sessao'), self.payload())
        self.client.post(reverse('nova_sessao'),
                         self.payload(hora='10:30', confirmar_conflito='on'))
        self.assertEqual(Sessao.objetos.do(self.ana).count(), 2)

    def test_sessao_cancelada_nao_gera_conflito(self):
        s = Sessao.todos.create(psicologo=self.ana, caso=self.paciente.caso_individual,
                                inicio=aware(self.segunda, time(10)),
                                duracao_min=50, valor=Decimal('200'),
                                status='cancelada_paciente')
        self.client.post(reverse('nova_sessao'), self.payload())
        self.assertEqual(Sessao.objetos.do(self.ana).ativas().count(), 1)

    def test_horario_encostado_nao_e_conflito(self):
        """10:00–10:50 e 10:50–11:40 não se sobrepõem."""
        self.client.post(reverse('nova_sessao'), self.payload())
        self.client.post(reverse('nova_sessao'), self.payload(hora='10:50'))
        self.assertEqual(Sessao.objetos.do(self.ana).count(), 2)

    def test_fora_do_expediente_avisa_mas_agenda(self):
        resposta = self.client.post(
            reverse('nova_sessao'), self.payload(hora='22:00'), follow=True)
        self.assertEqual(Sessao.objetos.do(self.ana).count(), 1)
        self.assertContains(resposta, 'fora do seu expediente')

    def test_paciente_inativo_nao_aparece_para_agendar(self):
        self.paciente.status = 'inativo'
        self.paciente.save()
        resposta = self.client.get(reverse('nova_sessao'))
        opcoes = resposta.context['formulario'].fields['caso'].queryset
        self.assertEqual(list(opcoes), [])

    def test_nao_agendo_para_paciente_de_outro_psicologo(self):
        dele = Paciente.todos.create(psicologo=self.bruno, nome_completo='Do Bruno')
        self.client.post(reverse('nova_sessao'), self.payload(caso=dele.caso_individual.pk))
        self.assertEqual(Sessao.todos.filter(caso=dele.caso_individual).count(), 0)

    def test_cancelar_nao_apaga(self):
        self.client.post(reverse('nova_sessao'), self.payload())
        sessao = Sessao.objetos.do(self.ana).get()
        self.client.post(reverse('cancelar_sessao', args=[sessao.pk]))
        sessao.refresh_from_db()
        self.assertEqual(sessao.status, 'cancelada_paciente')
        self.assertTrue(Sessao.todos.filter(pk=sessao.pk).exists())


class Bloqueios(BaseDaAgenda):
    def bloqueio(self, **extra):
        base = {
            'titulo': 'Supervisão', 'tipo': 'supervisao',
            'data': self.segunda.isoformat(),
            'hora_inicio': '14:00', 'hora_fim': '16:00',
        }
        base.update(extra)
        return base

    def test_cria_bloqueio_pontual(self):
        self.client.post(reverse('novo_bloqueio'), self.bloqueio())
        self.assertEqual(Bloqueio.objetos.do(self.ana).count(), 1)

    def test_cria_bloqueio_de_dia_todo(self):
        self.client.post(reverse('novo_bloqueio'),
                         self.bloqueio(dia_todo='on', hora_inicio='', hora_fim=''))
        b = Bloqueio.objetos.do(self.ana).get()
        self.assertTrue(b.dia_todo)

    def test_dia_todo_aparece_na_faixa_superior(self):
        self.client.post(reverse('novo_bloqueio'),
                         self.bloqueio(dia_todo='on', hora_inicio='', hora_fim=''))
        grade = self.client.get(reverse('agenda')).context['grade']
        titulos = [e.titulo for c in grade['colunas'] for e in c['dia_todo']]
        self.assertIn('Supervisão', titulos)

    def test_sem_hora_e_sem_dia_todo_e_recusado(self):
        resposta = self.client.post(reverse('novo_bloqueio'),
                                    self.bloqueio(hora_inicio='', hora_fim=''))
        self.assertEqual(Bloqueio.objetos.do(self.ana).count(), 0)
        self.assertContains(resposta, 'Informe início e fim')

    def test_fim_antes_do_inicio_e_recusado(self):
        resposta = self.client.post(reverse('novo_bloqueio'),
                                    self.bloqueio(hora_inicio='16:00', hora_fim='14:00'))
        self.assertEqual(Bloqueio.objetos.do(self.ana).count(), 0)
        self.assertContains(resposta, 'depois do início')

    def test_bloqueio_impede_agendamento_sem_confirmacao(self):
        self.client.post(reverse('novo_bloqueio'), self.bloqueio())
        resposta = self.client.post(reverse('nova_sessao'), self.payload(hora='14:30'))
        self.assertEqual(Sessao.objetos.do(self.ana).count(), 0)
        self.assertContains(resposta, 'bloqueio')

    def test_remover_bloqueio(self):
        self.client.post(reverse('novo_bloqueio'), self.bloqueio())
        b = Bloqueio.objetos.do(self.ana).get()
        self.client.post(reverse('remover_bloqueio', args=[b.pk]))
        self.assertEqual(Bloqueio.objetos.do(self.ana).count(), 0)

    def test_nao_removo_bloqueio_de_outro_psicologo(self):
        dele = Bloqueio.todos.create(
            psicologo=self.bruno, titulo='Dele', inicio=aware(self.segunda, time(9)),
            fim=aware(self.segunda, time(10)))
        resposta = self.client.post(reverse('remover_bloqueio', args=[dele.pk]))
        self.assertEqual(resposta.status_code, 404)
        self.assertTrue(Bloqueio.todos.filter(pk=dele.pk).exists())
