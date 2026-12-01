"""A cobrança pelo Asaas, com a API dele trocada por dublês.

- `Assinar` — o botão cria a assinatura lá e leva à fatura; não ativa nada;
  clicar de novo não abre outra; sem CPF, sem preço ou com o Asaas fora do ar,
  a tela explica.
- `Aviso` — o webhook: sem o token certo nada passa; pagamento confirmado
  ativa (sob o escopo do dono, chegando anônimo); mensalidade não reinicia a
  data; assinatura que não é nossa é ignorada; cancelamento fecha a porta.
- `Cancelar` — o psicólogo cancela pela tela.
- `Preco` — todo mundo lê, só superusuário altera, inclusive por SQL cru.
- `Cliente` — o que vai e o que volta da API.
"""

import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from assinaturas import asaas, servicos
from assinaturas.models import Assinatura, CobrancaDaAssinatura, PrecoDaAssinatura
from core import db

Psicologo = get_user_model()

TOKEN = 'token-do-webhook'
FATURA = 'https://sandbox.asaas.com/i/abc123'


@override_settings(ACESSO_LIBERADO=False, ASAAS_API_KEY='chave-sandbox', ASAAS_WEBHOOK_TOKEN=TOKEN)
class Base(TestCase):
    def setUp(self):
        PrecoDaAssinatura.objects.filter(pk=1).update(valor_mensal=Decimal('89.90'))
        self.cora = Psicologo.objects.create_user(
            email='cora@exemplo.com', password='x', nome_completo='Cora Lima', cpf='52998224725')
        self.client.force_login(self.cora)
        self.api = {
            'criar_cliente': mock.patch.object(asaas, 'criar_cliente', return_value='cus_1').start(),
            'criar_assinatura': mock.patch.object(
                asaas, 'criar_assinatura', side_effect=self._nova_assinatura).start(),
            'primeira_cobranca': mock.patch.object(
                asaas, 'primeira_cobranca', return_value={'invoiceUrl': FATURA}).start(),
            'buscar_assinatura': mock.patch.object(
                asaas, 'buscar_assinatura',
                side_effect=lambda id_: {'id': id_, 'externalReference': str(self.cora.pk)}).start(),
            'cancelar_assinatura': mock.patch.object(asaas, 'cancelar_assinatura').start(),
        }
        self.addCleanup(mock.patch.stopall)
        self._contador = 0

    def _nova_assinatura(self, **_):
        self._contador += 1
        return {'id': f'sub_{self._contador}'}

    def assinatura(self):
        return Assinatura.objetos.do(self.cora).first()

    def avisar(self, evento, token=TOKEN):
        self.client.logout()
        return self.client.post(reverse('aviso_do_asaas'), json.dumps(evento),
                                content_type='application/json',
                                headers={'asaas-access-token': token})


