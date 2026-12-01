"""O vínculo terapêutico: caso individual e coletivo, pagador e cobrança."""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from core.models import DonoDiferente
from pacientes.models import Caso, CondicaoDeCobranca, Paciente, Participacao
from pacientes.servicos import abrir_caso, definir_cobranca

Psicologo = get_user_model()


class Base(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'))
        self.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        self.maria = Paciente.todos.create(psicologo=self.ana, nome_completo='Maria Silva')
        self.joao = Paciente.todos.create(psicologo=self.ana, nome_completo='João Silva')
        self.dele = Paciente.todos.create(psicologo=self.bruno, nome_completo='Do Bruno')
        self.client.force_login(self.ana)


class CasoIndividual(Base):
    def test_todo_paciente_cadastrado_tem_caso_individual(self):
        caso = self.maria.caso_individual
        self.assertEqual((caso.tipo, caso.pacientes), ('individual', [self.maria]))
        self.assertEqual(Caso.objetos.do(self.ana).count(), 2)

    def test_editar_o_paciente_nao_cria_outro_caso(self):
        self.maria.observacoes = 'mudou'
        self.maria.save()
        self.assertEqual(Caso.objetos.do(self.ana).do_paciente(self.maria).count(), 1)

    def test_o_caso_individual_tem_a_cara_do_paciente(self):
        self.maria.modalidade = 'online'
        self.maria.save()
        caso = self.maria.caso_individual
        self.assertEqual(caso.rotulo, '(On) Maria Silva')
        self.assertEqual(caso.cor_avatar, self.maria.cor_avatar)
        self.assertEqual(
            caso.get_absolute_url(), reverse('ficha_paciente', args=[self.maria.pk]))

    def test_pagador_padrao_e_o_proprio_paciente(self):
        self.assertEqual(self.maria.caso_individual.pagador.nome, 'Maria Silva')


class Cobranca(Base):
    def test_cobranca_e_opcional_e_cai_no_padrao_do_consultorio(self):
        caso = self.maria.caso_individual
        self.assertEqual(caso.condicao_em().modelo, 'por_sessao')
        self.assertEqual(caso.valor_da_sessao(), Decimal('200.00'))

    def test_corrigir_no_mesmo_dia_nao_empilha_condicoes(self):
        caso = self.maria.caso_individual
        definir_cobranca(caso, valor=Decimal('250.00'))
        definir_cobranca(caso, valor=Decimal('260.00'))
        self.assertEqual(caso.condicoes.count(), 1)
        self.assertEqual(caso.valor_da_sessao(), Decimal('260.00'))

    def test_trocar_cria_condicao_nova_sem_apagar_a_anterior(self):
        caso = self.maria.caso_individual
        ontem, amanha = date.today() - timedelta(days=1), date.today() + timedelta(days=1)
        definir_cobranca(caso, valor=Decimal('250.00'))
        definir_cobranca(caso, valor=Decimal('300.00'), a_partir_de=amanha)
        self.assertEqual(caso.condicoes.count(), 2)
        self.assertEqual(caso.valor_da_sessao(date.today()), Decimal('250.00'))
        self.assertEqual(caso.valor_da_sessao(amanha), Decimal('300.00'))
        # Antes da primeira condição vale a primeira.
        self.assertEqual(caso.valor_da_sessao(ontem), Decimal('250.00'))

    def test_salvar_sem_mudar_nada_nao_grava(self):
        caso = self.maria.caso_individual
        antes = caso.condicao_em()
        self.assertEqual(definir_cobranca(caso).pk, antes.pk)

    def test_mensalidade_exige_vencimento(self):
        condicao = CondicaoDeCobranca(
            psicologo=self.ana, caso=self.maria.caso_individual,
            modelo='mensalidade', vigente_desde=date(2020, 1, 1))
        with self.assertRaises(ValidationError):
            condicao.full_clean()

    def test_valor_negativo_e_recusado(self):
        condicao = CondicaoDeCobranca(
            psicologo=self.ana, caso=self.maria.caso_individual,
            valor=Decimal('-1'), vigente_desde=date(2020, 1, 1))
        with self.assertRaises(ValidationError):
            condicao.full_clean()

    def test_vencimento_da_mensalidade_respeita_o_mes_curto(self):
        caso = self.maria.caso_individual
        definir_cobranca(caso, modelo='mensalidade', dia_vencimento=31)
        self.assertEqual(caso.vencimento_para(date(2026, 2, 1)), date(2026, 2, 28))

    def test_condicao_nao_se_liga_a_caso_de_outro(self):
        condicao = CondicaoDeCobranca(
            psicologo=self.ana, caso=self.dele.caso_individual,
            vigente_desde=date(2020, 1, 1))
        with self.assertRaises(DonoDiferente):
            condicao.save()


class CasoColetivo(Base):
    def test_a_mesma_pessoa_participa_de_dois_casos(self):
        casal = abrir_caso(self.ana, [self.maria, self.joao], tipo='casal')
        self.assertEqual(casal.pacientes, [self.maria, self.joao])
        self.assertEqual(
            Caso.objetos.do(self.ana).do_paciente(self.maria).count(), 2)

    def test_rotulo_sem_nome_junta_os_participantes(self):
        casal = abrir_caso(self.ana, [self.maria, self.joao], tipo='casal')
        self.assertEqual(casal.rotulo, 'Maria Silva e João Silva')
        self.assertEqual(casal.get_absolute_url(), reverse('ficha_caso', args=[casal.pk]))

    def test_nome_proprio_vence(self):
        familia = abrir_caso(self.ana, [self.maria, self.joao], tipo='familia',
                             nome='Família Silva')
        self.assertEqual(familia.rotulo, 'Família Silva')

    def test_paciente_nao_entra_duas_vezes_no_mesmo_caso(self):
        casal = abrir_caso(self.ana, [self.maria, self.joao], tipo='casal')
        with self.assertRaises(IntegrityError), transaction.atomic():
            Participacao.todos.create(psicologo=self.ana, caso=casal, paciente=self.maria)

    def test_nao_poe_paciente_de_outro_psicologo_no_proprio_caso(self):
        with self.assertRaises(ValidationError):
            abrir_caso(self.ana, [self.maria, self.dele], tipo='casal')
        self.assertFalse(Caso.objetos.do(self.ana).coletivos().exists())

    def test_pagador_nao_pode_ser_paciente_de_outro(self):
        with self.assertRaises(ValidationError):
            abrir_caso(self.ana, [self.maria, self.joao], tipo='casal',
                       pagador_paciente=self.dele)

    def test_participante_e_pessoa_de_fora_ao_mesmo_tempo_e_recusado(self):
        with self.assertRaises(ValidationError):
            abrir_caso(self.ana, [self.maria, self.joao], tipo='casal',
                       pagador_paciente=self.joao, pagador_nome='Avó Silva')

    def test_pagador_de_fora_precisa_de_nome(self):
        with self.assertRaises(ValidationError):
            abrir_caso(self.ana, [self.maria, self.joao], tipo='casal',
                       pagador_cpf='52998224725')

    def test_pagador_de_fora_com_nome_e_aceito(self):
        casal = abrir_caso(self.ana, [self.maria, self.joao], tipo='casal',
                           pagador_nome='Avó Silva', pagador_cpf='52998224725')
        self.assertEqual(casal.pagador.nome, 'Avó Silva')

    def test_pagador_participante(self):
        casal = abrir_caso(self.ana, [self.maria, self.joao], tipo='casal',
                           pagador_paciente=self.joao)
        self.assertEqual(casal.pagador.nome, 'João Silva')


class TelasDeCaso(Base):
    def dados(self, **extra):
        base = {
            'tipo': 'casal', 'nome': '',
            'participantes': [self.maria.pk, self.joao.pk],
            'pagador_paciente': '', 'pagador_nome': '', 'pagador_cpf': '',
            'pagador_email': '',
            'modelo_cobranca': 'por_sessao', 'valor_sessao': '320,00', 'dia_vencimento': '',
        }
        base.update(extra)
        return base

    def test_cria_o_atendimento_coletivo(self):
        resposta = self.client.post(reverse('novo_caso'), self.dados())
        casal = Caso.objetos.do(self.ana).coletivos().get()
        self.assertRedirects(resposta, reverse('ficha_caso', args=[casal.pk]))
        self.assertEqual(casal.valor_da_sessao(), Decimal('320.00'))

    def test_caso_coletivo_exige_dois_participantes(self):
        resposta = self.client.post(
            reverse('novo_caso'), self.dados(participantes=[self.maria.pk]))
        self.assertContains(resposta, 'ao menos duas pessoas')
        self.assertFalse(Caso.objetos.do(self.ana).coletivos().exists())

    def test_quem_paga_precisa_participar(self):
        outra = Paciente.todos.create(psicologo=self.ana, nome_completo='Outra Pessoa')
        resposta = self.client.post(
            reverse('novo_caso'), self.dados(pagador_paciente=outra.pk))
        self.assertContains(resposta, 'precisa ser um dos participantes')

    def test_paciente_de_outro_psicologo_nao_e_opcao(self):
        resposta = self.client.post(
            reverse('novo_caso'), self.dados(participantes=[self.maria.pk, self.dele.pk]))
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Caso.objetos.do(self.ana).coletivos().exists())

    def test_editar_troca_participantes_e_cobranca(self):
        casal = abrir_caso(self.ana, [self.maria, self.joao], tipo='casal')
        filho = Paciente.todos.create(psicologo=self.ana, nome_completo='Pedro Silva')
        self.client.post(reverse('editar_caso', args=[casal.pk]), self.dados(
            tipo='familia', nome='Família Silva',
            participantes=[self.maria.pk, filho.pk], valor_sessao='400,00'))
        casal = Caso.objetos.do(self.ana).com_participantes().get(pk=casal.pk)
        self.assertEqual((casal.tipo, casal.rotulo), ('familia', 'Família Silva'))
        self.assertEqual(casal.pacientes, [self.maria, filho])
        self.assertEqual(casal.valor_da_sessao(), Decimal('400.00'))

    def test_lista_so_mostra_os_coletivos_do_psicologo(self):
        abrir_caso(self.ana, [self.maria, self.joao], tipo='casal')
        outro = Paciente.todos.create(psicologo=self.bruno, nome_completo='Outro do Bruno')
        abrir_caso(self.bruno, [self.dele, outro], tipo='casal', nome='Casal do Bruno')
        resposta = self.client.get(reverse('casos'))
        self.assertContains(resposta, 'Maria Silva e João Silva')
        self.assertNotContains(resposta, 'Casal do Bruno')

    def test_caso_de_outro_da_404(self):
        outro = Paciente.todos.create(psicologo=self.bruno, nome_completo='Outro do Bruno')
        dele = abrir_caso(self.bruno, [self.dele, outro], tipo='casal')
        for nome in ('editar_caso', 'ficha_caso', 'encerrar_caso'):
            self.assertEqual(
                self.client.get(reverse(nome, args=[dele.pk])).status_code, 404, nome)

    def test_caso_individual_nao_tem_ficha_de_caso(self):
        """O individual é a ficha do paciente; a de caso é só para o coletivo."""
        caso = self.maria.caso_individual
        self.assertEqual(
            self.client.get(reverse('ficha_caso', args=[caso.pk])).status_code, 404)
