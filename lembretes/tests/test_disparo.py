"""O motor e a rota do cron.

Os testes de janela chamam o motor com o "agora" que querem; os da rota passam
pelo middleware, e é ali que se prova a ponte de papéis: a requisição chega
anônima, sob o papel da web, e cada psicólogo é processado no próprio escopo.
"""

from datetime import time, timedelta
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core import db
from core.rls import PAPEL_APLICACAO
from financeiro.models import ContaAReceber
from lembretes import meta, servicos
from lembretes.models import LembreteEnviado
from pacientes.models import Paciente
from pacientes.servicos import abrir_caso

from .base import (
    DIA, carteiro, criar_paciente, criar_psicologo, criar_sessao, momento, sem_rede,
)

SEGREDO = 'segredo-do-cron'
VESPERA = DIA - timedelta(days=1)


def assuntos(psicologo, prefixo=''):
    return sorted(LembreteEnviado.todos.filter(
        psicologo=psicologo, assunto__startswith=prefixo).values_list('assunto', flat=True))


def conta(caso, vencimento, **extras):
    return ContaAReceber.todos.create(
        psicologo=caso.psicologo, caso=caso, competencia=vencimento.replace(day=1),
        valor=Decimal('200.00'), vencimento=vencimento, **extras)


class EmFrase(SimpleTestCase):
    def test_formata_a_lista_como_frase(self):
        self.assertEqual(servicos._em_frase([]), '')
        self.assertEqual(servicos._em_frase(['09:00']), '09:00')
        self.assertEqual(servicos._em_frase(['09:00', '10:00']), '09:00 e 10:00')
        self.assertEqual(servicos._em_frase(['09:00', '10:00', '15:00']),
                         '09:00, 10:00 e 15:00')


class AgendaDaManha(TestCase):
    def setUp(self):
        self.ana = criar_psicologo(
            whatsapp_agenda_manha=True, whatsapp_agenda_manha_hora=time(7, 0))
        self.caso = criar_paciente(self.ana, 'Maria Lima').caso_individual

    def test_sai_uma_vez_com_a_contagem_e_os_horarios(self):
        criar_sessao(self.caso, momento(DIA, 14))
        criar_sessao(self.caso, momento(DIA, 9))
        criar_sessao(self.caso, momento(DIA, 11), status='cancelada_paciente')
        criar_sessao(self.caso, momento(DIA + timedelta(days=1), 8))

        with carteiro() as entregue:
            primeiro = servicos.disparar(momento(DIA, 7, 5))
            segundo = servicos.disparar(momento(DIA, 7, 20))

        self.assertEqual(primeiro['agenda_do_dia'], 1)
        self.assertEqual(segundo['agenda_do_dia'], 0)
        self.assertEqual(entregue.modelos, [
            ('(31) 98888-7777', 'resumo_da_agenda', ['Ana', '2 sessões', '09:00 e 14:00'])])
        self.assertEqual(assuntos(self.ana), ['agenda_do_dia:2026-12-02'])

    def test_uma_sessao_vai_no_singular(self):
        criar_sessao(self.caso, momento(DIA, 9))
        with carteiro() as entregue:
            servicos.disparar(momento(DIA, 8))
        self.assertEqual(entregue.modelos[0][2], ['Ana', '1 sessão', '09:00'])

    def test_antes_do_horario_escolhido_nao_sai(self):
        criar_sessao(self.caso, momento(DIA, 9))
        self.assertEqual(servicos.disparar(momento(DIA, 6, 59))['agenda_do_dia'], 0)
        self.assertEqual(servicos.disparar(momento(DIA, 7, 0))['agenda_do_dia'], 1)

    def test_dia_sem_sessao_nao_vira_mensagem(self):
        self.assertEqual(servicos.disparar(momento(DIA, 8))['agenda_do_dia'], 0)
        self.assertEqual(assuntos(self.ana), [])

    def test_no_dia_seguinte_sai_de_novo(self):
        criar_sessao(self.caso, momento(DIA, 9))
        criar_sessao(self.caso, momento(DIA + timedelta(days=1), 9))
        servicos.disparar(momento(DIA, 8))
        self.assertEqual(
            servicos.disparar(momento(DIA + timedelta(days=1), 8))['agenda_do_dia'], 1)

    def test_opcao_desligada_nao_sai(self):
        self.ana.whatsapp_agenda_manha = False
        self.ana.save()
        criar_sessao(self.caso, momento(DIA, 9))
        self.assertEqual(servicos.disparar(momento(DIA, 8))['agenda_do_dia'], 0)