class Assinar(Base):
    def test_leva_a_fatura_do_asaas_e_nao_ativa(self):
        resposta = self.client.post(reverse('pagar_assinatura'), {'meio': 'cartao'})
        self.assertRedirects(resposta, FATURA, fetch_redirect_response=False)
        self.assertIsNone(self.assinatura())
        cobranca = CobrancaDaAssinatura.objetos.do(self.cora).get()
        self.assertEqual((cobranca.id_da_assinatura, cobranca.valor), ('sub_1', Decimal('89.90')))
        chamada = self.api['criar_assinatura'].call_args.kwargs
        self.assertEqual((chamada['meio'], chamada['valor'], chamada['referencia']),
                         ('cartao', Decimal('89.90'), str(self.cora.pk)))

    def test_a_tela_mostra_o_preco_e_o_botao_do_asaas(self):
        resposta = self.client.get(reverse('pagar_assinatura'))
        self.assertContains(resposta, 'R$ 89,90')
        self.assertContains(resposta, 'Ir para o pagamento')
        self.assertNotContains(resposta, 'Simular')

    def test_clicar_de_novo_reaproveita_a_cobranca(self):
        self.client.post(reverse('pagar_assinatura'), {'meio': 'cartao'})
        self.client.post(reverse('pagar_assinatura'), {'meio': 'cartao'})
        self.assertEqual(self.api['criar_assinatura'].call_count, 1)
        self.assertEqual(CobrancaDaAssinatura.objetos.do(self.cora).count(), 1)

    def test_trocar_de_meio_cancela_a_anterior_e_reusa_o_cliente(self):
        self.client.post(reverse('pagar_assinatura'), {'meio': 'cartao'})
        self.client.post(reverse('pagar_assinatura'), {'meio': 'pix_automatico'})
        self.api['cancelar_assinatura'].assert_called_once_with('sub_1')
        self.assertEqual(self.api['criar_cliente'].call_count, 1)
        self.assertEqual(list(CobrancaDaAssinatura.objetos.do(self.cora).values_list(
            'id_da_assinatura', flat=True)), ['sub_2'])

    def test_sem_cpf_explica_e_nao_chama_o_asaas(self):
        Psicologo.objects.filter(pk=self.cora.pk).update(cpf='')
        resposta = self.client.post(reverse('pagar_assinatura'), {'meio': 'cartao'})
        self.assertContains(resposta, 'preencha o seu CPF')
        self.api['criar_cliente'].assert_not_called()

    def test_sem_preco_nao_cobra(self):
        PrecoDaAssinatura.objects.filter(pk=1).update(valor_mensal=None)
        resposta = self.client.post(reverse('pagar_assinatura'), {'meio': 'cartao'})
        self.assertContains(resposta, 'preço da assinatura ainda não foi definido')
        self.api['criar_assinatura'].assert_not_called()

    def test_asaas_fora_do_ar_explica_e_nao_grava(self):
        self.api['criar_assinatura'].side_effect = asaas.ErroDoAsaas('Não foi possível falar com o Asaas')
        resposta = self.client.post(reverse('pagar_assinatura'), {'meio': 'cartao'})
        self.assertContains(resposta, 'Não foi possível falar com o Asaas')
        self.assertFalse(CobrancaDaAssinatura.objetos.do(self.cora).exists())

    def test_pagamento_em_aberto_aparece_na_tela_da_assinatura(self):
        self.client.post(reverse('pagar_assinatura'), {'meio': 'cartao'})
        resposta = self.client.get(reverse('assinatura'))
        self.assertContains(resposta, 'Pagamento em aberto')
        self.assertContains(resposta, FATURA)


class Aviso(Base):
    def pagar(self, tipo='PAYMENT_CONFIRMED', assinatura='sub_1'):
        return self.avisar({'event': tipo, 'payment': {'id': 'pay_1', 'subscription': assinatura}})

    def setUp(self):
        super().setUp()
        self.client.post(reverse('pagar_assinatura'), {'meio': 'cartao'})

    def test_sem_token_ou_com_token_errado_nada_passa(self):
        self.assertEqual(self.avisar({'event': 'PAYMENT_CONFIRMED'}, token='outro').status_code, 403)
        with override_settings(ASAAS_WEBHOOK_TOKEN=''):
            self.assertEqual(self.avisar({'event': 'PAYMENT_CONFIRMED'}, token='').status_code, 403)
        self.assertIsNone(self.assinatura())

    def test_pagamento_confirmado_ativa_e_abre_o_sistema(self):
        resposta = self.pagar()
        self.assertEqual(resposta.content, b'ativada')
        assinatura = self.assinatura()
        self.assertEqual((assinatura.estado, assinatura.meio, assinatura.id_no_gateway),
                         ('ativa', 'cartao', 'sub_1'))
        self.assertFalse(CobrancaDaAssinatura.objetos.do(self.cora).exists())
        self.api['buscar_assinatura'].assert_called_once_with('sub_1')

    def test_pix_recebido_tambem_ativa(self):
        self.assertEqual(self.pagar('PAYMENT_RECEIVED').content, b'ativada')

    def test_a_mensalidade_seguinte_nao_reinicia_a_data(self):
        self.pagar()
        Assinatura.todos.filter(psicologo=self.cora).update(
            ativa_desde=timezone.now() - timedelta(days=40))
        self.assertEqual(self.pagar('PAYMENT_RECEIVED').content, b'ja_ativa')
        self.assertLess(self.assinatura().ativa_desde, timezone.now() - timedelta(days=39))

    def test_assinatura_que_nao_criamos_e_ignorada(self):
        self.api['buscar_assinatura'].side_effect = lambda id_: {'id': id_, 'externalReference': ''}
        self.assertEqual(self.pagar(assinatura='sub_alheia').content, b'desconhecida')
        self.assertIsNone(self.assinatura())

    def test_assinatura_de_outro_psicologo_nao_ativa_a_dele(self):
        bruno = Psicologo.objects.create_user(email='bruno@exemplo.com', password='x')
        self.api['buscar_assinatura'].side_effect = lambda id_: {
            'id': id_, 'externalReference': str(bruno.pk)}
        self.assertEqual(self.pagar().content, b'desconhecida')
        self.assertIsNone(Assinatura.objetos.do(bruno).first())
        self.assertIsNone(self.assinatura())

    def test_evento_que_nao_importa_e_ignorado(self):
        self.assertEqual(self.avisar({'event': 'PAYMENT_CREATED', 'payment': {}}).content, b'ignorado')

    def test_asaas_fora_do_ar_pede_para_reenviar(self):
        self.api['buscar_assinatura'].side_effect = asaas.ErroDoAsaas('fora')
        self.assertEqual(self.pagar().status_code, 503)

    def test_cancelamento_no_asaas_fecha_a_porta(self):
        self.pagar()
        resposta = self.avisar({'event': 'SUBSCRIPTION_DELETED', 'subscription': {'id': 'sub_1'}})
        self.assertEqual(resposta.content, b'cancelada')
        self.assertEqual(self.assinatura().estado, 'cancelada')
        self.client.force_login(self.cora)
        self.assertRedirects(self.client.get(reverse('painel')), reverse('assinatura'),
                             fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse('assinatura')), 'Assinar de novo')


