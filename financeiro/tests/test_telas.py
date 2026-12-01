"""As telas do financeiro e da ficha do paciente."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda.models import Sessao
from financeiro import servicos
from financeiro.models import BaixaDeDespesa, ContaAReceber, Despesa, Recebimento
from pacientes.models import Paciente

Psicologo = get_user_model()


def aware(dia, hora=time(10)):
    return timezone.make_aware(
        datetime.combine(dia, hora), timezone.get_current_timezone())


class Base(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'))
        self.bruno = Psicologo.objects.create_user(
            email='b@exemplo.com', password='x', nome_completo='Bruno')
        self.paciente = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Joana Prado')
        self.client.force_login(self.ana)
        self.hoje = date.today()

    def conta(self, dia=None):
        s = Sessao.todos.create(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            inicio=aware(dia or self.hoje), duracao_min=50, valor=Decimal('200.00'))
        return servicos.pontuar_frequencia(s, 'realizada')


class TelaDoFinanceiro(Base):
    def test_abre(self):
        self.assertEqual(self.client.get(reverse('financeiro')).status_code, 200)

    def test_mostra_as_contas_do_mes(self):
        self.conta()
        self.assertEqual(len(self.client.get(reverse('financeiro')).context['contas']), 1)

    def test_resumo_separa_recebido_de_a_receber(self):
        self.conta()
        resumo = self.client.get(reverse('financeiro')).context['resumo']
        self.assertEqual(resumo['a_receber'], Decimal('200.00'))
        self.assertEqual(resumo['recebido'], Decimal('0.00'))

    def test_conta_vencida_aparece_na_lista_de_atraso(self):
        self.conta(dia=self.hoje - timedelta(days=40))
        vencidas = self.client.get(reverse('financeiro')).context['vencidas']
        self.assertEqual(len(vencidas), 1)

    def test_nao_vejo_conta_de_outro_psicologo(self):
        dele = Paciente.todos.create(psicologo=self.bruno, nome_completo='Dele')
        ContaAReceber.todos.create(
            psicologo=self.bruno, caso=dele.caso_individual, competencia=self.hoje.replace(day=1),
            valor=Decimal('100'), vencimento=self.hoje)
        self.assertEqual(len(self.client.get(reverse('financeiro')).context['contas']), 0)


class RegistrarRecebimento(Base):
    def test_registra_e_quita(self):
        conta = self.conta()
        self.client.post(reverse('novo_recebimento'), {
            'caso': self.paciente.caso_individual.pk, 'valor': '200,00',
            'data': self.hoje.isoformat(), 'forma': 'pix', 'observacao': '',
        })
        conta.refresh_from_db()
        self.assertEqual(conta.situacao, 'quitada')

    def test_valor_zero_e_recusado(self):
        resposta = self.client.post(reverse('novo_recebimento'), {
            'caso': self.paciente.caso_individual.pk, 'valor': '0',
            'data': self.hoje.isoformat(), 'forma': 'pix', 'observacao': '',
        })
        self.assertEqual(Recebimento.objetos.do(self.ana).count(), 0)
        self.assertTrue(resposta.context['formulario'].errors)

    def test_nao_registro_para_paciente_de_outro(self):
        dele = Paciente.todos.create(psicologo=self.bruno, nome_completo='Dele')
        self.client.post(reverse('novo_recebimento'), {
            'caso': dele.caso_individual.pk, 'valor': '100,00',
            'data': self.hoje.isoformat(), 'forma': 'pix', 'observacao': '',
        })
        self.assertEqual(Recebimento.todos.filter(caso=dele.caso_individual).count(), 0)

    def test_estornar_pela_tela(self):
        conta = self.conta()
        self.client.post(reverse('novo_recebimento'), {
            'caso': self.paciente.caso_individual.pk, 'valor': '200,00',
            'data': self.hoje.isoformat(), 'forma': 'pix', 'observacao': '',
        })
        r = Recebimento.objetos.do(self.ana).get()
        self.client.post(reverse('estornar_recebimento', args=[r.pk]))
        conta.refresh_from_db()
        self.assertEqual(conta.situacao, 'aberta')


class Despesas(Base):
    def payload(self, **extra):
        base = {'vencimento': self.hoje.isoformat(), 'categoria_nome': 'Aluguel',
                'descricao': 'Sala 402', 'valor': '1.200,00',
                'dedutivel': 'on', 'ja_paguei': 'on'}
        base.update(extra)
        return base

    def test_lanca_despesa_criando_a_categoria(self):
        self.client.post(reverse('nova_despesa'), self.payload())
        despesa = Despesa.objetos.do(self.ana).get()
        self.assertEqual(despesa.valor, Decimal('1200.00'))
        self.assertEqual(despesa.categoria.nome, 'Aluguel')
        self.assertTrue(despesa.categoria.dedutivel)

    def test_lancar_ja_paga_e_um_passo_so(self):
        """O gesto do sistema antigo continua valendo: um formulário, e a
        despesa já nasce com a baixa do mês, na data informada."""
        formulario = self.client.get(reverse('nova_despesa')).context['formulario']
        self.assertTrue(formulario['ja_paguei'].value(), '"já paguei" vem marcado')
        self.client.post(reverse('nova_despesa'), self.payload())
        baixa = BaixaDeDespesa.objetos.do(self.ana).get()
        self.assertEqual((baixa.mes, baixa.pago_em, baixa.valor),
                         (self.hoje.replace(day=1), self.hoje, Decimal('1200.00')))

    def test_o_comprovante_fica_na_baixa(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.post(reverse('nova_despesa'), self.payload(
            comprovante=SimpleUploadedFile('recibo.pdf', b'%PDF-1.4 teste')))
        self.assertIn('recibo', BaixaDeDespesa.objetos.do(self.ana).get().comprovante.name)

    def test_sem_ja_paguei_entra_como_conta_a_pagar(self):
        self.client.post(reverse('nova_despesa'), self.payload(ja_paguei=''))
        self.assertEqual(Despesa.objetos.do(self.ana).count(), 1)
        self.assertFalse(BaixaDeDespesa.objetos.do(self.ana).exists())
        contexto = self.client.get(reverse('despesas')).context
        self.assertEqual(contexto['total_aberto'], Decimal('1200.00'))
        self.assertEqual(contexto['total_quitado'], Decimal('0.00'))

    def test_ja_paguei_com_data_futura_e_recusado(self):
        resposta = self.client.post(reverse('nova_despesa'), self.payload(
            vencimento=(self.hoje + timedelta(days=5)).isoformat()))
        self.assertIn('ja_paguei', resposta.context['formulario'].errors)
        self.assertEqual(Despesa.objetos.do(self.ana).count(), 0)

    def test_valor_zero_e_recusado(self):
        resposta = self.client.post(reverse('nova_despesa'), self.payload(valor='0'))
        self.assertIn('valor', resposta.context['formulario'].errors)
        self.assertEqual(Despesa.objetos.do(self.ana).count(), 0)

    def test_categoria_repetida_nao_duplica(self):
        self.client.post(reverse('nova_despesa'), self.payload())
        self.client.post(reverse('nova_despesa'), self.payload(descricao='Outro mês'))
        from financeiro.models import CategoriaDespesa
        self.assertEqual(CategoriaDespesa.objetos.do(self.ana).count(), 1)

    def test_relatorio_separa_dedutivel(self):
        self.client.post(reverse('nova_despesa'), self.payload())
        self.client.post(reverse('nova_despesa'),
                         self.payload(categoria_nome='Almoço', dedutivel='',
                                      valor='300,00', descricao='Almoço'))
        contexto = self.client.get(reverse('despesas')).context
        self.assertEqual(contexto['total_quitado'], Decimal('1500.00'))
        self.assertEqual(contexto['dedutiveis'], Decimal('1200.00'))

    def test_despesa_paga_entra_no_resultado_do_mes(self):
        self.conta()
        self.client.post(reverse('nova_despesa'), self.payload())
        resumo = self.client.get(reverse('financeiro')).context['resumo']
        self.assertEqual(resumo['despesas'], Decimal('1200.00'))
        self.assertEqual(resumo['resultado'], Decimal('-1200.00'))

    def test_despesa_a_pagar_nao_entra_no_resultado(self):
        """Regime de caixa: o que ainda não saiu não é gasto."""
        self.client.post(reverse('nova_despesa'), self.payload(ja_paguei=''))
        resumo = self.client.get(reverse('financeiro')).context['resumo']
        self.assertEqual(resumo['despesas'], Decimal('0.00'))

    def test_editar_muda_a_regra_e_nao_pede_pagamento(self):
        self.client.post(reverse('nova_despesa'), self.payload())
        despesa = Despesa.objetos.do(self.ana).get()
        url = reverse('editar_despesa', args=[despesa.pk])
        self.assertNotIn('ja_paguei', self.client.get(url).context['formulario'].fields)
        self.client.post(url, self.payload(descricao='Sala 403', valor='1.300,00'))
        despesa.refresh_from_db()
        self.assertEqual((despesa.descricao, despesa.valor), ('Sala 403', Decimal('1300.00')))
        self.assertEqual(BaixaDeDespesa.objetos.do(self.ana).get().valor, Decimal('1200.00'),
                         'o que já saiu do caixa não muda com o reajuste')

    def test_remover_a_que_nao_foi_paga(self):
        self.client.post(reverse('nova_despesa'), self.payload(ja_paguei=''))
        d = Despesa.objetos.do(self.ana).get()
        self.client.post(reverse('remover_despesa', args=[d.pk]))
        self.assertEqual(Despesa.objetos.do(self.ana).count(), 0)

    def test_a_que_tem_baixa_nao_se_apaga(self):
        self.client.post(reverse('nova_despesa'), self.payload())
        d = Despesa.objetos.do(self.ana).get()
        resposta = self.client.post(reverse('remover_despesa', args=[d.pk]), follow=True)
        self.assertEqual(Despesa.objetos.do(self.ana).count(), 1)
        self.assertContains(resposta, 'histórico financeiro não se apaga')


class PontuarPelaTela(Base):
    def test_pontuar_gera_conta(self):
        s = Sessao.todos.create(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            inicio=aware(self.hoje), duracao_min=50, valor=Decimal('200.00'))
        self.client.post(reverse('pontuar', args=[s.pk]), {'status': 'realizada'})
        s.refresh_from_db()
        self.assertEqual(s.status, 'realizada')
        self.assertIsNotNone(s.conta)

    def test_status_invalido_nao_muda_nada(self):
        s = Sessao.todos.create(
            psicologo=self.ana, caso=self.paciente.caso_individual,
            inicio=aware(self.hoje), duracao_min=50, valor=Decimal('200.00'))
        self.client.post(reverse('pontuar', args=[s.pk]), {'status': 'inventado'})
        s.refresh_from_db()
        self.assertEqual(s.status, 'agendada')


class FichaDoPaciente(Base):
    def test_abre(self):
        self.assertEqual(
            self.client.get(reverse('ficha_paciente', args=[self.paciente.pk])).status_code, 200)

    def test_indicadores(self):
        self.conta()
        contexto = self.client.get(
            reverse('ficha_paciente', args=[self.paciente.pk])).context
        self.assertEqual(contexto['contagem']['realizadas'], 1)
        self.assertEqual(contexto['saldo_devedor'], Decimal('200.00'))

    def test_historico_pagina(self):
        for i in range(3):
            Sessao.todos.create(
                psicologo=self.ana, caso=self.paciente.caso_individual,
                inicio=aware(self.hoje - timedelta(days=i)), duracao_min=50,
                valor=Decimal('200.00'))
        pagina = self.client.get(
            reverse('historico_paciente', args=[self.paciente.pk])).context['pagina']
        self.assertEqual(pagina.paginator.count, 3)

    def test_ficha_de_outro_da_404(self):
        dele = Paciente.todos.create(psicologo=self.bruno, nome_completo='Dele')
        self.assertEqual(
            self.client.get(reverse('ficha_paciente', args=[dele.pk])).status_code, 404)


class Relatorios(Base):
    def test_abre(self):
        self.assertEqual(self.client.get(reverse('relatorios')).status_code, 200)

    def test_evolucao_tem_doze_meses(self):
        self.assertEqual(len(self.client.get(reverse('relatorios')).context['evolucao']), 12)

    def test_alturas_nao_saem_localizadas(self):
        """`height:12,5%` é CSS inválido e some sem erro."""
        self.conta()
        html = self.client.get(reverse('relatorios')).content.decode()
        import re
        for altura in re.findall(r'height:([\d.,]+)%', html):
            self.assertNotIn(',', altura, f'altura localizada: {altura}')

    def test_ocupacao_sem_horario_nao_divide_por_zero(self):
        self.assertEqual(
            self.client.get(reverse('relatorios')).context['ocupacao']['percentual'], 0)


class RecuperarSenha(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana')

    def test_pede_link(self):
        from django.core import mail
        self.client.post(reverse('password_reset'), {'email': 'ana@exemplo.com'})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('senha', mail.outbox[0].subject.lower())

    def test_email_inexistente_responde_igual(self):
        """Não pode servir para descobrir quem tem conta."""
        a = self.client.post(reverse('password_reset'), {'email': 'ana@exemplo.com'})
        b = self.client.post(reverse('password_reset'), {'email': 'ninguem@exemplo.com'})
        self.assertEqual(a.status_code, b.status_code)
        self.assertEqual(a['Location'], b['Location'])

    def test_link_invalido_avisa(self):
        resposta = self.client.get(
            reverse('password_reset_confirm', kwargs={'uidb64': 'xx', 'token': 'yy'}),
            follow=True)
        self.assertContains(resposta, 'Link inválido')