class PendenciasDaSemana(TestCase):
    def setUp(self):
        # DIA é quarta-feira (2).
        self.ana = criar_psicologo(
            whatsapp_pendencias_semana=True, whatsapp_pendencias_dia=2,
            whatsapp_pendencias_hora=time(8, 0))
        self.caso = criar_paciente(self.ana, 'Maria Lima').caso_individual

    def _pendencias(self):
        criar_sessao(self.caso, momento(DIA - timedelta(days=3), 10))
        criar_sessao(self.caso, momento(DIA - timedelta(days=5), 10), status='realizada')
        conta(self.caso, DIA - timedelta(days=10))
        conta(self.caso, DIA - timedelta(days=10), situacao='quitada')
        conta(self.caso, DIA + timedelta(days=5))

    def test_sai_uma_vez_com_sessoes_sem_pontuar_e_contas_vencidas(self):
        self._pendencias()
        with carteiro() as entregue:
            primeiro = servicos.disparar(momento(DIA, 8, 5))
            segundo = servicos.disparar(momento(DIA, 8, 20))

        self.assertEqual(primeiro['pendencias_da_semana'], 1)
        self.assertEqual(segundo['pendencias_da_semana'], 0)
        self.assertEqual(entregue.modelos, [
            ('(31) 98888-7777', 'pendencias_da_semana', ['Ana', '1', '1'])])
        self.assertEqual(assuntos(self.ana), ['pendencias:2026-12-02'])

    def test_fora_do_dia_ou_antes_da_hora_nao_sai(self):
        self._pendencias()
        for agora in (momento(DIA - timedelta(days=1), 9), momento(DIA, 7, 59)):
            with self.subTest(agora=agora):
                self.assertEqual(servicos.disparar(agora)['pendencias_da_semana'], 0)

    def test_semana_limpa_nao_vira_mensagem(self):
        self.assertEqual(servicos.disparar(momento(DIA, 9))['pendencias_da_semana'], 0)

    def test_opcao_desligada_nao_sai(self):
        self._pendencias()
        self.ana.whatsapp_pendencias_semana = False
        self.ana.save()
        self.assertEqual(servicos.disparar(momento(DIA, 9))['pendencias_da_semana'], 0)


