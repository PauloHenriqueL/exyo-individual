"""PJ-01 a PJ-04 — perfil PJ, adapter, emissão e reconciliação."""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from contas.models import RegimeFiscal
from contas.servicos import definir_regime_fiscal
from financeiro.fiscal.falso import EmissorFalso
from financeiro.models import DocumentoFiscal
from contas.servicos import PerfilFiscalIncompleto, habilitar_emissao
from financeiro.servicos_fiscais import (
    EmissaoBloqueada, cancelar, discriminacao_padrao, emitir,
    preparar_documento, reconciliar,
)
from pacientes.models import Paciente

Psicologo = get_user_model()
COMPETENCIA = date(2026, 8, 1)


def _preencher(perfil):
    perfil.cnpj = '12.345.678/0001-90'
    perfil.razao_social = 'Ana Souza Psicologia ME'
    perfil.inscricao_municipal = '123456'
    perfil.municipio = 'Belo Horizonte'
    perfil.uf = 'MG'
    perfil.codigo_servico = '041601'
    perfil.aliquota_iss = Decimal('3.00')
    perfil.save()
    return perfil


class Base(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        self.maria = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Maria Silva',
            cpf='529.982.247-25', email='maria@exemplo.com')
        self.emissor = EmissorFalso()

    def _pj_habilitada(self):
        perfil = definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 1, 1))
        _preencher(perfil)
        habilitar_emissao(perfil)
        return perfil


class HabilitacaoFiscal(Base):
    def test_pf_nao_emite(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 1, 1))
        with self.assertRaises(EmissaoBloqueada):
            preparar_documento(self.ana, self.maria.caso_individual, COMPETENCIA, Decimal('600.00'))

    def test_pj_com_cadastro_incompleto_nao_emite(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 1, 1))
        with self.assertRaises(EmissaoBloqueada):
            preparar_documento(self.ana, self.maria.caso_individual, COMPETENCIA, Decimal('600.00'))

    def test_habilitar_sem_dados_diz_o_que_falta(self):
        perfil = definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 1, 1))
        with self.assertRaises(PerfilFiscalIncompleto) as contexto:
            habilitar_emissao(perfil)
        self.assertIn('CNPJ', str(contexto.exception))

    def test_pode_emitir_so_depois_de_habilitar(self):
        perfil = _preencher(
            definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 1, 1)))
        self.assertFalse(perfil.pode_emitir)
        self.assertFalse(self.ana.pode('nfse'))

        habilitar_emissao(perfil)
        perfil.refresh_from_db()
        self.assertTrue(perfil.pode_emitir)
        self.assertTrue(self.ana.pode('nfse'))


class PrepararDocumento(Base):
    def setUp(self):
        super().setUp()
        self.perfil = self._pj_habilitada()

    def test_nasce_em_rascunho_antes_de_qualquer_rede(self):
        """F3: a linha existe antes da chamada, senão o timeout duplica."""
        documento = preparar_documento(self.ana, self.maria.caso_individual, COMPETENCIA, Decimal('600.00'))
        self.assertEqual(documento.situacao, 'rascunho')
        self.assertTrue(documento.referencia)
        self.assertEqual(documento.id_externo, '')

    def test_e_idempotente_por_paciente_e_competencia(self):
        """P28: uma nota por paciente por mês."""
        primeiro = preparar_documento(self.ana, self.maria.caso_individual, COMPETENCIA, Decimal('600.00'))
        segundo = preparar_documento(self.ana, self.maria.caso_individual, COMPETENCIA, Decimal('600.00'))
        self.assertEqual(primeiro.pk, segundo.pk)
        self.assertEqual(DocumentoFiscal.todos.count(), 1)

    def test_competencia_e_sempre_o_primeiro_dia_do_mes(self):
        documento = preparar_documento(self.ana, self.maria.caso_individual, date(2026, 8, 25), Decimal('600.00'))
        self.assertEqual(documento.competencia, date(2026, 8, 1))

    def test_usa_o_perfil_da_competencia_e_nao_o_de_hoje(self):
        """F8: nota de quando ele era PF não pode virar PJ retroativamente."""
        documento = preparar_documento(self.ana, self.maria.caso_individual, COMPETENCIA, Decimal('600.00'))
        self.assertEqual(documento.perfil_fiscal_id, self.perfil.pk)

    def test_competencia_em_que_era_pf_e_recusada(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 6, 1))
        # Antes de junho não havia perfil nenhum.
        with self.assertRaises(EmissaoBloqueada):
            preparar_documento(self.ana, self.maria.caso_individual, date(2025, 3, 1), Decimal('600.00'))

    def test_discriminacao_e_travada_sem_conteudo_clinico(self):
        """F7: texto livre acabaria com 'sessão sobre luto' na prefeitura."""
        texto = discriminacao_padrao(self.maria, COMPETENCIA)
        self.assertIn('Serviços de psicologia', texto)
        self.assertIn('08/2026', texto)


