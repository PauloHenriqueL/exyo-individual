"""A trilha de auditoria: o que entra nela, o que nunca entra e quem a lê."""

from datetime import date
from decimal import Decimal

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import ProgrammingError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda.models import Sessao
from auditoria.api import Acao, Auditado, historico_de, registrar
from auditoria.models import RegistroAuditoria, RegistroImutavel
from core.models import ModeloDoPsicologo
from core.rls import PAPEL_APLICACAO, PAPEL_WEB
from pacientes.models import Paciente, ResponsavelLegal

from .test_rls import como, consultar

Psicologo = get_user_model()

# Model com dono que **não** é dado clínico nem financeiro: preferência,
# configuração e o que só serve à operação.
FORA_DA_AUDITORIA = {
    'auditoria.registroauditoria', 'contas.horarioatendimento',
    'contas.dispensadenotificacao', 'pacientes.grupo', 'agenda.bloqueio',
    'financeiro.categoriadespesa', 'financeiro.aplicacaoderecebimento',
    # Sala de espera: quem responde é anônimo e não grava trilha. O que se
    # audita é a criação do paciente, feita depois pelo psicólogo.
    'pacientes.convitedecadastro',
    # Roteiro de anamnese: configuração do psicólogo, não dado de paciente.
    'prontuario.temadeanamnese',
    # Prova de que um lembrete já saiu: ids e o id da mensagem na Meta, nunca
    # nome, telefone ou conteúdo.
    'lembretes.lembreteenviado',
    # O estado da conta na plataforma: não é dado de paciente nem dinheiro do
    # consultório.
    'assinaturas.assinatura', 'assinaturas.cobrancadaassinatura',
}