class Cancelar(Base):
    def test_cancelar_pela_tela(self):
        servicos.ativar(self.cora, 'cartao', id_no_gateway='sub_9')
        self.assertContains(self.client.get(reverse('assinatura')), 'Cancelar a assinatura')
        self.client.post(reverse('cancelar_assinatura'))
        self.api['cancelar_assinatura'].assert_called_once_with('sub_9')
        self.assertEqual(self.assinatura().estado, 'cancelada')

    def test_assinar_de_novo_depois_de_cancelar(self):
        servicos.ativar(self.cora, 'cartao', id_no_gateway='sub_9')
        self.client.post(reverse('cancelar_assinatura'))
        self.client.post(reverse('pagar_assinatura'), {'meio': 'cartao'})
        self.avisar({'event': 'PAYMENT_CONFIRMED', 'payment': {'subscription': 'sub_1'}})
        assinatura = self.assinatura()
        self.assertEqual((assinatura.estado, assinatura.cancelada_em), ('ativa', None))


class Preco(TestCase):
    def _atualizar_como(self, psicologo):
        with transaction.atomic():
            db.assumir_papel_da_aplicacao(psicologo.pk)
            with connection.cursor() as cursor:
                cursor.execute('SELECT valor_mensal FROM preco_da_assinatura')
                lido = cursor.fetchall()
                cursor.execute('UPDATE preco_da_assinatura SET valor_mensal = 1')
                alteradas = cursor.rowcount
            db.devolver_papel()
        return lido, alteradas

    def test_todo_psicologo_le_e_so_superusuario_altera(self):
        comum = Psicologo.objects.create_user(email='comum@exemplo.com', password='x')
        admin = Psicologo.objects.create_superuser(email='admin@exemplo.com', password='x')
        self.assertEqual(self._atualizar_como(comum), ([(None,)], 0))
        self.assertEqual(self._atualizar_como(admin)[1], 1)
        self.assertEqual(PrecoDaAssinatura.atual(), Decimal('1'))


@override_settings(ASAAS_API_KEY='chave', ASAAS_URL='https://api-sandbox.asaas.com/v3/')
class Cliente(SimpleTestCase):
    def test_manda_a_chave_e_traduz_o_erro(self):
        resposta = mock.Mock(status_code=400)
        resposta.json.return_value = {'errors': [{'description': 'CPF inválido.'}]}
        with mock.patch('assinaturas.asaas.requests.request', return_value=resposta) as pedido:
            with self.assertRaisesMessage(asaas.ErroDoAsaas, 'CPF inválido.'):
                asaas.criar_cliente(nome='Cora', cpf='529.982.247-25', email='c@x.com', referencia='7')
        args, kwargs = pedido.call_args
        self.assertEqual(args, ('POST', 'https://api-sandbox.asaas.com/v3/customers'))
        self.assertEqual(kwargs['headers']['access_token'], 'chave')
        self.assertEqual(kwargs['json']['cpfCnpj'], '52998224725')

    def test_assinatura_mensal_no_meio_escolhido(self):
        resposta = mock.Mock(status_code=200)
        resposta.json.return_value = {'id': 'sub_1'}
        with mock.patch('assinaturas.asaas.requests.request', return_value=resposta) as pedido:
            asaas.criar_assinatura(cliente='cus_1', meio='pix_automatico', valor=Decimal('89.90'),
                                   vencimento=timezone.localdate(), referencia='7', descricao='x')
        corpo = pedido.call_args.kwargs['json']
        self.assertEqual((corpo['billingType'], corpo['cycle'], corpo['value']), ('PIX', 'MONTHLY', 89.9))
