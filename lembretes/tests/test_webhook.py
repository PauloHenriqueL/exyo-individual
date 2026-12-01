"""O webhook da Meta: verificação, assinatura e a resposta Sim/Não.

A requisição chega anônima, sob o papel da web, e o motor desce de psicólogo em
psicólogo até o que reconhece o id da mensagem respondida.
"""

import hashlib
import hmac
import json

from django.test import TestCase, override_settings
from django.urls import reverse

from financeiro.models import ContaAReceber
from lembretes import servicos
from lembretes.models import LembreteEnviado

from .base import DIA, carteiro, criar_paciente, criar_psicologo, criar_sessao, momento, sem_rede

SEGREDO = 'segredo-do-app'
VERIFICACAO = 'frase-de-verificacao'
NUMERO = '123456789'
WAMID = 'wamid.HBgM-abc123'


@override_settings(WHATSAPP_APP_SECRET=SEGREDO, WHATSAPP_WEBHOOK_VERIFY_TOKEN=VERIFICACAO,
                   WHATSAPP_PHONE_NUMBER_ID=NUMERO)
class Base(TestCase):
    def setUp(self):
        self.ana = criar_psicologo('Ana Souza', whatsapp_confirmacoes=True)
        self.joao = criar_paciente(self.ana, 'João Silva', lembrete=True)
        self.sessao = criar_sessao(self.joao.caso_individual, momento(DIA, 14))
        LembreteEnviado.todos.create(
            psicologo=self.ana, wamid=WAMID,
            assunto=f'sessao:{self.sessao.pk}:{self.joao.pk}:202612021400')
        self.rota = reverse('webhook_whatsapp')

    def _carga(self, texto='Sim', context_id=WAMID, de='5531999990000', numero=NUMERO):
        return {'entry': [{'changes': [{'value': {
            'metadata': {'phone_number_id': numero},
            'messages': [{'from': de, 'id': 'msg-entrante', 'type': 'button',
                          'context': {'id': context_id},
                          'button': {'text': texto, 'payload': texto}}],
        }}]}]}

    def _postar(self, carga, assinatura=None, cliente=None):
        corpo = carga if isinstance(carga, bytes) else json.dumps(carga).encode()
        if assinatura is None:
            assinatura = 'sha256=' + hmac.new(
                SEGREDO.encode(), corpo, hashlib.sha256).hexdigest()
        return (cliente or self.client).post(
            self.rota, data=corpo, content_type='application/json',
            headers={'X-Hub-Signature-256': assinatura})

    def _respostas_registradas(self, psicologo=None) -> int:
        return LembreteEnviado.todos.filter(
            psicologo=psicologo or self.ana, assunto__startswith='resposta:').count()


class Verificacao(Base):
    def _verificar(self, token):
        return self.client.get(self.rota, {
            'hub.mode': 'subscribe', 'hub.verify_token': token, 'hub.challenge': '42'})

    def test_get_com_a_frase_certa_devolve_o_desafio(self):
        resposta = self._verificar(VERIFICACAO)
        self.assertEqual((resposta.status_code, resposta.content), (200, b'42'))

    def test_get_com_a_frase_errada_recusa(self):
        self.assertEqual(self._verificar('errada').status_code, 403)

    @override_settings(WHATSAPP_WEBHOOK_VERIFY_TOKEN='')
    def test_sem_frase_configurada_recusa_ate_a_frase_vazia(self):
        self.assertEqual(self._verificar('').status_code, 403)


