"""Regressões da revisão de código feita antes do primeiro commit.

Cada teste aqui existe porque o defeito correspondente passou pela suíte de 306
testes sem ser notado. Ficam em `testes_integrados/` porque vários atravessam
mais de um app — que é justamente por isso que ninguém os pegou.
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda import servicos
from agenda.calendarios import ics_de_varias
from agenda.google import ClienteFalso, ErroDoGoogleAgenda
from agenda.models import Bloqueio, Recorrencia, Sessao
from agenda.servicos import espelhar_sessao, provisionar_calendario
from pacientes.models import Paciente

Psicologo = get_user_model()


def _aware(dia, hora):
    return timezone.make_aware(datetime.combine(dia, hora))


class Base(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'))
        self.maria = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Maria Silva',
            email='maria@exemplo.com')
        self.google = ClienteFalso()
        self.client.force_login(self.ana)


class RecorrenciaEspelhada(Base):
    def test_sessao_gerada_por_recorrencia_entra_na_fila_do_google(self):
        """O gerador criava sessão sem marcar pendente: recorrência nunca
        chegava ao Google, que é a maior parte da agenda de um psicólogo."""
        recorrencia = Recorrencia.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual, dia_semana=0,
            hora=time(10), data_inicio=date.today())

        servicos.materializar(recorrencia)

        criadas = Sessao.todos.filter(recorrencia=recorrencia)
        self.assertGreater(criadas.count(), 0)
        self.assertEqual(
            criadas.filter(google_pendente=False).count(), 0,
            'toda sessão gerada precisa entrar na fila do espelho')


class CancelamentoPorQualquerPorta(Base):
    def test_pontuar_como_cancelada_limpa_o_google_e_avisa(self):
        """Cancelar pelo formulário limpava e avisava; pelo histórico, não."""
        provisionar_calendario(self.ana, cliente=self.google)
        self.ana.refresh_from_db()
        sessao = Sessao.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual,
            inicio=_aware(date.today() - timedelta(days=1), time(10)),
            duracao_min=50, valor=Decimal('200.00'))
        espelhar_sessao(sessao, cliente=self.google)
        sessao.refresh_from_db()
        self.assertTrue(sessao.google_event_id)

        mail.outbox = []
        self.client.post(reverse('pontuar', args=[sessao.pk]), {'status': 'cancelada_paciente'})

        sessao.refresh_from_db()
        self.assertEqual(sessao.google_event_id, '',
                         'o evento precisa sair do calendário do paciente')
        self.assertTrue(mail.outbox, 'o cancelamento precisa ser avisado')


class RecuoExponencial(Base):
    def test_erro_de_quota_chega_a_quem_precisa_recuar(self):
        """`espelhar_sessao` engolia o erro, e o backoff do cron era código
        morto: ele nunca via o 403 para saber que devia esperar."""
        provisionar_calendario(self.ana, cliente=self.google)
        self.ana.refresh_from_db()
        sessao = Sessao.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual,
            inicio=_aware(date.today(), time(10)), duracao_min=50,
            valor=Decimal('200.00'))

        class Estourado(ClienteFalso):
            def criar_evento(self, *a, **k):
                raise ErroDoGoogleAgenda('403 quota exceeded')

        with self.assertRaises(ErroDoGoogleAgenda):
            espelhar_sessao(sessao, cliente=Estourado(), propagar_erros=True)

        # Sem o sinalizador, o comportamento antigo continua: view não quebra.
        self.assertFalse(espelhar_sessao(sessao, cliente=Estourado()))


class SequenciaDoIcsMensal(Base):
    def test_agenda_do_mes_respeita_a_sequencia_de_cada_sessao(self):
        """`SEQUENCE:0` fixo fazia o cliente do paciente descartar o arquivo
        quando ele já tinha o evento numa sequência maior."""
        sessao = Sessao.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual,
            inicio=_aware(date(2026, 8, 25), time(15)), duracao_min=50,
            valor=Decimal('200.00'), ics_sequencia=3)

        arquivo = ics_de_varias([sessao], titulo_de=lambda s: 'Consulta')
        self.assertIn('SEQUENCE:3', arquivo)
        self.assertNotIn('SEQUENCE:0', arquivo)


class BloqueioDeVariosDias(Base):
    def test_ferias_aparecem_em_todas_as_semanas_que_cobrem(self):
        """Usar só a data de início fazia férias de duas semanas sumirem da
        segunda — a agenda mostrava livre um período sem atendimento."""
        segunda = date.today() - timedelta(days=date.today().weekday())
        Bloqueio.todos.create(
            psicologo=self.ana, titulo='Férias', tipo='ferias', dia_todo=True,
            inicio=_aware(segunda, time(0)),
            fim=_aware(segunda + timedelta(days=13), time(23, 59)))

        for deslocamento in (0, 7):
            semana = segunda + timedelta(days=deslocamento)
            dias_da_semana = {semana + timedelta(days=n) for n in range(7)}
            eventos = servicos.eventos_da_semana(self.ana, semana)

            # A data importa, não só o título: com o defeito antigo o evento
            # aparecia na lista da segunda semana, mas carimbado com a data da
            # primeira — então a grade não o desenhava em dia nenhum daquela
            # semana. Verificar só o título deixava o bug passar.
            ferias_na_semana = [
                e for e in eventos
                if e.titulo == 'Férias' and e.data in dias_da_semana
            ]
            self.assertTrue(
                ferias_na_semana,
                f'o bloqueio precisa cair em algum dia da semana de {semana}')


class EntradasHostisNaQueryString(Base):
    def test_mes_absurdo_nao_derruba_o_financeiro(self):
        for valor in ('9999-12', '99999999999-1', 'abc-def', '0-0'):
            with self.subTest(mes=valor):
                resposta = self.client.get(reverse('financeiro'), {'mes': valor})
                self.assertEqual(resposta.status_code, 200)

    def test_proximo_para_fora_do_site_e_ignorado(self):
        """Redirecionamento aberto: devolver o psicólogo logado para um domínio
        de fora é o vetor clássico de phishing."""
        from financeiro.models import ContaAReceber

        conta = ContaAReceber.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual, valor=Decimal('200.00'),
            vencimento=date.today(), competencia=date.today().replace(day=1))

        resposta = self.client.post(
            reverse('isentar_conta', args=[conta.pk]),
            {'motivo': 'teste', 'proximo': 'https://exemplo-malicioso.com/login'})

        self.assertNotIn('exemplo-malicioso', resposta['Location'])
