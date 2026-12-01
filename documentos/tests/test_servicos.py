"""Documentos clínicos por dentro: catálogo, sugestões, rascunho, emissão e as travas.

- `Catalogo` — as cinco modalidades da Res. 06/2019 e os três termos de apoio.
- `Sugestoes` — o sistema propõe só identificação e assinatura; nada clínico.
- `CicloDeVida` — rascunho aceita campo em branco; emitir exige e congela; duplicar reabre.
- `Composicao` e `Gabarito` — dos campos ao texto que se lê, imprime e exporta.
- `Protecao`, `Isolamento` e `NoBanco` — PROTECT, auditoria sem conteúdo, RLS e gatilho.
"""

import json
import re
from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import DatabaseError, ProgrammingError, transaction
from django.db.models import ProtectedError
from django.test import SimpleTestCase, TestCase

from auditoria.api import historico_de
from core.datas import hoje
from core.models import DonoDiferente
from core.rls import PAPEL_APLICACAO, PAPEL_WEB
from documentos import modelos, servicos
from documentos.models import Documento, DocumentoEmitido
from pacientes.models import Paciente
from testes_integrados.test_rls import como, consultar

Psicologo = get_user_model()

DECLARACAO_COMPLETA = {
    'finalidade': 'apresentação à empresa Indústria de Alimentos S.A.',
    'atendido': 'Marcos Vieira', 'cpf': '529.982.247-25',
    'informacao': 'compareceu a atendimento psicológico em 30 de maio de 2025, das 16h às 17h.',
    'local': 'Belo Horizonte', 'data': '2025-05-31',
    'psicologo_nome': 'Ana Ribeiro', 'psicologo_crp': 'CRP 04/71717',
}


def texto_de(folha) -> str:
    return dict(folha.blocos)['']


class Catalogo(SimpleTestCase):
    def test_as_cinco_modalidades_e_os_tres_termos(self):
        self.assertEqual([m.codigo for m in modelos.CATALOGO if m.grupo == 'documento'],
                         ['declaracao', 'atestado', 'relatorio', 'laudo', 'parecer'])
        self.assertEqual(len([m for m in modelos.CATALOGO if m.grupo == 'apoio']), 3)

    def test_todo_campo_explica_o_que_se_espera_dele(self):
        for modelo in modelos.CATALOGO:
            for campo in modelo.campos:
                with self.subTest(modelo=modelo.codigo, campo=campo.nome):
                    self.assertGreater(len(campo.ajuda), 15)
            self.assertTrue(modelo.orientacoes and modelo.prerequisito and modelo.norma)

    def test_a_estrutura_de_cada_modalidade_e_a_da_resolucao(self):
        """Relatório tem cinco itens; laudo, seis, com referências; parecer não tem procedimento."""
        titulos = {m.codigo: [s.titulo for s in m.secoes if s.titulo != 'Encerramento']
                   for m in modelos.CATALOGO}
        self.assertEqual(titulos['relatorio'], [
            'Identificação', 'Descrição da demanda', 'Procedimento', 'Análise', 'Conclusão'])
        self.assertEqual(titulos['laudo'], titulos['relatorio'] + ['Referências'])
        self.assertEqual(titulos['parecer'], [
            'Identificação', 'Descrição da demanda', 'Análise', 'Conclusão', 'Referências'])

    def test_validade_so_em_atestado_relatorio_e_laudo(self):
        """Art. 17: o prazo de validade do conteúdo se aplica a esses três, e a nenhum outro."""
        com_validade = {m.codigo for m in modelos.CATALOGO
                        if any(c.nome == 'validade' for c in m.campos)}
        self.assertEqual(com_validade, {'atestado', 'relatorio', 'laudo'})

    def test_parecer_pede_titulacao_e_referencias(self):
        obrigatorios = {campo.nome for campo in modelos.PARECER.obrigatorios}
        self.assertTrue({'titulacao', 'referencias'} <= obrigatorios)

    def test_nenhuma_sugestao_vem_de_dado_clinico(self):
        """A origem de um campo é identificação do paciente, o perfil ou a data de hoje — e só."""
        for modelo in modelos.CATALOGO:
            for campo in modelo.campos:
                if campo.origem:
                    with self.subTest(modelo=modelo.codigo, campo=campo.nome):
                        self.assertRegex(
                            campo.origem,
                            r'^(hoje|psicologo\.\w+|paciente\.(nome|cpf|data_nascimento|identificacao))$')

    def test_nenhum_campo_se_chama_paciente(self):
        """O formulário reserva esse nome para o seletor de paciente."""
        for modelo in modelos.CATALOGO:
            self.assertNotIn('paciente', [campo.nome for campo in modelo.campos])


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Ribeiro',
            crp='04/71717', cidade='Belo Horizonte')
        cls.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        cls.marcos = Paciente.todos.create(
            psicologo=cls.ana, nome_completo='Marcos Vieira', cpf='52998224725',
            data_nascimento=date(1988, 4, 12))
        cls.carla = Paciente.todos.create(psicologo=cls.bruno, nome_completo='Carla Dias')

    def rascunho(self, dados=None, paciente=None, psicologo=None):
        return servicos.salvar_rascunho(
            psicologo or self.ana, modelos.DECLARACAO, dados or DECLARACAO_COMPLETA,
            paciente=paciente)


