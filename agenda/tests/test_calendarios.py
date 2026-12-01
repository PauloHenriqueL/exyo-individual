"""CAL-01 a CAL-04 e GCAL-03 a GCAL-05 — link, .ics, e-mail e espelho."""

from datetime import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda.calendarios import ics_da_sessao, ics_de_varias, link_do_google, uid_da_sessao
from agenda.emails import destinatarios_do_paciente, enviar_confirmacao
from agenda.google import ClienteFalso
from agenda.models import Sessao
from agenda.servicos import (
    encerrar_calendario, espelhar_sessao, provisionar_calendario, titulo_do_evento,
)
from pacientes.models import Paciente, ResponsavelLegal

Psicologo = get_user_model()


def _momento(ano, mes, dia, hora, minuto=0):
    return timezone.make_aware(datetime(ano, mes, dia, hora, minuto))


class Base(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        self.maria = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Maria Silva',
            email='maria@exemplo.com')
        self.sessao = Sessao.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual,
            inicio=_momento(2026, 8, 25, 15), duracao_min=60,
            valor=Decimal('180.00'))
        self.google = ClienteFalso()


class LinkDoGoogle(Base):
    def test_hora_local_com_ctz_e_nao_utc(self):
        """Formato que o Google entende e que não erra na virada do horário."""
        link = link_do_google(self.sessao, titulo='Consulta')
        self.assertIn('dates=20260825T150000%2F20260825T160000', link)
        self.assertIn('ctz=America%2FSao_Paulo', link)

    def test_sem_u0(self):
        """G19: `u/0` fixa a primeira conta Google do navegador."""
        self.assertNotIn('/u/0', link_do_google(self.sessao, titulo='Consulta'))


class ArquivoIcs(Base):
    def test_horario_em_utc_dispensa_vtimezone(self):
        """G17 por construção: sem VTIMEZONE não há VTIMEZONE errado.

        15h de São Paulo é 18h UTC.
        """
        arquivo = ics_da_sessao(self.sessao, titulo='Consulta')
        self.assertIn('DTSTART:20260825T180000Z', arquivo)
        self.assertIn('DTEND:20260825T190000Z', arquivo)
        self.assertNotIn('VTIMEZONE', arquivo)

    def test_quebra_de_linha_e_crlf(self):
        """RFC 5545. O novo Outlook recusa arquivo só com LF."""
        arquivo = ics_da_sessao(self.sessao, titulo='Consulta')
        self.assertIn('\r\n', arquivo)
        self.assertNotIn('\n\n', arquivo)

    def test_uid_estavel_permite_atualizar_em_vez_de_duplicar(self):
        antes = uid_da_sessao(self.sessao)
        self.sessao.inicio = _momento(2026, 8, 26, 16)
        self.sessao.save()
        self.assertEqual(uid_da_sessao(self.sessao), antes)

    def test_cancelamento_usa_method_cancel(self):
        arquivo = ics_da_sessao(self.sessao, titulo='Consulta', cancelado=True)
        self.assertIn('METHOD:CANCEL', arquivo)
        self.assertIn('STATUS:CANCELLED', arquivo)

    def test_caracteres_especiais_sao_escapados(self):
        arquivo = ics_da_sessao(self.sessao, titulo='Consulta, com vírgula')
        self.assertIn('SUMMARY:Consulta\\, com vírgula', arquivo)

    def test_varias_sessoes_num_arquivo_so(self):
        """CAL-04: um e-mail por mês, não um por sessão (G18)."""
        outra = Sessao.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual,
            inicio=_momento(2026, 9, 1, 15), duracao_min=60, valor=Decimal('180.00'))
        arquivo = ics_de_varias([self.sessao, outra], titulo_de=lambda s: 'Consulta')
        self.assertEqual(arquivo.count('BEGIN:VEVENT'), 2)
        self.assertEqual(arquivo.count('BEGIN:VCALENDAR'), 1)


class TituloDoEvento(Base):
    def test_padrao_e_discreto(self):
        """P36: o calendário mora na conta Google dele e pode ser compartilhado."""
        self.assertEqual(titulo_do_evento(self.sessao), 'Consulta')
        self.assertNotIn('Maria', titulo_do_evento(self.sessao))

    def test_psicologo_pode_pedir_o_nome(self):
        self.ana.formato_titulo_evento = 'Sessão — {paciente}'
        self.ana.save()
        self.sessao.refresh_from_db()
        self.assertEqual(titulo_do_evento(self.sessao), 'Sessão — Maria Silva')

    def test_formato_quebrado_cai_no_padrao_em_vez_de_derrubar(self):
        self.ana.formato_titulo_evento = 'Sessão — {pacinte}'
        self.ana.save()
        self.sessao.refresh_from_db()
        self.assertEqual(titulo_do_evento(self.sessao), 'Consulta')


