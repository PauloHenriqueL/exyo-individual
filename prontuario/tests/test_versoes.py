"""Versões do prontuário: assinar congela, corrigir reabre, e nada se perde.

- `CicloDeVida` — rascunho se edita; assinar grava versão; corrigir e assinar
  de novo grava a seguinte, no mesmo registro.
- `NoBanco` — o gatilho recusa alterar e apagar versão, até para o dono do banco.
- `Telas` — o fluxo pela tela e o histórico de versões.
"""

import json
from datetime import date

from django.core.exceptions import ValidationError
from django.db import DatabaseError, connection, transaction
from django.urls import reverse

from auditoria.models import RegistroAuditoria
from prontuario import ia, servicos
from prontuario.models import (
    Origem, RegistroCongelado, RegistroDeSessao, VersaoProntuario,
)

from .test_prontuario import Base


class ComRegistro(Base):
    def setUp(self):
        self.registro = servicos.criar_registro(
            self.ana, self.paciente_ana, date.today())

    def assinar(self, evolucao, notas=''):
        servicos.salvar_revisao(self.registro, evolucao, notas)
        return servicos.assinar(self.registro)

    def versoes(self):
        return [(v.numero, v.evolucao) for v in self.registro.versoes.all()]


class CicloDeVida(ComRegistro):
    def test_rascunho_se_edita_sem_criar_versao(self):
        servicos.salvar_revisao(self.registro, 'Primeiro.', '')
        servicos.salvar_revisao(self.registro, 'Segundo.', '')
        self.assertEqual(self.versoes(), [])
        self.assertEqual(self.registro.evolucao, 'Segundo.')

    def test_assinar_grava_a_versao_congelada(self):
        versao = self.assinar('Evolução da sessão.', 'Hipótese para a supervisão.')
        self.assertEqual(
            (versao.numero, versao.evolucao, versao.notas_privativas, versao.origem,
             versao.modelo_usado),
            (1, 'Evolução da sessão.', 'Hipótese para a supervisão.', Origem.MAO, ''))
        self.assertTrue(self.registro.assinado)
        self.assertEqual(versao.assinada_em, self.registro.assinado_em)

    def test_evolucao_vazia_nao_se_assina(self):
        with self.assertRaises(ValidationError):
            self.assinar('   ')
        self.assertEqual(self.versoes(), [])
        self.assertFalse(self.registro.assinado)

    def test_corrigir_reabre_o_rascunho_e_a_proxima_assinatura_grava_a_seguinte(self):
        """A decisão aprovada: correção é versão nova do mesmo registro, e não
        registro novo — a numeração das sessões não duplica."""
        self.assinar('Primeira.')
        servicos.corrigir(self.registro)
        self.assertEqual(
            (self.registro.estado, self.registro.assinado_em, self.registro.evolucao),
            (RegistroDeSessao.RASCUNHO, None, 'Primeira.'))
        # Enquanto a correção não é assinada, a versão 1 continua valendo.
        self.assertEqual(self.registro.versao_vigente.evolucao, 'Primeira.')

        self.assinar('Editada.')
        self.assertEqual(self.versoes(), [(1, 'Primeira.'), (2, 'Editada.')])
        self.assertEqual(self.registro.versao_vigente.numero, 2)
        self.assertEqual(
            list(RegistroDeSessao.objetos.do(self.ana).values_list('numero_sessao', flat=True)),
            [1])

    def test_descartar_a_correcao_volta_ao_que_a_versao_diz(self):
        self.assinar('Assinada.', 'Notas assinadas.')
        servicos.corrigir(self.registro)
        servicos.salvar_revisao(self.registro, 'Correção pela metade.', '')
        servicos.descartar_correcao(self.registro)
        self.registro.refresh_from_db()
        self.assertEqual(
            (self.registro.evolucao, self.registro.notas_privativas, self.registro.assinado),
            ('Assinada.', 'Notas assinadas.', True))
        self.assertEqual(self.versoes(), [(1, 'Assinada.')])

    def test_versao_nao_se_altera_nem_se_apaga(self):
        versao = self.assinar('Registro.')
        versao.evolucao = 'Adulterado.'
        with self.assertRaises(RegistroCongelado):
            versao.save()
        with self.assertRaises(RegistroCongelado):
            versao.delete()

    def test_a_versao_guarda_que_o_texto_veio_da_ia(self):
        servicos.sintetizar(self.registro)
        # Editar o que a IA propôs não apaga a marca: editar não é escrever do zero.
        versao = self.assinar('Texto da IA, revisto pelo psicólogo.')
        self.assertEqual((versao.origem, versao.modelo_usado),
                         (Origem.IA, ia.ClienteFalso.MODELO))

    def test_auditoria_registra_sem_guardar_o_texto(self):
        self.assinar('Conteúdo sigiloso da sessão.')
        trilha = RegistroAuditoria.todos.filter(
            titular='pacientes.paciente', titular_id=self.paciente_ana.pk,
            alvo='prontuario.versaoprontuario')
        self.assertEqual([r.acao for r in trilha], ['criar'])
        self.assertNotIn('sigiloso', json.dumps(list(
            RegistroAuditoria.todos.values_list('campos', flat=True))))