class EmitirNota(Base):
    def setUp(self):
        super().setUp()
        self.perfil = self._pj_habilitada()
        self.documento = preparar_documento(self.ana, self.maria.caso_individual, COMPETENCIA, Decimal('600.00'))

    def test_emite_e_guarda_numero_e_arquivos(self):
        emitir(self.documento, emissor=self.emissor)
        self.documento.refresh_from_db()
        self.assertEqual(self.documento.situacao, 'autorizada')
        self.assertTrue(self.documento.numero)
        self.assertTrue(self.documento.xml, 'o XML é o documento legal, guardamos o nosso')
        self.assertTrue(self.documento.pdf)

    def test_a_aliquota_vem_do_perfil_e_nao_de_constante(self):
        """F4: copiar o bloco do hamilton emitiria com ISS zero."""
        from financeiro.servicos_fiscais import _dados
        self.assertEqual(_dados(self.documento).aliquota_iss, Decimal('3.00'))

    def test_falha_de_rede_enfileira_em_vez_de_duplicar(self):
        from financeiro.fiscal import ErroFiscal

        class SemRede(EmissorFalso):
            def emitir(self, dados):
                raise ErroFiscal('timeout')

        emitir(self.documento, emissor=SemRede())
        self.documento.refresh_from_db()
        self.assertEqual(self.documento.situacao, 'enfileirado')
        self.assertIn('timeout', self.documento.ultimo_erro)
        self.assertEqual(self.documento.tentativas, 1)

    def test_emitir_duas_vezes_nao_gera_duas_notas(self):
        emitir(self.documento, emissor=self.emissor)
        emitir(self.documento, emissor=self.emissor)
        self.assertEqual(len(self.emissor.notas), 1)

    def test_nota_autorizada_nao_e_reemitida(self):
        emitir(self.documento, emissor=self.emissor)
        numero = DocumentoFiscal.todos.get(pk=self.documento.pk).numero
        self.documento.refresh_from_db()
        emitir(self.documento, emissor=self.emissor)
        self.documento.refresh_from_db()
        self.assertEqual(self.documento.numero, numero)


class Reconciliacao(Base):
    def setUp(self):
        super().setUp()
        self._pj_habilitada()
        self.emissor = EmissorFalso(autorizar_na_hora=False)
        self.documento = preparar_documento(self.ana, self.maria.caso_individual, COMPETENCIA, Decimal('600.00'))

    def test_processando_vira_autorizada_quando_o_fornecedor_conclui(self):
        emitir(self.documento, emissor=self.emissor)
        self.documento.refresh_from_db()
        self.assertEqual(self.documento.situacao, 'processando')

        self.emissor.autorizar(self.documento.id_externo)
        reconciliar(self.documento, emissor=self.emissor)
        self.documento.refresh_from_db()
        self.assertEqual(self.documento.situacao, 'autorizada')

    def test_rejeicao_registra_o_motivo(self):
        emitir(self.documento, emissor=self.emissor)
        self.documento.refresh_from_db()
        self.emissor.rejeitar(self.documento.id_externo)
        reconciliar(self.documento, emissor=self.emissor)
        self.documento.refresh_from_db()
        self.assertEqual(self.documento.situacao, 'rejeitada')

    def test_cancelamento_fora_do_sistema_e_detectado(self):
        """C8: 'emitida' não é estado final e imutável."""
        emitir(self.documento, emissor=self.emissor)
        self.documento.refresh_from_db()
        self.emissor.autorizar(self.documento.id_externo)
        reconciliar(self.documento, emissor=self.emissor)

        self.emissor.cancelar(self.documento.id_externo, 'cancelada no portal')
        self.documento.refresh_from_db()
        reconciliar(self.documento, emissor=self.emissor)
        self.documento.refresh_from_db()
        self.assertEqual(self.documento.situacao, 'cancelada')

    def test_cancelar_so_vale_para_nota_autorizada(self):
        with self.assertRaises(EmissaoBloqueada):
            cancelar(self.documento, 'erro de digitação', emissor=self.emissor)


class IsolamentoEntrePsicologos(Base):
    def test_a_nota_de_um_nao_aparece_para_o_outro(self):
        self._pj_habilitada()
        preparar_documento(self.ana, self.maria.caso_individual, COMPETENCIA, Decimal('600.00'))

        bia = Psicologo.objects.create_user(
            email='bia@exemplo.com', password='x', nome_completo='Bia Lima')
        self.assertEqual(DocumentoFiscal.objetos.do(bia).count(), 0)
        self.assertEqual(DocumentoFiscal.objetos.do(self.ana).count(), 1)


class TelaDoPerfilFiscal(Base):
    def test_pf_ve_explicacao_e_nao_formulario(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 1, 1))
        self.client.force_login(self.ana)
        resposta = self.client.get('/financeiro/fiscal/')
        self.assertContains(resposta, 'pessoa física')
        self.assertContains(resposta, 'Receita Saúde')

    def test_pj_ve_o_que_falta(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 1, 1))
        self.client.force_login(self.ana)
        resposta = self.client.get('/financeiro/fiscal/')
        self.assertContains(resposta, 'CNPJ')

    def test_aliquota_zero_e_recusada(self):
        """F4: ISS zero é o erro que copiar o hamilton produziria."""
        from financeiro.forms import FormularioDoPerfilFiscal
        perfil = definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 1, 1))
        formulario = FormularioDoPerfilFiscal({
            'cnpj': '12.345.678/0001-90', 'razao_social': 'Ana ME',
            'inscricao_municipal': '123', 'municipio': 'BH', 'uf': 'mg',
            'codigo_servico': '041601', 'aliquota_iss': '0',
        }, instance=perfil)
        self.assertFalse(formulario.is_valid())
        self.assertIn('aliquota_iss', formulario.errors)

    def test_aliquota_acima_de_cinco_e_recusada(self):
        from financeiro.forms import FormularioDoPerfilFiscal
        perfil = definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 1, 1))
        formulario = FormularioDoPerfilFiscal({
            'cnpj': '12.345.678/0001-90', 'razao_social': 'Ana ME',
            'inscricao_municipal': '123', 'municipio': 'BH', 'uf': 'MG',
            'codigo_servico': '041601', 'aliquota_iss': '7',
        }, instance=perfil)
        self.assertFalse(formulario.is_valid())