class Assinatura(Base):
    def test_post_sem_assinatura_valida_recusa_e_nao_processa(self):
        for assinatura in ('sha256=errado', '', 'md5=abc'):
            with self.subTest(assinatura=assinatura), carteiro() as entregue:
                resposta = self._postar(self._carga(), assinatura=assinatura)
                self.assertEqual(resposta.status_code, 403)
                self.assertEqual(entregue.modelos + entregue.textos, [])
        self.assertEqual(self._respostas_registradas(), 0)

    @override_settings(WHATSAPP_APP_SECRET='')
    def test_sem_segredo_configurado_nada_e_aceito(self):
        corpo = json.dumps(self._carga()).encode()
        assinatura = 'sha256=' + hmac.new(b'', corpo, hashlib.sha256).hexdigest()
        self.assertEqual(self._postar(corpo, assinatura=assinatura).status_code, 403)

    def test_nao_exige_csrf_nem_login(self):
        cliente = self.client_class(enforce_csrf_checks=True)
        self.assertEqual(self._postar(self._carga(), cliente=cliente).status_code, 200)
        self.assertEqual(self._respostas_registradas(), 1)

    def test_corpo_ilegivel_assinado_recebe_200(self):
        self.assertEqual(self._postar(b'{isto nao e json').status_code, 200)


class SimOuNao(Base):
    def test_sim_avisa_o_psicologo_e_agradece_ao_paciente_uma_vez(self):
        with carteiro() as entregue:
            self.assertEqual(self._postar(self._carga('Sim')).status_code, 200)
            # A Meta reenvia o mesmo clique: nada sai de novo.
            self.assertEqual(self._postar(self._carga('Sim')).status_code, 200)

        self.assertEqual(entregue.modelos, [
            ('(31) 98888-7777', 'paciente_confirmou', ['João', '14:00'])])
        self.assertEqual(entregue.textos, [('(31) 99999-0000', servicos.AGRADECE)])
        self.assertEqual(self._respostas_registradas(), 1)

    def test_nao_avisa_que_o_paciente_nao_vem(self):
        with carteiro() as entregue:
            self._postar(self._carga('Não'))
        self.assertEqual(entregue.modelos, [
            ('(31) 98888-7777', 'paciente_nao_vem', ['João', '14:00'])])
        self.assertEqual(entregue.textos, [('(31) 99999-0000', servicos.REMARCAR)])

    def test_botao_interativo_tambem_vale(self):
        carga = self._carga()
        mensagem = carga['entry'][0]['changes'][0]['value']['messages'][0]
        mensagem.pop('button')
        mensagem.update(type='interactive', interactive={
            'type': 'button_reply', 'button_reply': {'id': 'nao', 'title': 'Nao'}})
        with carteiro() as entregue:
            self._postar(carga)
        self.assertEqual(entregue.modelos[0][1], 'paciente_nao_vem')

    def test_a_resposta_nao_altera_sessao_presenca_nem_cobranca(self):
        antes = self.sessao.atualizado_em
        for texto in ('Sim', 'Não'):
            self._postar(self._carga(texto))
        self.sessao.refresh_from_db()
        self.assertEqual(
            (self.sessao.status, self.sessao.cobrada, self.sessao.conta_id, self.sessao.atualizado_em),
            ('agendada', False, None, antes))
        self.assertFalse(ContaAReceber.todos.exists())

    def test_quem_nao_quis_confirmacoes_nao_e_avisado_mas_o_paciente_e_respondido(self):
        self.ana.whatsapp_confirmacoes = False
        self.ana.save()
        with carteiro() as entregue:
            self._postar(self._carga('Sim'))
        self.assertEqual(entregue.modelos, [])
        self.assertEqual(len(entregue.textos), 1)

    def test_paciente_que_retirou_o_consentimento_nao_recebe_a_cortesia(self):
        self.joao.whatsapp_consentimento_em = None
        self.joao.save()
        with carteiro() as entregue:
            self._postar(self._carga('Não'))
        self.assertEqual(entregue.textos, [])
        self.assertEqual(entregue.modelos[0][1], 'paciente_nao_vem')

    def test_com_o_interruptor_mestre_desligado_nada_sai(self):
        self.ana.whatsapp_ligado = False
        self.ana.save()
        with carteiro() as entregue:
            self.assertEqual(self._postar(self._carga('Sim')).status_code, 200)
        self.assertEqual(entregue.modelos + entregue.textos, [])
        self.assertEqual(self._respostas_registradas(), 0)

    def test_o_que_nao_e_resposta_a_um_lembrete_de_sessao_e_ignorado(self):
        LembreteEnviado.todos.create(
            psicologo=self.ana, wamid='wamid.do-resumo', assunto='agenda_do_dia:2026-12-02')
        texto_solto = self._carga()
        texto_solto['entry'][0]['changes'][0]['value']['messages'][0].update(
            type='text', text={'body': 'Sim'})
        cargas = {
            'id desconhecido': self._carga(context_id='wamid.desconhecido'),
            'lembrete que não espera resposta': self._carga(context_id='wamid.do-resumo'),
            'outro número do app': self._carga(numero='999'),
            'botão que não é sim nem não': self._carga('Talvez'),
            'texto solto': texto_solto,
            'aviso de entrega': {'entry': [{'changes': [{'value': {
                'metadata': {'phone_number_id': NUMERO},
                'statuses': [{'id': WAMID, 'status': 'delivered'}]}}]}]},
        }
        for caso, carga in cargas.items():
            with self.subTest(caso=caso), carteiro() as entregue:
                self.assertEqual(self._postar(carga).status_code, 200)
                self.assertEqual(entregue.modelos + entregue.textos, [])
        self.assertEqual(self._respostas_registradas(), 0)

    def test_numero_sem_o_nono_digito_casa_com_o_paciente(self):
        with carteiro(), self.assertNoLogs('lembretes.servicos', level='WARNING'):
            self._postar(self._carga(de='553199990000'))
        self.assertEqual(self._respostas_registradas(), 1)

    def test_numero_diferente_e_registrado_sem_dado_do_paciente(self):
        with carteiro(), self.assertLogs('lembretes.servicos', level='WARNING') as logs:
            self._postar(self._carga(de='5511911112222'))
        self.assertNotIn('João', ' '.join(logs.output))
        self.assertNotIn('11911112222', ' '.join(logs.output))
        self.assertEqual(self._respostas_registradas(), 1)

    def test_em_modo_simulado_nao_abre_conexao(self):
        with sem_rede() as tentativas:
            self.assertEqual(self._postar(self._carga('Sim')).status_code, 200)
        for tentativa in tentativas:
            tentativa.assert_not_called()
        self.assertTrue(LembreteEnviado.todos.get(assunto__startswith='resposta:').simulado)