class NoBanco(ComRegistro):
    def test_gatilho_recusa_alterar_e_apagar_ate_para_o_dono_do_banco(self):
        """A suíte conecta como dono, que ignora o RLS mas não o gatilho: nem
        uma migration mal escrita reescreve o prontuário."""
        self.assinar('Registro original.')
        for sql in ("UPDATE versao_prontuario SET evolucao = 'adulterado'",
                    'DELETE FROM versao_prontuario'):
            with self.subTest(sql=sql):
                with self.assertRaises(DatabaseError), transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute(sql)
        self.assertEqual(self.versoes(), [(1, 'Registro original.')])


class Telas(ComRegistro):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ana)
        self.url = reverse('editar_registro', args=[self.registro.id])

    def test_assinar_pela_tela_grava_a_versao(self):
        self.client.post(self.url, {
            'acao': 'assinar', 'evolucao': 'Evolução final.', 'notas_privativas': 'Notas.'})
        versao = VersaoProntuario.objetos.do(self.ana).get()
        self.assertEqual((versao.evolucao, versao.notas_privativas), ('Evolução final.', 'Notas.'))
        tela = self.client.get(self.url)
        self.assertContains(tela, 'Corrigir')
        self.assertContains(tela, 'Versão 1')

    def test_assinar_sem_evolucao_avisa_e_nao_assina(self):
        resposta = self.client.post(self.url, {'acao': 'assinar', 'evolucao': ''}, follow=True)
        self.assertContains(resposta, 'Escreva a evolução antes de assinar.')
        self.assertEqual(self.versoes(), [])

    def test_corrigir_e_assinar_de_novo_mostra_as_duas_versoes(self):
        self.client.post(self.url, {'acao': 'assinar', 'evolucao': 'Redação original.'})
        self.client.post(self.url, {'acao': 'corrigir'})
        em_correcao = self.client.get(self.url)
        self.assertContains(em_correcao, 'Correção em andamento')
        self.assertContains(em_correcao, 'Descartar correção')

        self.client.post(self.url, {'acao': 'assinar', 'evolucao': 'Redação corrigida.'})
        self.assertEqual(self.versoes(), [(1, 'Redação original.'), (2, 'Redação corrigida.')])
        tela = self.client.get(self.url)
        for trecho in ('Histórico', 'Versão 1', 'Versão 2', 'Redação original.',
                       'Redação corrigida.', 'vigente'):
            self.assertContains(tela, trecho)

    def test_descartar_correcao_pela_tela(self):
        self.client.post(self.url, {'acao': 'assinar', 'evolucao': 'Assinada.'})
        self.client.post(self.url, {'acao': 'corrigir'})
        self.client.post(self.url, {'acao': 'salvar_revisao', 'evolucao': 'Pela metade.'})
        self.client.post(self.url, {'acao': 'descartar_correcao'})
        self.registro.refresh_from_db()
        self.assertEqual((self.registro.evolucao, self.registro.assinado), ('Assinada.', True))

    def test_descartar_sem_versao_assinada_nao_faz_nada(self):
        self.client.post(self.url, {'acao': 'salvar_revisao', 'evolucao': 'Rascunho.'})
        self.client.post(self.url, {'acao': 'descartar_correcao'})
        self.registro.refresh_from_db()
        self.assertEqual((self.registro.evolucao, self.registro.assinado), ('Rascunho.', False))

    def test_outro_psicologo_nao_corrige(self):
        self.assinar('Da Ana.')
        self.client.force_login(self.bia)
        self.assertEqual(self.client.post(self.url, {'acao': 'corrigir'}).status_code, 404)
        self.registro.refresh_from_db()
        self.assertTrue(self.registro.assinado)
