"""As telas dos documentos clínicos, vistas por dois psicólogos ao mesmo tempo."""

from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils.html import escape

from auditoria.models import RegistroAuditoria
from documentos import modelos, servicos
from documentos.models import Documento
from pacientes.models import Paciente

Psicologo = get_user_model()

DECLARACAO = {
    'finalidade': 'comprovação junto à Escola Municipal Crescer e Aprender',
    'atendido': 'Marcos Tela', 'cpf': '',
    'informacao': 'compareceu a atendimento psicológico em 30 de maio de 2025, das 16h às 17h.',
    'local': 'Belo Horizonte', 'data': '2025-05-31',
    'psicologo_nome': 'Ana Tela', 'psicologo_crp': 'CRP 04/75757',
}


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Tela', crp='04/75757',
            abordagens=['OUTRA'], abordagem_outra='TCC', logradouro='Rua das Flores', numero='10', cidade='Belo Horizonte',
            uf='MG')
        cls.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Tela')
        cls.marcos = Paciente.todos.create(
            psicologo=cls.ana, nome_completo='Marcos Tela', cpf='52998224725',
            data_nascimento=date(1988, 4, 12))
        cls.carla = Paciente.todos.create(psicologo=cls.bruno, nome_completo='Carla Tela')
        cls.do_bruno = servicos.salvar_rascunho(
            cls.bruno, modelos.DECLARACAO, {'atendido': 'Carla Tela'}, paciente=cls.carla)

    def setUp(self):
        self.client.force_login(self.ana)

    def novo(self, codigo='declaracao', paciente=None):
        url = reverse('novo_documento', args=[codigo])
        return f'{url}?paciente={paciente.pk}' if paciente else url

    def rascunho(self, dados=None, paciente=None):
        return servicos.salvar_rascunho(
            self.ana, modelos.DECLARACAO, dados or {'atendido': 'Marcos Tela'}, paciente=paciente)

    def emitido(self, paciente=None):
        return servicos.emitir(self.rascunho(DECLARACAO, paciente=paciente or self.marcos))

    def acoes(self, acao, documento):
        return RegistroAuditoria.objetos.do(self.ana).filter(
            acao=acao, alvo='documentos.documento', alvo_id=documento.pk).count()


class ExigeLoginENaoAtravessa(Base):
    def test_nenhuma_tela_abre_sem_login(self):
        self.client.logout()
        for rota in [reverse('documentos'), self.novo(),
                     reverse('editar_documento', args=[self.do_bruno.pk]),
                     reverse('documento', args=[self.do_bruno.pk]),
                     reverse('documentos_paciente', args=[self.marcos.pk])]:
            with self.subTest(rota=rota):
                resposta = self.client.get(rota)
                self.assertEqual(resposta.status_code, 302)
                self.assertIn(reverse('login'), resposta['Location'])

    def test_documento_e_paciente_alheios_dao_404_e_nao_deixam_rastro(self):
        antes = RegistroAuditoria.todos.count()
        for rota in [reverse('editar_documento', args=[self.do_bruno.pk]),
                     reverse('documento', args=[self.do_bruno.pk]),
                     reverse('exportar_documento', args=[self.do_bruno.pk, 'pdf']),
                     reverse('documentos_paciente', args=[self.carla.pk]),
                     self.novo(paciente=self.carla)]:
            with self.subTest(rota=rota):
                self.assertEqual(self.client.get(rota).status_code, 404)
        for nome in ['excluir_documento', 'duplicar_documento', 'editar_documento']:
            with self.subTest(rota=nome):
                url = reverse(nome, args=[self.do_bruno.pk])
                self.assertEqual(self.client.post(url, DECLARACAO).status_code, 404)
        self.assertEqual(Documento.todos.count(), 1)
        self.assertEqual(RegistroAuditoria.todos.count(), antes)

    def test_paciente_alheio_no_formulario_e_recusado_sem_gravar(self):
        resposta = self.client.post(self.novo(), {**DECLARACAO, 'paciente': self.carla.pk})
        self.assertEqual(resposta.status_code, 200)
        self.assertTrue(resposta.context['formulario'].errors['paciente'])
        self.assertNotContains(resposta, 'Carla Tela')
        self.assertFalse(Documento.objetos.do(self.ana).exists())

    def test_a_lista_mostra_so_os_proprios_documentos(self):
        self.rascunho(paciente=self.marcos)
        resposta = self.client.get(reverse('documentos'))
        self.assertContains(resposta, 'Marcos Tela')
        self.assertNotContains(resposta, 'Carla Tela')


