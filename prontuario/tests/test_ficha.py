"""A ficha clínica: demanda, objetivos e encerramento, que só se acrescentam."""

import json
from datetime import date

from django.db import DatabaseError, connection, transaction
from django.urls import reverse

from auditoria.models import RegistroAuditoria
from core.models import DonoDiferente
from prontuario import servicos
from prontuario.models import FichaClinica, RegistroCongelado

from .test_prontuario import Base


def salvar(psicologo, paciente, demanda='', objetivos='', encerramento=''):
    return servicos.salvar_ficha(
        psicologo, paciente, demanda_inicial=demanda, objetivos=objetivos,
        encerramento=encerramento)


class Ficha(Base):
    def fichas(self):
        return FichaClinica.objetos.do(self.ana).filter(paciente=self.paciente_ana)

    def test_grava_e_a_que_vale_e_a_mais_recente(self):
        self.assertIsNone(servicos.ficha_vigente(self.ana, self.paciente_ana))
        self.assertTrue(salvar(self.ana, self.paciente_ana, 'Demanda.', 'Objetivos.'))
        ficha = servicos.ficha_vigente(self.ana, self.paciente_ana)
        self.assertEqual((ficha.demanda_inicial, ficha.objetivos, ficha.encerramento),
                         ('Demanda.', 'Objetivos.', ''))

    def test_editar_guarda_a_redacao_anterior(self):
        salvar(self.ana, self.paciente_ana, 'Primeira.')
        salvar(self.ana, self.paciente_ana, 'Segunda.', encerramento='Alta em comum acordo.')
        self.assertEqual([f.demanda_inicial for f in self.fichas()], ['Segunda.', 'Primeira.'])
        self.assertEqual(servicos.ficha_vigente(self.ana, self.paciente_ana).encerramento,
                         'Alta em comum acordo.')

    def test_salvar_sem_mudar_nao_grava_nada(self):
        salvar(self.ana, self.paciente_ana, 'Demanda.')
        self.assertFalse(salvar(self.ana, self.paciente_ana, ' Demanda. '))
        self.assertEqual(self.fichas().count(), 1)

    def test_ficha_em_branco_nao_vira_linha(self):
        self.assertFalse(salvar(self.ana, self.paciente_ana, '  '))
        self.assertFalse(self.fichas().exists())

    def test_ficha_nao_se_altera_nem_se_apaga(self):
        salvar(self.ana, self.paciente_ana, 'Demanda.')
        ficha = servicos.ficha_vigente(self.ana, self.paciente_ana)
        ficha.demanda_inicial = 'Adulterada.'
        with self.assertRaises(RegistroCongelado):
            ficha.save()
        with self.assertRaises(RegistroCongelado):
            ficha.delete()

    def test_gatilho_recusa_alterar_e_apagar_ate_para_o_dono_do_banco(self):
        salvar(self.ana, self.paciente_ana, 'Demanda original.')
        for sql in ("UPDATE ficha_clinica SET demanda_inicial = 'adulterada'",
                    'DELETE FROM ficha_clinica'):
            with self.subTest(sql=sql):
                with self.assertRaises(DatabaseError), transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute(sql)
        self.assertEqual(self.fichas().get().demanda_inicial, 'Demanda original.')

    def test_o_contato_de_emergencia_saiu_da_ficha(self):
        """Agora é `pacientes.ContatoDeEmergencia`, com nome e telefone."""
        self.assertNotIn('contato_emergencia',
                         {campo.name for campo in FichaClinica._meta.get_fields()})

    def test_nao_ve_nem_escreve_a_ficha_de_outro_psicologo(self):
        salvar(self.bia, self.paciente_bia, 'Da Bia.')
        self.assertIsNone(servicos.ficha_vigente(self.ana, self.paciente_bia))
        with self.assertRaises(DonoDiferente):
            salvar(self.ana, self.paciente_bia, 'Intrusão.')

    def test_auditoria_registra_sem_guardar_o_texto(self):
        salvar(self.ana, self.paciente_ana, 'Conteúdo sigiloso da demanda.')
        trilha = RegistroAuditoria.todos.filter(
            titular='pacientes.paciente', titular_id=self.paciente_ana.pk,
            alvo='prontuario.fichaclinica')
        self.assertEqual([r.acao for r in trilha], ['criar'])
        self.assertNotIn('sigiloso', json.dumps([r.campos for r in trilha]))

    def test_a_sintese_le_a_ficha_que_vale(self):
        salvar(self.ana, self.paciente_ana, 'Demanda antiga.')
        salvar(self.ana, self.paciente_ana, 'Demanda revista.', 'Objetivo atual.')
        registro = servicos.criar_registro(self.ana, self.paciente_ana, date.today())
        contexto = servicos._contexto_da_sintese(registro)
        self.assertEqual((contexto['demanda_inicial'], contexto['objetivos']),
                         ('Demanda revista.', 'Objetivo atual.'))


class Tela(Base):
    def setUp(self):
        self.client.force_login(self.ana)
        self.url = reverse('ficha_clinica', args=[self.paciente_ana.pk])

    def test_exige_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_salva_e_volta_preenchida(self):
        resposta = self.client.post(self.url, {
            'demanda_inicial': 'Ansiedade no trabalho.', 'objetivos': 'Manejo da ansiedade.',
            'encerramento': ''}, follow=True)
        self.assertContains(resposta, 'Ficha clínica salva.')
        self.assertContains(resposta, 'Ansiedade no trabalho.')
        self.assertNotContains(resposta, 'Histórico')

    def test_a_redacao_anterior_aparece_no_historico(self):
        salvar(self.ana, self.paciente_ana, 'Redação antiga.')
        self.client.post(self.url, {'demanda_inicial': 'Redação nova.',
                                    'objetivos': '', 'encerramento': ''})
        tela = self.client.get(self.url)
        self.assertContains(tela, 'Histórico')
        self.assertContains(tela, 'Redação antiga.')
        self.assertContains(tela, 'Redação nova.')

    def test_salvar_sem_mudar_avisa_e_nao_grava(self):
        salvar(self.ana, self.paciente_ana, 'Demanda.')
        resposta = self.client.post(self.url, {
            'demanda_inicial': 'Demanda.', 'objetivos': '', 'encerramento': ''}, follow=True)
        self.assertContains(resposta, 'Nada mudou')
        self.assertEqual(FichaClinica.objetos.do(self.ana).count(), 1)

    def test_abrir_registra_visualizacao(self):
        salvar(self.ana, self.paciente_ana, 'Demanda.')
        self.client.get(self.url)
        self.assertTrue(RegistroAuditoria.todos.filter(
            acao='ver', alvo='prontuario.fichaclinica',
            titular_id=self.paciente_ana.pk).exists())

    def test_a_aba_do_paciente_leva_a_ficha_clinica_e_a_anamnese(self):
        tela = self.client.get(reverse('ficha_paciente', args=[self.paciente_ana.pk]))
        self.assertContains(tela, self.url)
        self.assertContains(tela, reverse('anamnese_paciente', args=[self.paciente_ana.pk]))