class LembreteDeSessao(TestCase):
    """Sessão às 14h do DIA; antecedência de 24h põe o lembrete às 14h da véspera."""

    def setUp(self):
        self.ana = criar_psicologo()
        self.joao = criar_paciente(self.ana, 'João Silva', lembrete=True)
        self.sessao = criar_sessao(self.joao.caso_individual, momento(DIA, 14))

    def _saem(self, agora=None) -> int:
        return servicos.disparar(agora or momento(VESPERA, 14, 10))['lembrete_compromisso']

    def test_sai_uma_vez_na_antecedencia_escolhida(self):
        with carteiro() as entregue:
            self.assertEqual(self._saem(), 1)
            self.assertEqual(self._saem(momento(VESPERA, 14, 25)), 0)

        self.assertEqual(entregue.modelos, [(
            '(31) 99999-0000', 'lembrete_compromisso',
            ['João', 'Ana Souza', '02/12', '14:00', 'presencialmente'])])
        self.assertEqual(
            assuntos(self.ana),
            [f'sessao:{self.sessao.pk}:{self.joao.pk}:202612021400'])

    def test_a_janela_abre_na_antecedencia_e_dura_uma_hora(self):
        self.assertEqual(self._saem(momento(VESPERA, 13, 59)), 0)
        self.assertEqual(self._saem(momento(VESPERA, 15, 0)), 0)
        self.assertEqual(self._saem(momento(VESPERA, 14, 59)), 1)

    def test_sessao_marcada_em_cima_da_hora_nao_recebe_lembrete_retroativo(self):
        self.assertEqual(self._saem(momento(DIA, 12)), 0)

    def test_antecedencia_e_de_cada_paciente(self):
        self.joao.whatsapp_antecedencia_horas = 3
        self.joao.save()
        self.assertEqual(self._saem(), 0)
        self.assertEqual(self._saem(momento(DIA, 11, 10)), 1)

    def test_sem_consentimento_nao_sai(self):
        self.joao.whatsapp_consentimento_em = None
        self.joao.save()
        self.assertEqual(self._saem(), 0)

    def test_consentimento_sozinho_nao_liga_o_lembrete(self):
        """As chaves são independentes: consentir não é pedir lembrete."""
        self.joao.whatsapp_lembrete_sessao = False
        self.joao.whatsapp_aviso_pagamento = True
        self.joao.save()
        self.assertEqual(self._saem(), 0)

    def test_sem_celular_nao_sai(self):
        self.joao.celular = ''
        self.joao.save()
        self.assertEqual(self._saem(), 0)

    def test_so_sessao_ainda_agendada(self):
        for status in ('realizada', 'falta', 'cancelada_paciente',
                       'cancelada_profissional', 'remarcada'):
            self.sessao.status = status
            self.sessao.save()
            with self.subTest(status=status):
                self.assertEqual(self._saem(), 0)

    def test_sessao_online_diz_online(self):
        self.sessao.modalidade = 'online'
        self.sessao.save()
        with carteiro() as entregue:
            self._saem()
        self.assertEqual(entregue.modelos[0][2][-1], 'online')

    def test_usa_o_primeiro_nome_de_tratamento(self):
        self.joao.nome_social, self.joao.usa_nome_social = 'Joana Silva', True
        self.joao.save()
        with carteiro() as entregue:
            self._saem()
        self.assertEqual(entregue.modelos[0][2][0], 'Joana')

    def test_sessao_remarcada_depois_do_lembrete_ganha_outro(self):
        self.assertEqual(self._saem(), 1)
        depois = DIA + timedelta(days=2)
        self.sessao.inicio = momento(depois, 10)
        self.sessao.save()
        self.assertEqual(self._saem(momento(depois - timedelta(days=1), 10, 5)), 1)
        self.assertEqual(len(assuntos(self.ana, 'sessao:')), 2)

    def test_cada_participante_do_casal_recebe_o_seu(self):
        rita = criar_paciente(self.ana, 'Rita Prado', celular='(31) 97777-1111', lembrete=True)
        caio = criar_paciente(self.ana, 'Caio Prado', celular='(31) 96666-2222', lembrete=True)
        sem_adesao = criar_paciente(self.ana, 'Lia Prado', celular='(31) 95555-3333')
        familia = abrir_caso(self.ana, [rita, caio, sem_adesao], tipo='familia')
        sessao = criar_sessao(familia, momento(DIA, 16))

        with carteiro() as entregue:
            self.assertEqual(self._saem(momento(VESPERA, 16, 5)), 2)

        self.assertEqual(sorted(telefone for telefone, _, _ in entregue.modelos),
                         ['(31) 96666-2222', '(31) 97777-1111'])
        self.assertEqual(assuntos(self.ana), sorted(
            f'sessao:{sessao.pk}:{p.pk}:202612021600' for p in (rita, caio)))

    def test_falha_da_meta_nao_registra_e_tenta_de_novo(self):
        with carteiro(ok=False):
            self.assertEqual(self._saem(), 0)
        self.assertEqual(assuntos(self.ana), [])
        self.assertEqual(self._saem(momento(VESPERA, 14, 25)), 1)

    def test_guarda_o_id_da_mensagem_para_casar_a_resposta(self):
        with carteiro():
            self._saem()
        lembrete = LembreteEnviado.todos.get(psicologo=self.ana)
        self.assertEqual((lembrete.wamid, lembrete.simulado), ('wamid.teste-1', False))

    def test_simulado_registra_sem_id_para_o_cron_nao_repetir(self):
        self.assertEqual(self._saem(), 1)
        lembrete = LembreteEnviado.todos.get(psicologo=self.ana)
        self.assertEqual((lembrete.wamid, lembrete.simulado), ('', True))
        self.assertEqual(self._saem(momento(VESPERA, 14, 25)), 0)