class EspelhoNoGoogle(Base):
    def setUp(self):
        super().setUp()
        provisionar_calendario(self.ana, cliente=self.google)
        self.sessao.refresh_from_db()

    def test_cria_evento_e_guarda_o_id(self):
        self.assertTrue(espelhar_sessao(self.sessao, cliente=self.google))
        self.sessao.refresh_from_db()
        self.assertTrue(self.sessao.google_event_id)
        self.assertFalse(self.sessao.google_pendente)

    def test_remarcar_atualiza_em_vez_de_criar_outro(self):
        espelhar_sessao(self.sessao, cliente=self.google)
        self.sessao.refresh_from_db()
        primeiro = self.sessao.google_event_id

        self.sessao.inicio = _momento(2026, 8, 26, 16)
        self.sessao.save()
        espelhar_sessao(self.sessao, cliente=self.google)
        self.sessao.refresh_from_db()

        self.assertEqual(self.sessao.google_event_id, primeiro)
        self.assertEqual(len(self.google.eventos), 1)

    def test_cancelar_remove_do_google_mas_a_sessao_fica(self):
        """G11: apagar no Google não pode cascatear para o financeiro."""
        espelhar_sessao(self.sessao, cliente=self.google)
        self.sessao.status = 'cancelada_paciente'
        self.sessao.save()
        espelhar_sessao(self.sessao, cliente=self.google)

        self.assertEqual(len(self.google.eventos), 0)
        self.assertTrue(Sessao.todos.filter(pk=self.sessao.pk).exists())

    def test_falha_do_google_nao_derruba_a_sessao_e_fica_pendente(self):
        class Quebrado(ClienteFalso):
            def criar_evento(self, *a, **k):
                from agenda.google import ErroDoGoogleAgenda
                raise ErroDoGoogleAgenda('sem rede')

        self.assertFalse(espelhar_sessao(self.sessao, cliente=Quebrado()))
        self.sessao.refresh_from_db()
        self.assertTrue(self.sessao.google_pendente)
        self.assertTrue(Sessao.todos.filter(pk=self.sessao.pk).exists())

    def test_sem_calendario_provisionado_nao_estoura(self):
        bia = Psicologo.objects.create_user(
            email='bia@exemplo.com', password='x', nome_completo='Bia Lima')
        paciente = Paciente.todos.create(psicologo=bia, nome_completo='João Souza')
        sessao = Sessao.todos.create(
            psicologo=bia, caso=paciente.caso_individual, inicio=_momento(2026, 8, 25, 15),
            duracao_min=50, valor=Decimal('100.00'))
        self.assertFalse(espelhar_sessao(sessao, cliente=self.google))


class EncerrarCalendario(Base):
    def test_transfere_a_posse_e_solta_o_vinculo(self):
        """P35: o dado de agenda é dele e vai embora com ele."""
        provisionar_calendario(self.ana, cliente=self.google)
        self.ana.refresh_from_db()
        calendario_id = self.ana.google_calendar_id

        self.assertEqual(
            encerrar_calendario(self.ana, cliente=self.google), 'transferido')

        self.ana.refresh_from_db()
        self.assertEqual(self.ana.google_calendar_id, '')
        self.assertIn(
            (calendario_id, 'ana@exemplo.com', 'owner'),
            self.google.compartilhamentos)

    def test_apagar_e_o_caminho_de_excecao(self):
        provisionar_calendario(self.ana, cliente=self.google)
        self.ana.refresh_from_db()
        self.assertEqual(
            encerrar_calendario(self.ana, apagar=True, cliente=self.google), 'apagado')
        self.assertEqual(len(self.google.calendarios), 0)

    def test_conta_sem_calendario_nao_estoura(self):
        self.assertEqual(
            encerrar_calendario(self.ana, cliente=self.google), 'sem_calendario')


class EmailDeConfirmacao(Base):
    def test_vai_para_paciente_e_psicologo(self):
        enviar_confirmacao(self.sessao)
        destinos = sorted(sum((m.to for m in mail.outbox), []))
        self.assertEqual(destinos, ['ana@exemplo.com', 'maria@exemplo.com'])

    def test_reply_to_do_paciente_e_o_psicologo(self):
        """Senão 'preciso remarcar' morre numa caixa que ele não lê."""
        enviar_confirmacao(self.sessao)
        do_paciente = next(m for m in mail.outbox if 'maria@exemplo.com' in m.to)
        self.assertEqual(do_paciente.reply_to, ['ana@exemplo.com'])

    def test_leva_o_ics_anexado(self):
        enviar_confirmacao(self.sessao)
        do_paciente = next(m for m in mail.outbox if 'maria@exemplo.com' in m.to)
        nomes = [a[0] for a in do_paciente.attachments]
        self.assertIn('consulta.ics', nomes)

    def test_paciente_sem_email_nao_quebra_nada(self):
        self.maria.email = ''
        self.maria.save()
        entregue = enviar_confirmacao(self.sessao)
        self.assertFalse(entregue['paciente'])
        self.assertTrue(entregue['psicologo'], 'o psicólogo continua sendo avisado')

    def test_menor_de_idade_avisa_o_responsavel(self):
        from datetime import date
        self.maria.data_nascimento = date(2015, 1, 1)
        self.maria.save()
        ResponsavelLegal.todos.create(
            psicologo=self.ana, paciente=self.maria,
            nome='Joana Silva', email='joana@exemplo.com')

        self.assertEqual(
            destinatarios_do_paciente(self.maria), ['joana@exemplo.com'])

    def test_sequencia_sobe_a_cada_aviso(self):
        """Sem SEQUENCE maior, o cliente do paciente ignora a atualização."""
        enviar_confirmacao(self.sessao)
        self.sessao.refresh_from_db()
        self.assertEqual(self.sessao.ics_sequencia, 1)
        enviar_confirmacao(self.sessao)
        self.sessao.refresh_from_db()
        self.assertEqual(self.sessao.ics_sequencia, 2)


class TelaDoGoogle(Base):
    def test_reenviar_convite_exige_post(self):
        self.client.force_login(self.ana)
        resposta = self.client.get(reverse('reenviar_convite_google'))
        self.assertRedirects(resposta, reverse('configuracao'))

    def test_botao_do_google_aparece_na_sessao(self):
        self.client.force_login(self.ana)
        resposta = self.client.get(reverse('editar_sessao', args=[self.sessao.pk]))
        self.assertContains(resposta, 'calendar.google.com')