class Base(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'))
        self.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        self.maria = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Maria Silva', cpf='52998224725')
        self.client.force_login(self.ana)

    def trilha(self, *titulares):
        return list(historico_de(self.ana, *(titulares or [self.maria]))
                    .order_by('pk').values_list('acao', 'alvo', 'campos'))


class OQueEntra(Base):
    def test_cadastrar_registra_a_criacao(self):
        self.assertEqual(self.trilha(), [('criar', 'pacientes.paciente', [])])

    def test_o_caso_individual_que_nasce_junto_tambem(self):
        acoes = self.trilha(self.maria.caso_individual)
        self.assertIn(('criar', 'pacientes.caso', []), acoes)
        self.assertIn(('criar', 'pacientes.condicaodecobranca', []), acoes)

    def test_alterar_registra_so_os_campos_que_mudaram(self):
        self.maria.email = 'maria@exemplo.com'
        self.maria.observacoes = 'Prefere manhã.'
        self.maria.save()
        self.assertEqual(self.trilha()[-1],
                         ('alterar', 'pacientes.paciente', ['email', 'observacoes']))

    def test_gravar_sem_mudar_nada_nao_registra(self):
        self.maria.save()
        self.assertEqual(len(self.trilha()), 1)

    def test_gravacao_parcial_olha_so_o_que_gravou(self):
        self.maria.email = 'nao@gravado.com'
        self.maria.status = 'espera'
        self.maria.save(update_fields=['status', 'atualizado_em'])
        self.assertEqual(self.trilha()[-1], ('alterar', 'pacientes.paciente', ['status']))

    def test_responsavel_legal_entra_no_historico_do_paciente(self):
        ResponsavelLegal.todos.create(
            psicologo=self.ana, paciente=self.maria, nome='Joana Silva')
        self.assertEqual(self.trilha()[-1], ('criar', 'pacientes.responsavellegal', []))

    def test_sessao_entra_no_historico_do_atendimento(self):
        caso = self.maria.caso_individual
        sessao = Sessao.todos.create(
            psicologo=self.ana, caso=caso, inicio=timezone.now(), valor=Decimal('200.00'))
        sessao.status = 'realizada'
        sessao.save(update_fields=['status', 'atualizado_em'])
        self.assertEqual(self.trilha(caso)[-2:], [
            ('criar', 'agenda.sessao', []), ('alterar', 'agenda.sessao', ['status'])])

    def test_excluir_registra_e_o_registro_sobrevive(self):
        responsavel = ResponsavelLegal.todos.create(
            psicologo=self.ana, paciente=self.maria, nome='Joana Silva')
        numero = responsavel.pk
        responsavel.delete()
        ultimo = historico_de(self.ana, self.maria).order_by('pk').last()
        self.assertEqual((ultimo.acao, ultimo.alvo_id), ('excluir', numero))

    def test_ver_e_exportar_sao_registrados_por_quem_mostra(self):
        registrar(Acao.VER, self.maria)
        registrar(Acao.EXPORTAR, self.maria)
        self.assertEqual([a for a, _, _ in self.trilha()[-2:]], ['ver', 'exportar'])


class OQueNuncaEntra(Base):
    def test_nenhum_valor_nem_nome_vai_para_a_trilha(self):
        self.maria.email = 'segredo@exemplo.com'
        self.maria.save()
        linhas = consultar('SELECT row_to_json(r)::text FROM registro_auditoria r')
        tudo = ' '.join(linha[0] for linha in linhas)
        for proibido in ('Maria', 'Silva', '52998224725', 'segredo@exemplo.com'):
            self.assertNotIn(proibido, tudo)


class NaoMuda(Base):
    def test_o_model_recusa_regravar_e_apagar(self):
        registro = RegistroAuditoria.todos.first()
        registro.acao = 'ver'
        with self.assertRaises(RegistroImutavel):
            registro.save()
        with self.assertRaises(RegistroImutavel):
            registro.delete()

    def test_nem_a_requisicao_autenticada_altera_ou_apaga_o_passado(self):
        for sql in ("UPDATE registro_auditoria SET acao = 'ver'",
                    'DELETE FROM registro_auditoria'):
            with self.subTest(sql=sql):
                with self.assertRaises(ProgrammingError), como(PAPEL_APLICACAO, self.ana):
                    consultar(sql)

    def test_a_requisicao_autenticada_acrescenta(self):
        with como(PAPEL_APLICACAO, self.ana):
            registrar(Acao.VER, self.maria)
            self.assertGreater(consultar('SELECT count(*) FROM registro_auditoria')[0][0], 0)


class Isolamento(Base):
    def setUp(self):
        super().setUp()
        self.dele = Paciente.todos.create(psicologo=self.bruno, nome_completo='Do Bruno')

    def test_um_psicologo_nao_ve_a_trilha_do_outro(self):
        self.assertFalse(historico_de(self.ana, self.dele).exists())
        self.assertTrue(historico_de(self.bruno, self.dele).exists())

    def test_sql_cru_so_devolve_a_propria_trilha(self):
        with como(PAPEL_APLICACAO, self.ana):
            donos = consultar('SELECT DISTINCT psicologo_id FROM registro_auditoria')
        self.assertEqual(donos, [(self.ana.pk,)])

    def test_papel_anonimo_nao_le_a_trilha(self):
        with self.assertRaises(ProgrammingError), como(PAPEL_WEB):
            consultar('SELECT count(*) FROM registro_auditoria')


class Cobertura(TestCase):
    def test_todo_model_clinico_ou_financeiro_e_auditado(self):
        """Model novo com dono precisa ser `Auditado` — ou entrar, com motivo,
        em `FORA_DA_AUDITORIA`."""
        sem_auditoria = [
            m._meta.label_lower for m in apps.get_models()
            if issubclass(m, ModeloDoPsicologo) and not issubclass(m, Auditado)
            and m._meta.label_lower not in FORA_DA_AUDITORIA
        ]
        self.assertEqual(sem_auditoria, [])


class Telas(Base):
    def test_historico_exige_login(self):
        self.client.logout()
        resposta = self.client.get(reverse('acessos_paciente', args=[self.maria.pk]))
        self.assertEqual(resposta.status_code, 302)

    def test_abrir_a_ficha_e_o_formulario_registra_visualizacao(self):
        self.client.get(reverse('ficha_paciente', args=[self.maria.pk]))
        self.client.get(reverse('editar_paciente', args=[self.maria.pk]))
        self.assertEqual([a for a, _, _ in self.trilha()[-2:]], ['ver', 'ver'])

    def test_o_historico_mostra_o_campo_alterado_sem_o_valor(self):
        self.maria.email = 'nova@exemplo.com'
        self.maria.save()
        resposta = self.client.get(reverse('acessos_paciente', args=[self.maria.pk]))
        self.assertContains(resposta, 'Alterou')
        self.assertContains(resposta, 'e-mail')
        self.assertNotContains(resposta, 'nova@exemplo.com')

    def test_baixar_o_prontuario_registra_exportacao(self):
        from prontuario import servicos as prontuario
        registro = prontuario.criar_registro(self.ana, self.maria, date.today())
        self.client.get(reverse('baixar_documento', args=[registro.pk, 'evolucao', 'pdf']))
        self.assertEqual(self.trilha()[-1][:2], ('exportar', 'prontuario.registrodesessao'))

    def test_outro_psicologo_nao_ve_o_historico_nem_deixa_rastro(self):
        self.client.force_login(self.bruno)
        antes = RegistroAuditoria.todos.count()
        for nome in ('acessos_paciente', 'ficha_paciente'):
            self.assertEqual(
                self.client.get(reverse(nome, args=[self.maria.pk])).status_code, 404)
        self.assertEqual(RegistroAuditoria.todos.count(), antes)