class DeQuemEOLembrete(Base):
    """O id da mensagem é procurado psicólogo a psicólogo, cada um no seu escopo."""

    def setUp(self):
        super().setUp()
        self.bruno = criar_psicologo(
            'Bruno Lima', telefone='(31) 97777-0000', whatsapp_confirmacoes=True)
        self.rita = criar_paciente(self.bruno, 'Rita Prado', celular='(31) 96666-1111')
        sessao = criar_sessao(self.rita.caso_individual, momento(DIA, 16, 30))
        LembreteEnviado.todos.create(
            psicologo=self.bruno, wamid='wamid.do-bruno',
            assunto=f'sessao:{sessao.pk}:{self.rita.pk}:202612021630')

    def test_a_resposta_chega_ao_dono_do_lembrete(self):
        with carteiro() as entregue:
            self._postar(self._carga('Sim', context_id='wamid.do-bruno', de='5531966661111'))

        self.assertEqual(entregue.modelos, [
            ('(31) 97777-0000', 'paciente_confirmou', ['Rita', '16:30'])])
        self.assertEqual(entregue.textos, [('(31) 96666-1111', servicos.AGRADECE)])
        self.assertEqual(self._respostas_registradas(self.bruno), 1)
        self.assertEqual(self._respostas_registradas(self.ana), 0)

    def test_duas_respostas_na_mesma_chamada_vao_cada_uma_ao_seu_dono(self):
        carga = self._carga('Sim')
        carga['entry'][0]['changes'][0]['value']['messages'].append(
            self._carga('Não', context_id='wamid.do-bruno', de='5531966661111')
            ['entry'][0]['changes'][0]['value']['messages'][0])
        with carteiro() as entregue:
            self._postar(carga)

        self.assertEqual(sorted(modelo for _, modelo, _ in entregue.modelos),
                         ['paciente_confirmou', 'paciente_nao_vem'])
        self.assertEqual(self._respostas_registradas(self.ana), 1)
        self.assertEqual(self._respostas_registradas(self.bruno), 1)