class AvisoDePagamento(TestCase):
    def setUp(self):
        self.ana = criar_psicologo()
        self.carla = criar_paciente(self.ana, 'Carla Dias', aviso=True)
        self.conta = conta(self.carla.caso_individual, DIA)

    def _saem(self, agora=None) -> int:
        return servicos.disparar(agora or momento(DIA, 9))['aviso_pagamento']

    def test_no_dia_do_vencimento_sai_uma_vez(self):
        with carteiro() as entregue:
            self.assertEqual(self._saem(), 1)
            self.assertEqual(self._saem(momento(DIA, 9, 15)), 0)

        self.assertEqual(entregue.modelos, [
            ('(31) 99999-0000', 'aviso_pagamento', ['Carla', 'Ana Souza', '02/12'])])
        self.assertEqual(assuntos(self.ana), [f'pagamento:{self.conta.pk}:{self.carla.pk}'])

    def test_nem_antes_nem_depois_do_vencimento(self):
        for dia in (VESPERA, DIA + timedelta(days=1)):
            with self.subTest(dia=dia):
                self.assertEqual(self._saem(momento(dia, 9)), 0)

    def test_conta_que_ja_nao_esta_aberta_nao_avisa(self):
        for situacao in ('quitada', 'isenta', 'cancelada'):
            self.conta.situacao = situacao
            self.conta.save()
            with self.subTest(situacao=situacao):
                self.assertEqual(self._saem(), 0)

    def test_sem_consentimento_nao_sai(self):
        self.carla.whatsapp_consentimento_em = None
        self.carla.save()
        self.assertEqual(self._saem(), 0)

    def test_lembrete_de_sessao_ligado_nao_liga_o_aviso(self):
        self.carla.whatsapp_aviso_pagamento = False
        self.carla.whatsapp_lembrete_sessao = True
        self.carla.save()
        self.assertEqual(self._saem(), 0)

    def test_no_casal_avisa_quem_aderiu(self):
        rita = criar_paciente(self.ana, 'Rita Prado', celular='(31) 97777-1111', aviso=True)
        caio = criar_paciente(self.ana, 'Caio Prado', celular='(31) 96666-2222')
        do_casal = conta(abrir_caso(self.ana, [rita, caio], tipo='casal'), DIA)

        self.assertEqual(self._saem(), 2)
        self.assertIn(f'pagamento:{do_casal.pk}:{rita.pk}', assuntos(self.ana))
        self.assertNotIn(f'pagamento:{do_casal.pk}:{caio.pk}', assuntos(self.ana))


class InterruptorMestreESigilo(TestCase):
    def _tudo_na_hora(self, **do_psicologo):
        """Uma conta com os quatro lembretes devidos às 9h do DIA."""
        ana = criar_psicologo(
            whatsapp_agenda_manha=True, whatsapp_agenda_manha_hora=time(7, 0),
            whatsapp_pendencias_semana=True, whatsapp_pendencias_dia=2,
            whatsapp_pendencias_hora=time(8, 0), **do_psicologo)
        paciente = criar_paciente(
            ana, 'Helena Vasconcelos', lembrete=True, aviso=True, antecedencia=3)
        caso = paciente.caso_individual
        criar_sessao(caso, momento(DIA, 12))
        criar_sessao(caso, momento(DIA - timedelta(days=2), 12))
        conta(caso, DIA)
        conta(caso, DIA - timedelta(days=10))
        return ana

    def test_com_tudo_ligado_saem_os_quatro(self):
        self._tudo_na_hora()
        resultado = servicos.disparar(momento(DIA, 9))
        self.assertEqual(resultado, {
            'agenda_do_dia': 1, 'pendencias_da_semana': 1,
            'lembrete_compromisso': 1, 'aviso_pagamento': 1, 'erros': []})

    def test_mestre_desligado_nada_sai_mesmo_com_as_opcoes_ligadas(self):
        ana = self._tudo_na_hora(whatsapp_ligado=False)
        with carteiro() as entregue:
            resultado = servicos.disparar(momento(DIA, 9))
        self.assertEqual(entregue.modelos, [])
        self.assertEqual(sum(v for k, v in resultado.items() if k != 'erros'), 0)
        self.assertEqual(assuntos(ana), [])

    def test_nada_alem_do_primeiro_nome_do_paciente_sai(self):
        self._tudo_na_hora()
        with carteiro() as entregue:
            servicos.disparar(momento(DIA, 9))

        tudo = ' '.join(' '.join(variaveis) for _, _, variaveis in entregue.modelos)
        self.assertNotIn('Vasconcelos', tudo)
        ao_psicologo = ' '.join(
            ' '.join(variaveis) for telefone, _, variaveis in entregue.modelos
            if telefone == '(31) 98888-7777')
        self.assertNotIn('Helena', ao_psicologo)

    def test_o_fluxo_inteiro_nao_abre_conexao_nenhuma(self):
        """Com o envio desligado, nem o cron tenta falar com a Meta."""
        self._tudo_na_hora()
        with sem_rede() as tentativas:
            resultado = servicos.disparar(momento(DIA, 9))
        self.assertEqual(resultado['lembrete_compromisso'], 1)
        for tentativa in tentativas:
            tentativa.assert_not_called()
        self.assertFalse(LembreteEnviado.todos.filter(simulado=False).exists())