class Sugestoes(Base):
    def test_em_branco_so_vem_a_assinatura_e_a_data(self):
        self.assertEqual(servicos.sugestoes(modelos.DECLARACAO, self.ana), {
            'local': 'Belo Horizonte', 'data': hoje().isoformat(),
            'psicologo_nome': 'Ana Ribeiro', 'psicologo_crp': 'CRP 04/71717'})

    def test_escolher_o_paciente_traz_so_a_identificacao(self):
        sugerido = servicos.sugestoes(modelos.DECLARACAO, self.ana, self.marcos)
        self.assertEqual((sugerido['atendido'], sugerido['cpf']),
                         ('Marcos Vieira', '529.982.247-25'))
        self.assertNotIn('informacao', sugerido)   # o que se declara é sempre de quem assina
        self.assertNotIn('finalidade', sugerido)

    def test_relatorio_nao_recebe_nada_clinico(self):
        sugerido = servicos.sugestoes(modelos.RELATORIO, self.ana, self.marcos)
        for campo in ['demanda', 'procedimento', 'analise', 'conclusao', 'validade']:
            self.assertNotIn(campo, sugerido)
        self.assertIn('12/04/1988', sugerido['outras_informacoes'])
        self.assertEqual(sugerido['autor'], 'Ana Ribeiro — CRP 04/71717')

    def test_perfil_sem_crp_nem_cidade_nao_sugere_pela_metade(self):
        sugerido = servicos.sugestoes(modelos.DECLARACAO, self.bruno)
        self.assertEqual(set(sugerido), {'data', 'psicologo_nome'})


class CicloDeVida(Base):
    def test_rascunho_aceita_pela_metade_e_se_regrava(self):
        documento = self.rascunho({'atendido': '  Marcos  ', 'cpf': ''}, paciente=self.marcos)
        servicos.salvar_rascunho(self.ana, modelos.DECLARACAO, {'atendido': 'Marcos Vieira'},
                                 paciente=self.marcos, documento=documento)
        self.assertEqual(Documento.objetos.do(self.ana).count(), 1)
        self.assertEqual((documento.dados, documento.rascunho),
                         ({'atendido': 'Marcos Vieira'}, True))

    def test_so_entram_os_campos_do_modelo(self):
        documento = self.rascunho({'atendido': 'Marcos', 'sintomas': 'não é campo da declaração'})
        self.assertEqual(documento.dados, {'atendido': 'Marcos'})

    def test_emitir_exige_os_campos_obrigatorios_e_diz_quais(self):
        documento = self.rascunho({'atendido': 'Marcos Vieira'})
        with self.assertRaises(ValidationError) as erro:
            servicos.emitir(documento)
        self.assertIn('Finalidade', erro.exception.messages[0])
        self.assertIn('O que se declara', erro.exception.messages[0])
        documento.refresh_from_db()
        self.assertTrue(documento.rascunho)

    def test_emitir_nao_exige_o_que_e_opcional(self):
        documento = servicos.emitir(self.rascunho({**DECLARACAO_COMPLETA, 'cpf': ''}))
        self.assertFalse(documento.rascunho)

    def test_emitido_nao_se_altera_nem_se_apaga(self):
        documento = servicos.emitir(self.rascunho(paciente=self.marcos))
        emitido_em = documento.emitido_em
        with self.assertRaises(DocumentoEmitido):
            servicos.emitir(documento)
        with self.assertRaises(DocumentoEmitido):
            servicos.salvar_rascunho(self.ana, modelos.DECLARACAO, {'atendido': 'Outro'},
                                     documento=documento)
        with self.assertRaises(DocumentoEmitido):
            documento.delete()
        documento.refresh_from_db()
        self.assertEqual((documento.dados, documento.emitido_em),
                         (DECLARACAO_COMPLETA, emitido_em))

    def test_duplicar_abre_rascunho_novo_e_o_original_fica(self):
        original = servicos.emitir(self.rascunho(paciente=self.marcos))
        copia = servicos.duplicar(original)
        self.assertTrue(copia.rascunho)
        self.assertNotEqual(copia.pk, original.pk)
        self.assertEqual(
            (copia.dados['informacao'], copia.dados['data'], copia.paciente),
            (DECLARACAO_COMPLETA['informacao'], hoje().isoformat(), self.marcos))
        original.refresh_from_db()
        self.assertEqual(original.dados['data'], '2025-05-31')


