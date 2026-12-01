"""Botão "Registrar" das contas em aberto do financeiro.

Leva à tela de novo recebimento com o paciente e o saldo da conta já
preenchidos. É o mesmo botão da seção "Em atraso", agora também na tabela.
"""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from financeiro.models import ContaAReceber
from pacientes.models import Paciente

Psicologo = get_user_model()


class RegistrarDaConta(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        self.fernanda = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Fernanda Lima')
        self.hoje = date.today()
        self.client.force_login(self.ana)

    def _conta(self, paciente, **extra):
        dados = {'valor': Decimal('200.00'), 'vencimento': self.hoje,
                 'competencia': self.hoje.replace(day=1)}
        dados.update(extra)
        return ContaAReceber.todos.create(psicologo=self.ana, caso=paciente.caso_individual, **dados)

    def _link(self, paciente, valor):
        return f'{reverse("novo_recebimento")}?caso={paciente.caso_individual.pk}&amp;valor={valor}'

    def test_conta_aberta_tem_botao_registrar_com_paciente_e_saldo(self):
        self._conta(self.fernanda)
        resposta = self.client.get(reverse('financeiro'))
        self.assertContains(resposta, f'href="{self._link(self.fernanda, "200.00")}"')
        self.assertContains(resposta, 'Registrar recebimento de Fernanda Lima')

    def test_o_nome_do_botao_e_o_mesmo_nas_duas_secoes(self):
        self._conta(self.fernanda, vencimento=self.hoje - timedelta(days=10))
        conteudo = self.client.get(reverse('financeiro')).content.decode()
        self.assertNotIn('>Receber<', conteudo)

    def test_pagamento_parcial_leva_so_o_que_falta(self):
        self._conta(self.fernanda, valor_pago=Decimal('50.00'))
        resposta = self.client.get(reverse('financeiro'))
        self.assertContains(resposta, self._link(self.fernanda, '150.00'))

    def test_secao_em_atraso_tambem_leva_o_saldo(self):
        self._conta(self.fernanda, vencimento=self.hoje - timedelta(days=10),
                    competencia=(self.hoje - timedelta(days=40)).replace(day=1),
                    valor_pago=Decimal('20.00'))
        resposta = self.client.get(reverse('financeiro'))
        self.assertContains(resposta, self._link(self.fernanda, '180.00'))

    def test_conta_quitada_nao_tem_botao(self):
        self._conta(self.fernanda, situacao='quitada', valor_pago=Decimal('200.00'))
        resposta = self.client.get(reverse('financeiro'))
        self.assertNotContains(resposta, f'?caso={self.fernanda.caso_individual.pk}&amp;valor=')

    def test_o_formulario_abre_com_paciente_e_valor_preenchidos(self):
        outro = Paciente.todos.create(psicologo=self.ana, nome_completo='Carlos Dias')
        url = f'{reverse("novo_recebimento")}?caso={self.fernanda.caso_individual.pk}&valor=150.00'
        resposta = self.client.get(url)

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(
            resposta, f'value="{self.fernanda.caso_individual.pk}" selected')
        self.assertNotContains(resposta, f'value="{outro.caso_individual.pk}" selected')
        self.assertContains(resposta, 'value="150,00"')

    def test_valor_invalido_na_url_deixa_o_campo_vazio(self):
        for bruto in ('abc', '-10', '0', 'NaN', 'Infinity', '1e20'):
            with self.subTest(valor=bruto):
                url = f'{reverse("novo_recebimento")}?caso={self.fernanda.caso_individual.pk}&valor={bruto}'
                resposta = self.client.get(url)
                self.assertEqual(resposta.status_code, 200)
                self.assertEqual(resposta.context['formulario']['valor'].value(), None)

    def test_valor_sugerido_pode_ser_alterado_antes_de_salvar(self):
        """É sugestão: o que vale é o que o terapeuta enviar."""
        conta = self._conta(self.fernanda)
        self.client.post(reverse('novo_recebimento'), {
            'caso': self.fernanda.caso_individual.pk, 'valor': '120,00',
            'data': self.hoje.isoformat(), 'forma': 'pix',
        })
        conta.refresh_from_db()
        self.assertEqual(conta.valor_pago, Decimal('120.00'))

    def test_paciente_de_outro_psicologo_nao_e_selecionado(self):
        """Mexer no número da URL não pode expor paciente alheio."""
        bia = Psicologo.objects.create_user(
            email='bia@exemplo.com', password='x', nome_completo='Bia Lima')
        dela = Paciente.todos.create(psicologo=bia, nome_completo='Paciente da Bia')

        resposta = self.client.get(
            f'{reverse("novo_recebimento")}?caso={dela.caso_individual.pk}&valor=100.00')
        self.assertEqual(resposta.status_code, 200)
        self.assertNotContains(resposta, 'Paciente da Bia')