class FalhaNaContaDeUm(TestCase):
    """O registro do que saiu é o que impede o envio repetido: não pode se perder."""

    def setUp(self):
        self.ana = criar_psicologo('Ana Souza')
        self.bruno = criar_psicologo('Bruno Lima', telefone='(31) 97777-0000')
        for psicologo in (self.ana, self.bruno):
            paciente = criar_paciente(psicologo, 'Paciente Teste', lembrete=True)
            criar_sessao(paciente.caso_individual, momento(DIA, 14))
        self.original = servicos._disparar_do

    def _quebra_na_ana(self, psicologo, agora):
        if psicologo == self.ana:
            raise ValueError('boom')
        return self.original(psicologo, agora)

    def test_os_demais_seguem_e_o_erro_volta(self):
        with mock.patch.object(servicos, '_disparar_do', self._quebra_na_ana), \
                self.assertLogs('lembretes', level='ERROR') as logs:
            resultado = servicos.disparar(momento(VESPERA, 14, 10))

        self.assertEqual(resultado['lembrete_compromisso'], 1)
        self.assertEqual(resultado['erros'], [f'psicólogo {self.ana.pk}: ValueError: boom'])
        self.assertEqual(len(assuntos(self.bruno)), 1)
        self.assertTrue(any(servicos.FALHA_DO_CRON in linha for linha in logs.output))

    def test_erro_na_apuracao_nao_deixa_mensagem_sem_registro(self):
        """Tudo é apurado antes do primeiro envio."""
        with mock.patch.object(servicos, '_avisos_de_pagamento', side_effect=ValueError('boom')), \
                carteiro() as entregue, self.assertLogs('lembretes', level='ERROR'):
            resultado = servicos.disparar(momento(VESPERA, 14, 10))
        self.assertEqual(entregue.modelos, [])
        self.assertEqual(len(resultado['erros']), 2)

    def test_o_comando_falha_alto_e_mostra_o_que_saiu(self):
        saida = StringIO()
        with mock.patch.object(servicos.timezone, 'now', return_value=momento(VESPERA, 14, 10)):
            call_command('disparar_lembretes', stdout=saida)
            self.assertIn('lembrete_compromisso: 2', saida.getvalue())

            with mock.patch.object(servicos, '_disparar_do', self._quebra_na_ana), \
                    self.assertLogs('lembretes', level='ERROR'), \
                    self.assertRaisesMessage(CommandError, 'ValueError: boom'):
                call_command('disparar_lembretes', stdout=saida)