class Composicao(SimpleTestCase):
    def test_declaracao_em_texto_corrido_com_data_por_extenso(self):
        folha = modelos.compor(modelos.DECLARACAO, DECLARACAO_COMPLETA)
        [(titulo, texto)] = folha.blocos
        self.assertEqual(titulo, '')
        self.assertTrue(texto.startswith('Declara-se, para fins de apresentação à empresa'))
        self.assertIn('Marcos Vieira, CPF 529.982.247-25, compareceu', texto)
        self.assertEqual((folha.titulo, folha.local_e_data),
                         ('DECLARAÇÃO', 'Belo Horizonte, 31 de maio de 2025'))
        self.assertEqual(folha.assinaturas, (('Ana Ribeiro', 'CRP 04/71717'),))

    def test_atestado_fecha_o_espaco_com_tracos(self):
        self.assertTrue(modelos.compor(modelos.ATESTADO, {}).tracos)
        self.assertFalse(modelos.compor(modelos.DECLARACAO, {}).tracos)

    def test_laudo_sai_em_itens_na_ordem_da_resolucao(self):
        dados = {'atendido': 'Marcos', 'solicitante': 'o próprio', 'finalidade': 'orientação',
                 'autor': 'Ana', 'demanda': 'D', 'procedimento': 'P', 'analise': 'A',
                 'conclusao': 'C', 'validade': 'V', 'referencias': 'R'}
        folha = modelos.compor(modelos.LAUDO, dados)
        self.assertEqual([titulo for titulo, _ in folha.blocos], [
            'Identificação', 'Descrição da demanda', 'Procedimento', 'Análise', 'Conclusão',
            'Referências'])
        # A validade fecha a conclusão (Art. 17).
        self.assertEqual(dict(folha.blocos)['Conclusão'], 'C\n\nV')

    def test_termo_de_entrega_pede_a_assinatura_de_quem_recebe_antes_da_do_psicologo(self):
        folha = modelos.compor(modelos.TERMO_DE_ENTREGA, {'psicologo_nome': 'Ana Ribeiro'})
        self.assertEqual(folha.assinaturas, (
            ('Assinatura de quem recebeu o documento',), ('Ana Ribeiro',)))
        self.assertEqual(len(modelos.compor(modelos.RELATORIO, DECLARACAO_COMPLETA).assinaturas), 1)

    def test_rascunho_e_timbre_acompanham_a_folha(self):
        folha = modelos.compor(modelos.DECLARACAO, {}, timbre=('Ana Ribeiro',), rascunho=True)
        self.assertEqual((folha.timbre, folha.rascunho), (('Ana Ribeiro',), True))


