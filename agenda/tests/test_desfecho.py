"""Encerrar e retomar o atendimento (o antigo inativar/reativar, PAC-05)."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from unittest import mock

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda import servicos
from agenda.google import ClienteFalso, ErroDoGoogleAgenda
from agenda.models import Recorrencia, Sessao
from core.models import DonoDiferente
from pacientes.models import Caso, Desfecho, Paciente
from pacientes.servicos import abrir_caso

Psicologo = get_user_model()


def _em(dias: int, hora: int = 10):
    return timezone.make_aware(
        datetime.combine(date.today() + timedelta(days=dias), time(hora)))


class Base(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'))
        self.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        self.maria = Paciente.todos.create(psicologo=self.ana, nome_completo='Maria Silva')
        self.joao = Paciente.todos.create(psicologo=self.ana, nome_completo='João Silva')
        self.caso = self.maria.caso_individual
        self.client.force_login(self.ana)

    def sessao(self, caso, dias, **extra):
        return Sessao.todos.create(
            psicologo=self.ana, caso=caso, inicio=_em(dias),
            valor=Decimal('200.00'), **extra)

    def encerrar(self, caso=None, **extra):
        dados = {'tipo': 'alta', 'iniciativa': 'psicologo', 'data': date.today()}
        dados.update(extra)
        return servicos.encerrar_caso(caso or self.caso, **dados)

    def recarregar(self, caso=None):
        return (Caso.objetos.do(self.ana)
                .prefetch_related('desfechos', 'participacoes__paciente')
                .get(pk=(caso or self.caso).pk))


class Encerrar(Base):
    def test_encerrado_sai_dos_ativos_sem_ser_apagado(self):
        """P21: ninguém apaga. O registro continua existindo."""
        self.encerrar()
        self.maria.refresh_from_db()
        self.assertEqual(self.maria.status, 'inativo')
        self.assertTrue(self.recarregar().encerrado)
        self.assertNotIn(self.caso, Caso.objetos.do(self.ana).abertos())

    def test_horario_fixo_termina_e_o_passado_fica(self):
        recorrencia = Recorrencia.todos.create(
            psicologo=self.ana, caso=self.caso, dia_semana=0, hora=time(10),
            data_inicio=date.today() - timedelta(days=21))
        servicos.materializar(recorrencia)
        passadas = Sessao.todos.filter(caso=self.caso, inicio__lt=timezone.now()).count()
        self.assertGreater(passadas, 0)

        self.encerrar()

        recorrencia.refresh_from_db()
        self.assertFalse(recorrencia.ativa)
        self.assertEqual(
            Sessao.todos.filter(caso=self.caso, inicio__lt=timezone.now()).count(), passadas)
        self.assertFalse(
            Sessao.todos.filter(caso=self.caso, inicio__gte=timezone.now(),
                                status='agendada').exists())

    def test_sessao_futura_sai_da_agenda_e_a_passada_fica(self):
        passada = self.sessao(self.caso, -3, status='realizada')
        futura = self.sessao(self.caso, 3)
        self.encerrar()
        self.assertTrue(Sessao.todos.filter(pk=passada.pk).exists())
        self.assertFalse(Sessao.todos.filter(pk=futura.pk).exists())

    def test_sessao_espelhada_some_do_google_antes_de_sair_daqui(self):
        google = ClienteFalso()
        self.ana.google_calendar_id = google.criar_calendario('Exyo', 'America/Sao_Paulo')
        self.ana.save()
        futura = self.sessao(self.caso, 3)
        servicos.espelhar_sessao(futura, cliente=google)
        self.assertEqual(len(google.eventos), 1)

        with mock.patch('agenda.servicos.obter_cliente', return_value=google):
            self.encerrar()

        self.assertEqual(len(google.eventos), 0)
        self.assertFalse(Sessao.todos.filter(pk=futura.pk).exists())

    def test_se_o_google_falhar_a_sessao_fica_cancelada_para_o_cron(self):
        google = ClienteFalso()
        self.ana.google_calendar_id = google.criar_calendario('Exyo', 'America/Sao_Paulo')
        self.ana.save()
        futura = self.sessao(self.caso, 3)
        servicos.espelhar_sessao(futura, cliente=google)
        google.apagar_evento = mock.Mock(side_effect=ErroDoGoogleAgenda('503'))

        with mock.patch('agenda.servicos.obter_cliente', return_value=google):
            self.encerrar(tipo='desistencia', iniciativa='paciente')

        futura.refresh_from_db()
        self.assertEqual(futura.status, 'cancelada_paciente')
        self.assertTrue(futura.google_pendente)

    def test_encerrado_nao_aceita_sessao_nova(self):
        self.encerrar()
        resposta = self.client.get(reverse('nova_sessao'))
        self.assertNotIn(
            self.caso, resposta.context['formulario'].fields['caso'].queryset)
        with self.assertRaises(ValidationError):
            Sessao(psicologo=self.ana, caso=self.recarregar(), inicio=_em(1),
                   valor=Decimal('200.00')).full_clean()

    def test_data_no_futuro_e_recusada(self):
        with self.assertRaises(ValidationError):
            self.encerrar(data=date.today() + timedelta(days=1))
        self.assertFalse(Desfecho.todos.exists())

    def test_segundo_desfecho_em_aberto_e_recusado(self):
        self.encerrar()
        with self.assertRaises(ValidationError):
            self.encerrar()

    def test_o_banco_garante_um_so_desfecho_em_aberto(self):
        self.encerrar()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Desfecho.todos.create(
                psicologo=self.ana, caso=self.caso, tipo='alta',
                iniciativa='psicologo', data=date.today())

    def test_desistencia_do_psicologo_e_contradicao(self):
        with self.assertRaises(ValidationError):
            self.encerrar(tipo='desistencia', iniciativa='psicologo')

    def test_nao_registra_desfecho_no_caso_de_outro_psicologo(self):
        dele = Paciente.todos.create(psicologo=self.bruno, nome_completo='Do Bruno')
        desfecho = Desfecho(
            psicologo=self.ana, caso=dele.caso_individual, tipo='alta',
            iniciativa='psicologo', data=date.today())
        with self.assertRaises(DonoDiferente):
            desfecho.save()


class Retomar(Base):
    def test_retomar_reabre_o_mesmo_atendimento(self):
        self.encerrar()
        servicos.retomar_caso(self.recarregar())
        self.maria.refresh_from_db()
        caso = self.recarregar()
        self.assertEqual(self.maria.status, 'ativo')
        self.assertFalse(caso.encerrado)
        self.assertEqual(caso.desfechos.get().retomado_em, date.today())
        self.assertEqual(Caso.objetos.do(self.ana).do_paciente(self.maria).count(), 1)

    def test_retomado_pode_encerrar_de_novo_e_o_historico_fica(self):
        self.encerrar()
        servicos.retomar_caso(self.recarregar())
        self.encerrar(self.recarregar())
        self.assertEqual(Desfecho.todos.filter(caso=self.caso).count(), 2)

    def test_retomar_o_que_nao_esta_encerrado_nao_faz_nada(self):
        self.assertIsNone(servicos.retomar_caso(self.recarregar()))


class Coletivo(Base):
    def setUp(self):
        super().setUp()
        self.casal = abrir_caso(self.ana, [self.maria, self.joao], tipo='casal')

    def test_desfecho_do_casal_e_do_caso_inteiro_e_os_individuais_seguem(self):
        self.encerrar(self.casal)
        self.assertTrue(self.recarregar(self.casal).encerrado)
        self.assertFalse(self.recarregar(self.caso).encerrado)

    def test_quem_segue_em_atendimento_individual_continua_ativo(self):
        self.sessao(self.caso, 2)  # Maria tem sessão individual marcada
        self.encerrar(self.casal)
        self.maria.refresh_from_db()
        self.joao.refresh_from_db()
        self.assertEqual((self.maria.status, self.joao.status), ('ativo', 'inativo'))


class Telas(Base):
    def test_get_mostra_o_formulario_e_nao_encerra(self):
        resposta = self.client.get(reverse('encerrar_caso', args=[self.caso.pk]))
        self.assertContains(resposta, 'Encerrar o atendimento de Maria Silva')
        self.assertFalse(Desfecho.todos.exists())

    def test_post_registra_o_desfecho(self):
        self.client.post(reverse('encerrar_caso', args=[self.caso.pk]), {
            'tipo': 'alta', 'iniciativa': 'paciente',
            'data': date.today().isoformat(), 'motivo': 'Objetivos alcançados.'})
        desfecho = Desfecho.todos.get(caso=self.caso)
        self.assertEqual((desfecho.tipo, desfecho.iniciativa), ('alta', 'paciente'))

    def test_desistencia_ja_diz_de_quem_partiu(self):
        self.client.post(reverse('encerrar_caso', args=[self.caso.pk]), {
            'tipo': 'desistencia', 'iniciativa': '',
            'data': date.today().isoformat(), 'motivo': ''})
        self.assertEqual(Desfecho.todos.get(caso=self.caso).iniciativa, 'paciente')

    def test_alta_sem_iniciativa_e_recusada(self):
        resposta = self.client.post(reverse('encerrar_caso', args=[self.caso.pk]), {
            'tipo': 'alta', 'iniciativa': '', 'data': date.today().isoformat()})
        self.assertContains(resposta, 'Informe de quem partiu')
        self.assertFalse(Desfecho.todos.exists())

    def test_encerrado_some_da_listagem_padrao_e_a_ficha_oferece_retomar(self):
        self.encerrar()
        nomes = [p.nome_completo for p in
                 self.client.get(reverse('pacientes')).context['pacientes']]
        self.assertNotIn('Maria Silva', nomes)
        ficha = self.client.get(reverse('ficha_paciente', args=[self.maria.pk]))
        self.assertContains(ficha, 'Retomar atendimento')
        self.assertContains(ficha, 'Alta')

    def test_retomar_pela_tela(self):
        self.encerrar()
        self.client.post(reverse('retomar_caso', args=[self.caso.pk]))
        self.maria.refresh_from_db()
        self.assertEqual(self.maria.status, 'ativo')

    def test_nao_encerro_atendimento_de_outro_psicologo(self):
        dele = Paciente.todos.create(psicologo=self.bruno, nome_completo='Do Bruno')
        url = reverse('encerrar_caso', args=[dele.caso_individual.pk])
        self.assertEqual(self.client.post(url, {
            'tipo': 'alta', 'iniciativa': 'psicologo',
            'data': date.today().isoformat()}).status_code, 404)
        dele.refresh_from_db()
        self.assertEqual(dele.status, 'ativo')