@override_settings(WHATSAPP_CRON_SEGREDO=SEGREDO)
class RotaDoCron(TestCase):
    def setUp(self):
        self.ana = criar_psicologo(
            'Ana Souza', whatsapp_agenda_manha=True, whatsapp_agenda_manha_hora=time(0, 0))
        self.rota = reverse('disparar_lembretes')

    def _disparar(self, segredo=SEGREDO, **extras):
        return self.client.post(self.rota, headers={'X-Cron-Segredo': segredo}, **extras)

    def _sessao_hoje(self, psicologo):
        paciente = criar_paciente(psicologo, 'Paciente Teste')
        hoje_ao_meio_dia = timezone.localtime().replace(hour=12, minute=0, second=0, microsecond=0)
        return criar_sessao(paciente.caso_individual, hoje_ao_meio_dia)

    def test_sem_segredo_ou_com_segredo_errado_recusa(self):
        self.assertEqual(self.client.post(self.rota).status_code, 403)
        self.assertEqual(self._disparar('errado').status_code, 403)

    def test_so_aceita_post(self):
        self.assertEqual(
            self.client.get(self.rota, headers={'X-Cron-Segredo': SEGREDO}).status_code, 405)

    @override_settings(WHATSAPP_CRON_SEGREDO='')
    def test_segredo_vazio_desliga_a_rota(self):
        self.assertEqual(self.client.post(self.rota).status_code, 403)
        self.assertEqual(self._disparar('').status_code, 403)

    @override_settings(WHATSAPP_CRON_SEGREDO=f'  {SEGREDO}\n')
    def test_tolera_espaco_e_quebra_de_linha_no_segredo(self):
        """Valor colado no painel do servidor costuma vir com um `\\n` no fim."""
        self.assertEqual(self._disparar().status_code, 200)
        self.assertEqual(self._disparar(f'{SEGREDO} ').status_code, 200)

    def test_nao_exige_csrf(self):
        cliente = self.client_class(enforce_csrf_checks=True)
        resposta = cliente.post(self.rota, headers={'X-Cron-Segredo': SEGREDO})
        self.assertEqual(resposta.status_code, 200)

    def test_sem_nada_na_hora_roda_sem_erro(self):
        resposta = self._disparar()
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json(), {
            'ok': True, 'agenda_do_dia': 0, 'pendencias_da_semana': 0,
            'lembrete_compromisso': 0, 'aviso_pagamento': 0, 'erros': []})

    def test_agenda_da_manha_sai_uma_vez(self):
        self._sessao_hoje(self.ana)
        self.assertEqual(self._disparar().json()['agenda_do_dia'], 1)
        self.assertEqual(self._disparar().json()['agenda_do_dia'], 0)
        self.assertEqual(len(assuntos(self.ana, 'agenda_do_dia')), 1)

    def test_chega_anonima_e_processa_cada_psicologo_no_proprio_escopo(self):
        bruno = criar_psicologo(
            'Bruno Lima', whatsapp_agenda_manha=True, whatsapp_agenda_manha_hora=time(0, 0))
        desligado = criar_psicologo(
            'Clara Reis', whatsapp_ligado=False,
            whatsapp_agenda_manha=True, whatsapp_agenda_manha_hora=time(0, 0))
        for psicologo in (self.ana, bruno, desligado):
            self._sessao_hoje(psicologo)
        visto = []

        def enviar(telefone, modelo, variaveis):
            visto.append((db.papel_atual(), Paciente.todos.count()))
            return meta.Envio(ok=True, simulado=True)

        with mock.patch.object(meta, 'enviar_modelo', enviar):
            resposta = self._disparar()

        self.assertEqual(resposta.json()['agenda_do_dia'], 2)
        # Dentro do escopo de cada um o banco só mostra o paciente dele.
        self.assertEqual(visto, [(PAPEL_APLICACAO, 1), (PAPEL_APLICACAO, 1)])
        self.assertEqual(len(assuntos(self.ana)), 1)
        self.assertEqual(len(assuntos(bruno)), 1)
        self.assertEqual(assuntos(desligado), [])

    def test_funciona_igual_com_alguem_logado_no_navegador(self):
        bruno = criar_psicologo(
            'Bruno Lima', whatsapp_agenda_manha=True, whatsapp_agenda_manha_hora=time(0, 0))
        self._sessao_hoje(bruno)
        self.client.force_login(self.ana)
        self.assertEqual(self._disparar().json()['agenda_do_dia'], 1)

    def test_erro_no_motor_vira_500_com_a_causa_no_corpo(self):
        with mock.patch.object(servicos, 'disparar', side_effect=ValueError('boom')), \
                self.assertLogs('lembretes', level='ERROR') as logs, \
                self.assertLogs('django.request', level='ERROR'):
            resposta = self._disparar()
        self.assertEqual(resposta.status_code, 500)
        self.assertFalse(resposta.json()['ok'])
        self.assertIn('ValueError: boom', resposta.json()['erros'][0])
        self.assertTrue(any(servicos.FALHA_DO_CRON in linha for linha in logs.output))

    def test_falha_na_conta_de_um_nao_desfaz_o_que_saiu_para_o_outro(self):
        bruno = criar_psicologo(
            'Bruno Lima', whatsapp_agenda_manha=True, whatsapp_agenda_manha_hora=time(0, 0))
        for psicologo in (self.ana, bruno):
            self._sessao_hoje(psicologo)
        original = servicos._disparar_do

        def quebra_na_ana(psicologo, agora):
            if psicologo == self.ana:
                raise ValueError('boom')
            return original(psicologo, agora)

        with mock.patch.object(servicos, '_disparar_do', quebra_na_ana), \
                self.assertLogs('lembretes', level='ERROR'):
            resposta = self._disparar()

        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(resposta.json()['ok'])
        self.assertIn('ValueError: boom', resposta.json()['erros'][0])
        self.assertEqual(len(assuntos(bruno)), 1)
        self.assertEqual(self._disparar().json()['agenda_do_dia'], 1)  # só a da Ana
