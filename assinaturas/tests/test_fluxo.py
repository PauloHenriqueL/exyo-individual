"""A assinatura: assinar de cara ou testar grátis por 7 dias.

- `EscolhaDoPlano` — a conta recém-criada só tem um lugar para ir; as duas
  portas; o teste é um por conta.
- `PrazoDoTeste` — o fim do teste é calculado; encerrado, o sistema tranca e o
  dado fica; assinar destranca.
- `AcessoLiberado` — na rodada aberta de testes nada redireciona.
- `PagamentoSimulado` — só existe fora de produção, e nunca pede dado de cartão.
- `Isolamento` — cada psicólogo enxerga a própria assinatura; conta criada por
  código não é trancada.
- `PapelDoBanco` — a assinatura é lida sob o papel da aplicação.
"""

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from assinaturas import servicos
from assinaturas.models import Assinatura, PrecoDaAssinatura
from core import db
from core.rls import PAPEL_APLICACAO

Psicologo = get_user_model()


# Fixados aqui: o `.env` de quem roda a suíte não pode mudar o que ela prova.
@override_settings(ACESSO_LIBERADO=False, ASAAS_API_KEY='')
class Base(TestCase):
    def setUp(self):
        self.cora = Psicologo.objects.create_user(
            email='cora@exemplo.com', password='x', nome_completo='Cora Lima')
        self.client.force_login(self.cora)

    def assinatura(self):
        return Assinatura.objetos.do(self.cora).first()

    def encerrar_o_teste(self):
        Assinatura.todos.filter(psicologo=self.cora).update(
            teste_termina_em=timezone.now() - timedelta(minutes=1))


class ContaNova(Base):
    """Como a conta sai da tela de criar conta: sem assinatura e com o cadastro
    por concluir."""

    def setUp(self):
        super().setUp()
        # `create=True` enquanto a propriedade não chega pela etapa 4a.
        incompleto = mock.patch.object(Psicologo, 'cadastro_completo', False, create=True)
        incompleto.start()
        self.addCleanup(incompleto.stop)


class EscolhaDoPlano(ContaNova):
    def test_conta_recem_criada_so_tem_a_escolha_do_plano_para_ir(self):
        for nome in ['painel', 'pacientes', 'agenda', 'configuracao']:
            with self.subTest(tela=nome):
                self.assertRedirects(self.client.get(reverse(nome)), reverse('assinatura'),
                                     fetch_redirect_response=False)

    def test_a_tela_oferece_as_duas_portas_e_nao_inventa_preco(self):
        resposta = self.client.get(reverse('assinatura'))
        self.assertContains(resposta, 'Testar grátis por 7 dias')
        self.assertContains(resposta, 'Assinar agora')
        self.assertNotContains(resposta, 'R$')

    def test_com_preco_definido_a_tela_mostra(self):
        PrecoDaAssinatura.objects.filter(pk=1).update(valor_mensal=Decimal('89.90'))
        self.assertContains(self.client.get(reverse('assinatura')), 'R$ 89,90')

    def test_sem_para_onde_ir_a_tela_sai_sem_a_navegacao(self):
        resposta = self.client.get(reverse('assinatura'))
        self.assertNotContains(resposta, 'menu-principal')
        self.assertContains(resposta, 'Sair')

    def test_teste_gratis_comeca_sem_dado_de_pagamento_e_abre_o_sistema(self):
        resposta = self.client.post(reverse('assinatura'))
        self.assertRedirects(resposta, reverse('painel'), fetch_redirect_response=False)
        # Não tranca: o painel não manda para a assinatura (pode mandar ao quiz).
        self.assertNotEqual(self.client.get(reverse('painel')).get('Location'), reverse('assinatura'))
        assinatura = self.assinatura()
        self.assertEqual((assinatura.estado, assinatura.meio), ('teste', ''))
        self.assertEqual(assinatura.dias_de_teste_restantes(), 7)

    def test_assinar_agora_leva_ao_pagamento_sem_criar_nada(self):
        self.assertContains(self.client.get(reverse('assinatura')),
                            f'href="{reverse("pagar_assinatura")}"')
        self.assertEqual(self.client.get(reverse('pagar_assinatura')).status_code, 200)
        self.assertIsNone(self.assinatura())

    def test_o_teste_e_um_por_conta(self):
        self.client.post(reverse('assinatura'))
        fim = self.assinatura().teste_termina_em
        self.client.post(reverse('assinatura'))
        self.assertEqual(self.assinatura().teste_termina_em, fim)
        self.assertEqual(Assinatura.objetos.do(self.cora).count(), 1)

    def test_sair_funciona_antes_de_escolher(self):
        self.assertEqual(self.client.post(reverse('logout')).status_code, 302)
        self.assertNotIn('_auth_user_id', self.client.session)