class Navegacao(Base):
    def test_documentos_esta_no_menu(self):
        resposta = self.client.get(reverse('documentos'))
        self.assertContains(resposta, f'href="{reverse("documentos")}"')
        self.assertContains(resposta, '<span>Documentos</span>')

    def test_a_ficha_do_paciente_tem_a_aba_documentos(self):
        aba = reverse('documentos_paciente', args=[self.marcos.pk])
        for nome in ['ficha_paciente', 'historico_paciente', 'acessos_paciente']:
            with self.subTest(tela=nome):
                self.assertContains(self.client.get(reverse(nome, args=[self.marcos.pk])), aba)
        self.assertContains(self.client.get(aba), 'aria-current="page">Documentos</a>')


class Modelos(Base):
    def test_a_lista_oferece_todos_os_modelos_e_diz_em_que_norma_se_apoia(self):
        resposta = self.client.get(reverse('documentos'))
        for modelo in modelos.CATALOGO:
            with self.subTest(modelo=modelo.codigo):
                self.assertContains(resposta, reverse('novo_documento', args=[modelo.codigo]))
        self.assertContains(resposta, modelos.VERSAO_DA_NORMA)

    def test_cada_modelo_abre_com_a_orientacao_e_todos_os_campos(self):
        for modelo in modelos.CATALOGO:
            with self.subTest(modelo=modelo.codigo):
                resposta = self.client.get(self.novo(modelo.codigo))
                self.assertContains(resposta, 'Como o CFP espera este documento')
                self.assertContains(resposta, 'Antes de emitir')
                self.assertContains(resposta, modelo.orientacoes[0].titulo)
                for campo in modelo.campos:
                    self.assertContains(resposta, f'name="{campo.nome}"')
                    self.assertContains(resposta, escape(campo.ajuda))

    def test_documento_em_itens_traz_as_secoes_na_ordem_da_resolucao(self):
        corpo = self.client.get(self.novo('laudo')).content.decode()
        titulos = ['Identificação', 'Descrição da demanda', 'Procedimento', 'Análise',
                   'Conclusão', 'Referências', 'Encerramento']
        posicoes = [corpo.index(f'<legend>{titulo}</legend>') for titulo in titulos]
        self.assertEqual(posicoes, sorted(posicoes))

    def test_a_declaracao_avisa_que_nao_pode_conter_sintoma(self):
        self.assertContains(self.client.get(self.novo()), 'vedado registrar sintomas')

    def test_o_rotulo_marca_o_campo_opcional(self):
        resposta = self.client.get(self.novo())
        self.assertContains(resposta, 'CPF (opcional)')
        self.assertNotContains(resposta, 'Finalidade (opcional)')

    def test_em_branco_vem_so_a_assinatura_e_com_paciente_a_identificacao(self):
        em_branco = self.client.get(self.novo()).content.decode()
        self.assertIn('value="Ana Tela"', em_branco)
        self.assertIn('value="CRP 04/75757"', em_branco)
        self.assertNotIn('value="Marcos Tela"', em_branco)

        com_paciente = self.client.get(self.novo(paciente=self.marcos)).content.decode()
        self.assertIn('value="Marcos Tela"', com_paciente)
        self.assertIn('value="529.982.247-25"', com_paciente)
        self.assertIn(f'<option value="{self.marcos.pk}" selected>', com_paciente)

    def test_o_seletor_so_oferece_os_proprios_pacientes(self):
        resposta = self.client.get(self.novo())
        self.assertContains(resposta, 'Marcos Tela</option>')
        self.assertNotContains(resposta, 'Carla Tela')

    def test_modelo_inexistente_da_404(self):
        self.assertEqual(self.client.get(self.novo('receita-medica')).status_code, 404)