class Gabarito(SimpleTestCase):
    """O texto corrido sai de um gabarito, e todo campo tem lugar nele."""

    FECHO = {'local', 'data', 'psicologo_nome', 'psicologo_crp'}

    def test_todo_campo_tem_lugar_no_texto_e_nenhum_lugar_fica_sem_campo(self):
        for modelo in modelos.CATALOGO:
            if modelo.itemizado:
                continue
            with self.subTest(modelo=modelo.codigo):
                campos = {campo.nome for campo in modelo.campos}
                lugares = set(re.findall(r'\{(\w+)\}', modelo.gabarito))
                self.assertEqual(lugares, campos - self.FECHO)

    def test_o_trecho_opcional_so_sai_se_preenchido(self):
        sem_cpf = dict(DECLARACAO_COMPLETA, cpf='')
        self.assertNotIn('CPF', texto_de(modelos.compor(modelos.DECLARACAO, sem_cpf)))
        self.assertIn(', CPF 529.982.247-25,',
                      texto_de(modelos.compor(modelos.DECLARACAO, DECLARACAO_COMPLETA)))

    def test_a_idade_no_atestado_entra_como_aposto_ou_nao_entra(self):
        dados = {'finalidade': 'comprovação junto ao trabalho',
                 'solicitante': 'a própria pessoa atendida', 'atendido': 'Maria Rosa',
                 'condicoes': 'encontra-se em acompanhamento.', 'validade': 'Válido por 30 dias.'}
        self.assertIn('que Maria Rosa encontra-se',
                      texto_de(modelos.compor(modelos.ATESTADO, dados)))
        self.assertIn('que Maria Rosa, 35 anos, encontra-se',
                      texto_de(modelos.compor(modelos.ATESTADO, {**dados, 'idade': '35 anos'})))

    def test_data_dentro_do_texto_sai_por_extenso(self):
        dados = {'responsavel': 'Luciana', 'responsavel_nascimento': '1985-03-09',
                 'atendido': 'Rafael', 'atendido_nascimento': '2019-06-08'}
        texto = texto_de(modelos.compor(modelos.AUTORIZACAO_MENOR, dados))
        self.assertIn('data de nascimento 9 de março de 1985', texto)
        self.assertIn('data de nascimento 8 de junho de 2019', texto)


class Protecao(Base):
    def test_paciente_com_documento_nao_e_apagado(self):
        servicos.emitir(self.rascunho(paciente=self.marcos))
        with self.assertRaises(ProtectedError):
            self.marcos.delete()

    def test_auditoria_registra_sem_guardar_o_conteudo(self):
        documento = servicos.emitir(self.rascunho(paciente=self.marcos))
        trilha = historico_de(self.ana, self.marcos).filter(
            alvo='documentos.documento', alvo_id=documento.pk).order_by('pk')
        self.assertEqual([(r.acao, r.campos) for r in trilha],
                         [('criar', []), ('alterar', ['emitido_em'])])
        tudo = json.dumps(consultar('SELECT row_to_json(r)::text FROM registro_auditoria r'),
                          ensure_ascii=False)
        self.assertNotIn('Indústria', tudo)
        self.assertNotIn('Marcos', tudo)

    def test_documento_sem_paciente_e_titular_de_si_mesmo(self):
        documento = self.rascunho()
        self.assertTrue(historico_de(self.ana, documento).filter(acao='criar').exists())


class Isolamento(Base):
    def test_nao_ve_documento_nem_usa_paciente_de_outro_psicologo(self):
        self.rascunho({'atendido': 'Carla'}, paciente=self.carla, psicologo=self.bruno)
        self.assertFalse(Documento.objetos.do(self.ana).exists())
        with self.assertRaises(DonoDiferente):
            self.rascunho({'atendido': 'Carla'}, paciente=self.carla)


class NoBanco(Base):
    def setUp(self):
        self.emitido = servicos.emitir(self.rascunho())
        self.em_rascunho = self.rascunho({'atendido': 'Marcos'})
        servicos.emitir(self.rascunho(psicologo=self.bruno))

    def test_gatilho_recusa_alterar_e_apagar_o_emitido_ate_para_o_dono_do_banco(self):
        for sql in ("UPDATE documento SET dados = '{}'::jsonb WHERE id = %s",
                    'DELETE FROM documento WHERE id = %s'):
            with self.subTest(sql=sql):
                with self.assertRaises(DatabaseError), transaction.atomic():
                    consultar(sql, [self.emitido.pk])
        self.emitido.refresh_from_db()
        self.assertEqual(self.emitido.dados, DECLARACAO_COMPLETA)

    def test_o_gatilho_deixa_o_rascunho_em_paz(self):
        self.assertEqual(consultar(
            "UPDATE documento SET dados = '{}'::jsonb WHERE id = %s", [self.em_rascunho.pk]), 1)
        self.assertEqual(consultar(
            'DELETE FROM documento WHERE id = %s', [self.em_rascunho.pk]), 1)

    def test_sql_cru_so_devolve_o_proprio_dono(self):
        with como(PAPEL_APLICACAO, self.ana):
            donos = consultar('SELECT DISTINCT psicologo_id FROM documento')
        self.assertEqual(donos, [(self.ana.pk,)])

    def test_papel_anonimo_nao_le_documento(self):
        with self.assertRaises(ProgrammingError), como(PAPEL_WEB):
            consultar('SELECT 1 FROM documento')