class PrazoDoTeste(Base):
    def setUp(self):
        super().setUp()
        servicos.comecar_teste(self.cora)

    def test_o_prazo_e_calculado(self):
        assinatura = self.assinatura()
        agora = timezone.now()
        self.assertTrue(assinatura.em_teste(agora + timedelta(days=6, hours=23)))
        self.assertTrue(assinatura.teste_encerrado(agora + timedelta(days=7, minutes=1)))
        self.assertEqual(assinatura.dias_de_teste_restantes(agora + timedelta(days=6, hours=12)), 1)
        self.assertEqual(assinatura.dias_de_teste_restantes(agora + timedelta(days=8)), 0)

    def test_durante_o_teste_o_sistema_abre_e_o_prazo_fica_a_vista(self):
        resposta = self.client.get(reverse('painel'), follow=True)
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, 'Faltam <strong>7 dias</strong> de teste grátis')

    def test_no_ultimo_dia_o_aviso_fala_no_singular(self):
        Assinatura.todos.filter(psicologo=self.cora).update(
            teste_termina_em=timezone.now() + timedelta(hours=3))
        self.assertContains(self.client.get(reverse('painel'), follow=True),
                            'Falta <strong>1 dia</strong> de teste grátis')

    def test_a_tela_da_assinatura_mostra_o_que_resta_sem_repetir_o_aviso(self):
        resposta = self.client.get(reverse('assinatura'))
        self.assertContains(resposta, 'Dias de teste que restam')
        self.assertContains(resposta, '7 dias')
        self.assertNotContains(resposta, 'faixa-teste')

    def test_teste_encerrado_tranca_tudo_menos_a_assinatura_e_a_saida(self):
        self.encerrar_o_teste()
        for nome in ['painel', 'pacientes', 'prontuario', 'configuracao']:
            with self.subTest(tela=nome):
                self.assertRedirects(self.client.get(reverse(nome)), reverse('assinatura'),
                                     fetch_redirect_response=False)
        resposta = self.client.get(reverse('assinatura'))
        self.assertContains(resposta, 'Seu teste grátis terminou')
        self.assertContains(resposta, 'continua guardado')
        self.assertEqual(self.client.post(reverse('logout')).status_code, 302)

    def test_teste_encerrado_nao_da_direito_a_outro(self):
        self.encerrar_o_teste()
        self.client.post(reverse('assinatura'))
        self.assertTrue(self.assinatura().teste_encerrado())

    @override_settings(ASSINATURA_SIMULADA=True)
    def test_assinar_depois_do_fim_destranca(self):
        self.encerrar_o_teste()
        self.client.post(reverse('pagar_assinatura'), {'meio': 'pix_automatico'})
        # Não tranca: o painel não manda para a assinatura (pode mandar ao quiz).
        self.assertNotEqual(self.client.get(reverse('painel')).get('Location'), reverse('assinatura'))
        self.assertEqual(self.assinatura().estado, 'ativa')

    def test_assinatura_ativa_mostra_desde_quando_e_o_meio(self):
        servicos.ativar(self.cora, Assinatura.Meio.PIX_AUTOMATICO)
        resposta = self.client.get(reverse('assinatura'))
        self.assertContains(resposta, 'Ativa desde')
        self.assertContains(resposta, timezone.localdate().strftime('%d/%m/%Y'))
        self.assertContains(resposta, 'PIX')
        self.assertRedirects(self.client.get(reverse('pagar_assinatura')), reverse('assinatura'),
                             fetch_redirect_response=False)


@override_settings(ACESSO_LIBERADO=True)
class AcessoLiberado(ContaNova):
    def test_conta_sem_assinatura_nenhuma_usa_o_sistema(self):
        # Não tranca: o painel não manda para a assinatura (pode mandar ao quiz).
        self.assertNotEqual(self.client.get(reverse('painel')).get('Location'), reverse('assinatura'))

    def test_teste_encerrado_nao_tranca(self):
        servicos.comecar_teste(self.cora, agora=timezone.now() - timedelta(days=8))
        # Não tranca: o painel não manda para a assinatura (pode mandar ao quiz).
        self.assertNotEqual(self.client.get(reverse('painel')).get('Location'), reverse('assinatura'))