class NaFichaDoPaciente(Base):
    """Na ficha, a aba Documentos é o arquivo do paciente: só o que é dele."""

    def setUp(self):
        super().setUp()
        self.lucia = Paciente.todos.create(psicologo=self.ana, nome_completo='Lúcia Outra')
        servicos.salvar_rascunho(
            self.ana, modelos.RELATORIO, {'atendido': 'Lúcia Outra'}, paciente=self.lucia)
        self.aba = reverse('documentos_paciente', args=[self.marcos.pk])

    def test_o_documento_produzido_pela_tela_fica_guardado_na_aba_do_paciente(self):
        self.client.post(self.novo('relatorio'), {
            'atendido': 'Marcos Tela', 'paciente': self.marcos.pk,
            'finalidade': 'apresentação ao psiquiatra', 'acao': 'rascunho'})
        resposta = self.client.get(self.aba)
        self.assertContains(resposta, 'Relatório psicológico · Marcos Tela')
        self.assertContains(resposta, 'apresentação ao psiquiatra')
        self.assertContains(resposta, 'Rascunho</span>')
        # Só os dele: o da Lúcia aparece na lista geral, e não aqui.
        self.assertNotContains(resposta, 'Lúcia Outra')
        self.assertContains(self.client.get(reverse('documentos')), 'Lúcia Outra')

    def test_a_aba_vazia_leva_aos_modelos_ja_com_o_paciente(self):
        resposta = self.client.get(self.aba)
        self.assertContains(resposta, 'Nenhum documento ainda')
        for modelo in modelos.CATALOGO:
            self.assertContains(resposta, self.novo(modelo.codigo, self.marcos))
        self.assertContains(resposta, reverse('prontuario_geral', args=[self.marcos.pk]))

    def test_documento_emitido_aparece_como_emitido_e_volta_para_a_aba(self):
        self.client.post(self.novo(), {**DECLARACAO, 'paciente': self.marcos.pk, 'acao': 'emitir'})
        documento = Documento.objetos.do(self.ana).get(paciente=self.marcos)
        self.assertContains(self.client.get(self.aba), 'Emitido em')
        self.assertContains(
            self.client.get(reverse('documento', args=[documento.pk])), f'href="{self.aba}"')


class EscritaPelaTela(Base):
    def test_salvar_rascunho_continuar_e_emitir(self):
        resposta = self.client.post(self.novo(), {
            'atendido': 'Marcos Tela', 'paciente': self.marcos.pk, 'acao': 'rascunho'})
        documento = Documento.objetos.do(self.ana).get(paciente=self.marcos)
        editar = reverse('editar_documento', args=[documento.pk])
        self.assertRedirects(resposta, editar, fetch_redirect_response=False)
        self.assertTrue(documento.rascunho)
        self.assertContains(self.client.get(editar), 'value="Marcos Tela"')

        resposta = self.client.post(
            editar, {**DECLARACAO, 'paciente': self.marcos.pk, 'acao': 'emitir'})
        self.assertRedirects(resposta, reverse('documento', args=[documento.pk]),
                             fetch_redirect_response=False)
        documento.refresh_from_db()
        self.assertFalse(documento.rascunho)
        self.assertEqual(documento.dados['finalidade'], DECLARACAO['finalidade'])

    def test_emitir_incompleto_explica_guarda_o_rascunho_e_nao_o_duplica(self):
        """A recusa leva à tela do rascunho salvo: insistir de lá regrava o mesmo."""
        resposta = self.client.post(
            self.novo(), {'atendido': 'Marcos Tela', 'acao': 'emitir'}, follow=True)
        documento = Documento.objetos.do(self.ana).get()
        editar = reverse('editar_documento', args=[documento.pk])
        self.assertEqual(resposta.redirect_chain[-1][0], editar)
        self.assertContains(resposta, 'Para emitir, preencha')
        self.assertContains(resposta, 'O rascunho ficou salvo')

        self.client.post(editar, {'atendido': 'Marcos Tela', 'acao': 'emitir'})
        documento = Documento.objetos.do(self.ana).get()
        self.assertTrue(documento.rascunho)

    def test_trocar_o_paciente_do_rascunho(self):
        documento = self.rascunho(paciente=self.marcos)
        self.client.post(reverse('editar_documento', args=[documento.pk]),
                         {'atendido': 'Marcos Tela', 'paciente': ''})
        documento.refresh_from_db()
        self.assertIsNone(documento.paciente)

    def test_emitido_nao_se_edita_pela_tela_mas_se_duplica(self):
        documento = self.emitido()
        editar = reverse('editar_documento', args=[documento.pk])
        ler = reverse('documento', args=[documento.pk])
        self.assertRedirects(self.client.get(editar), ler, fetch_redirect_response=False)
        resposta = self.client.post(
            editar, {**DECLARACAO, 'atendido': 'Adulterado', 'acao': 'rascunho'}, follow=True)
        self.assertRedirects(resposta, ler)
        self.assertContains(resposta, 'Documento emitido não se altera')
        documento.refresh_from_db()
        self.assertEqual(documento.dados['atendido'], 'Marcos Tela')

        resposta = self.client.post(reverse('duplicar_documento', args=[documento.pk]))
        copia = Documento.objetos.do(self.ana).get(emitido_em__isnull=True)
        self.assertRedirects(resposta, reverse('editar_documento', args=[copia.pk]),
                             fetch_redirect_response=False)
        self.assertEqual((copia.paciente, copia.dados['finalidade']),
                         (self.marcos, DECLARACAO['finalidade']))

    def test_rascunho_se_exclui_e_emitido_nao(self):
        rascunho = self.rascunho()
        resposta = self.client.post(reverse('excluir_documento', args=[rascunho.pk]))
        self.assertRedirects(resposta, reverse('documentos'), fetch_redirect_response=False)
        self.assertFalse(Documento.todos.filter(pk=rascunho.pk).exists())

        emitido = self.emitido()
        resposta = self.client.post(
            reverse('excluir_documento', args=[emitido.pk]), follow=True)
        self.assertContains(resposta, 'não se apaga')
        self.assertTrue(Documento.todos.filter(pk=emitido.pk).exists())

    def test_excluir_e_duplicar_so_por_post(self):
        documento = self.rascunho()
        for nome in ['excluir_documento', 'duplicar_documento']:
            with self.subTest(rota=nome):
                self.assertEqual(
                    self.client.get(reverse(nome, args=[documento.pk])).status_code, 405)
        self.assertEqual(Documento.objetos.do(self.ana).count(), 1)


class Leitura(Base):
    def test_a_folha_traz_o_documento_composto_e_registra_que_foi_visto(self):
        documento = self.emitido()
        resposta = self.client.get(reverse('documento', args=[documento.pk]))
        for texto in ['DECLARAÇÃO', 'Declara-se, para fins de comprovação junto à Escola',
                      'Belo Horizonte, 31 de maio de 2025.', 'CRP 04/75757 · TCC',
                      'Rua das Flores, 10', 'Emitido em', 'window.print()',
                      'Novo a partir deste']:
            with self.subTest(texto=texto):
                self.assertContains(resposta, texto)
        self.assertNotContains(resposta, 'RASCUNHO')
        self.assertNotContains(resposta, 'Excluir rascunho')
        self.assertEqual(self.acoes('ver', documento), 1)

    def test_rascunho_sai_marcado_e_diz_o_que_falta_para_emitir(self):
        documento = self.rascunho()
        resposta = self.client.get(reverse('documento', args=[documento.pk]))
        self.assertContains(resposta, 'RASCUNHO')
        self.assertContains(resposta, 'Falta para emitir')
        self.assertContains(resposta, 'O que se declara')
        self.assertContains(resposta, reverse('editar_documento', args=[documento.pk]))
        self.assertNotContains(resposta, 'Novo a partir deste')

    def test_o_atestado_fecha_o_texto_com_tracos_na_tela(self):
        documento = servicos.salvar_rascunho(
            self.ana, modelos.ATESTADO, {'atendido': 'Marcos Tela'})
        self.assertContains(self.client.get(reverse('documento', args=[documento.pk])), '---- ----')

    def test_o_conteudo_e_escapado(self):
        documento = self.rascunho({'atendido': '<script>alert(1)</script>'})
        resposta = self.client.get(reverse('documento', args=[documento.pk]))
        self.assertNotContains(resposta, '<script>alert(1)</script>')


class Exportar(Base):
    """PDF e DOCX: mesma composição da folha; exportar entra na trilha; rascunho sai marcado."""

    def exportar(self, documento, formato='pdf'):
        return reverse('exportar_documento', args=[documento.pk, formato])

    def test_emitido_baixa_em_pdf_e_docx_e_registra_a_exportacao(self):
        documento = self.emitido()
        pdf = self.client.get(self.exportar(documento))
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertEqual(pdf['Content-Disposition'],
                         'attachment; filename="declaracao-marcos-tela.pdf"')
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        docx = self.client.get(self.exportar(documento, 'docx'))
        self.assertIn('wordprocessingml', docx['Content-Type'])
        self.assertTrue(docx.content.startswith(b'PK'))
        self.assertEqual(self.acoes('exportar', documento), 2)

    def test_rascunho_baixa_com_nome_de_rascunho(self):
        resposta = self.client.get(self.exportar(self.rascunho(paciente=self.marcos)))
        self.assertIn('filename="rascunho-declaracao-marcos-tela.pdf"',
                      resposta['Content-Disposition'])

    def test_formato_desconhecido_da_404_e_nao_registra_exportacao(self):
        documento = self.rascunho()
        self.assertEqual(self.client.get(self.exportar(documento, 'exe')).status_code, 404)
        self.assertEqual(self.acoes('exportar', documento), 0)

    def test_sem_login_nao_baixa(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.exportar(self.do_bruno)).status_code, 302)