class PagamentoSimulado(ContaNova):
    @override_settings(ASSINATURA_SIMULADA=True)
    def test_a_tela_so_pergunta_o_meio_e_nunca_pede_cartao(self):
        resposta = self.client.get(reverse('pagar_assinatura'))
        self.assertContains(resposta, 'Cartão de crédito')
        self.assertContains(resposta, 'PIX')
        self.assertContains(resposta, 'Ambiente de teste')
        conteudo = resposta.content.decode().lower()
        for proibido in ['name="numero', 'name="cartao', 'name="cvv', 'cc-number', 'autocomplete="cc-']:
            self.assertNotIn(proibido, conteudo)

    @override_settings(ASSINATURA_SIMULADA=True)
    def test_pagamento_confirmado_ativa_e_abre_o_sistema(self):
        resposta = self.client.post(reverse('pagar_assinatura'), {'meio': 'cartao'})
        self.assertRedirects(resposta, reverse('painel'), fetch_redirect_response=False)
        assinatura = self.assinatura()
        self.assertEqual((assinatura.estado, assinatura.meio), ('ativa', 'cartao'))
        self.assertIsNotNone(assinatura.ativa_desde)
        # Não tranca: o painel não manda para a assinatura (pode mandar ao quiz).
        self.assertNotEqual(self.client.get(reverse('painel')).get('Location'), reverse('assinatura'))

    @override_settings(ASSINATURA_SIMULADA=True)
    def test_meio_desconhecido_nao_ativa(self):
        self.client.post(reverse('pagar_assinatura'), {'meio': 'boleto'})
        self.assertIsNone(self.assinatura())

    @override_settings(ASSINATURA_SIMULADA=False)
    def test_em_producao_o_botao_de_simular_nao_existe_nem_funciona(self):
        self.assertNotContains(self.client.get(reverse('pagar_assinatura')), 'Simular pagamento')
        resposta = self.client.post(reverse('pagar_assinatura'), {'meio': 'cartao'})
        self.assertEqual(resposta.status_code, 404)
        self.assertIsNone(self.assinatura())


@override_settings(ACESSO_LIBERADO=False)
class Isolamento(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        self.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')

    def test_conta_criada_por_codigo_nao_e_trancada(self):
        self.client.force_login(self.ana)
        # Não tranca: o painel não manda para a assinatura (pode mandar ao quiz).
        self.assertNotEqual(self.client.get(reverse('painel')).get('Location'), reverse('assinatura'))

    def test_cada_um_enxerga_so_a_propria_assinatura(self):
        servicos.comecar_teste(self.ana)
        self.assertIsNone(Assinatura.objetos.do(self.bruno).first())
        servicos.ativar(self.bruno, Assinatura.Meio.CARTAO)
        self.assertEqual(Assinatura.objetos.do(self.ana).get().estado, 'teste')
        # O banco também separa, mesmo para quem consulta sem escopo.
        with db.no_escopo_de(self.ana.pk):
            self.assertEqual([a.psicologo_id for a in Assinatura.todos.all()], [self.ana.pk])

    def test_o_teste_vencido_de_um_nao_tranca_o_outro(self):
        servicos.comecar_teste(self.ana, agora=timezone.now() - timedelta(days=8))
        self.client.force_login(self.bruno)
        # Não tranca: o painel não manda para a assinatura (pode mandar ao quiz).
        self.assertNotEqual(self.client.get(reverse('painel')).get('Location'), reverse('assinatura'))
        self.client.force_login(self.ana)
        self.assertRedirects(self.client.get(reverse('painel')), reverse('assinatura'),
                             fetch_redirect_response=False)


class PapelDoBanco(Base):
    """O middleware roda dentro da janela do `PapelDoBancoMiddleware`."""

    def _papeis_ao_ler(self, pedir):
        papeis = []

        def espiar(executar, sql, parametros, muitos, contexto):
            if 'FROM "assinatura"' in sql:
                papeis.append(db.papel_atual())
            return executar(sql, parametros, muitos, contexto)

        with connection.execute_wrapper(espiar):
            pedir()
        return papeis

    def test_a_assinatura_e_lida_uma_vez_sob_o_papel_da_aplicacao(self):
        papeis = self._papeis_ao_ler(lambda: self.client.get(reverse('assinatura')))
        self.assertEqual(papeis, [PAPEL_APLICACAO])

    def test_tela_que_dispensa_o_escopo_nao_le_a_assinatura(self):
        """Sob o papel da web a tabela nem é alcançável: ler ali quebraria a saída."""
        self.assertEqual(self._papeis_ao_ler(lambda: self.client.post(reverse('logout'))), [])
