"""Fluxos das etapas 4 a 9, no computador e no celular."""

from datetime import date

from django.test import override_settings
from playwright.sync_api import expect

from documentos.models import Documento
from financeiro.models import Despesa
from pacientes.models import ConviteDeCadastro
from prontuario.models import Anamnese, RegistroDeSessao, VersaoProntuario

from .base import SENHA, TesteDeTela


class FluxosNovos:
    def aceitar_confirmacoes(self):
        self.pagina.on('dialog', lambda dialogo: dialogo.accept())

    @override_settings(ACESSO_LIBERADO=False)
    def test_criar_conta_teste_gratis_e_quiz(self):
        self.abrir('/criar-conta/')
        self.pagina.get_by_label('E-mail').fill('nova@exemplo.com')
        self.pagina.get_by_label('CRP').fill('04/123456')
        self.pagina.locator('[name=password1]').fill(SENHA)
        self.pagina.get_by_label('Confirmação de senha').fill(SENHA)
        self.pagina.get_by_role('button', name='Criar conta e continuar').click()

        expect(self.pagina.get_by_role('heading', name='Como você quer começar?')).to_be_visible()
        self.conferir_que_cabe_na_tela()
        self.pagina.get_by_role('button', name='Começar o teste grátis').click()

        expect(self.pagina.get_by_role('heading', name='Quem é você')).to_be_visible()
        self.pagina.get_by_label('Nome completo').fill('Nova Psicóloga')
        self.pagina.get_by_label('CPF').fill('529.982.247-25')
        self.pagina.get_by_label('Telefone').fill('(31) 98888-7777')
        self.pagina.get_by_role('button', name='Continuar', exact=True).click()
        expect(self.pagina.get_by_role('heading', name='Sua abordagem e como você atende')).to_be_visible()
        self.pagina.locator('[name=abordagens]').first.check()
        self.pagina.locator('[name=atende_online]').check()
        self.pagina.get_by_role('button', name='Continuar', exact=True).click()
        expect(self.pagina.get_by_role('heading', name='Regime fiscal e recursos')).to_be_visible()
        self.pagina.locator('input[name=regime]').first.check()
        self.pagina.get_by_role('button', name='Continuar', exact=True).click()
        expect(self.pagina.get_by_role('heading', name='Padrões do consultório')).to_be_visible()
        self.pagina.get_by_role('button', name='Continuar', exact=True).click()
        expect(self.pagina.get_by_role('heading', name='Onde você atende')).to_be_visible()
        self.conferir_que_cabe_na_tela()
        self.foto('quiz')
        self.pagina.get_by_role('button', name='Concluir cadastro').click()
        expect(self.pagina).to_have_title('Pacientes — Exyo individual')

        self.abrir('/assinatura/')
        expect(self.pagina.get_by_role('link', name='Assinar agora').first).to_be_visible()
        self.conferir_que_cabe_na_tela()
        self.foto('assinatura')

    def test_link_de_cadastro_preenchido_pelo_paciente(self):
        self.entrar()
        self.abrir('/pacientes/convites/')
        self.pagina.get_by_placeholder('Mariana, indicação da Dra. Paula…').fill('Indicação')
        self.pagina.get_by_role('button', name='Gerar link de cadastro').click()
        link = self.pagina.locator('#link-do-convite').input_value()
        self.conferir_que_cabe_na_tela()

        self.pagina.goto(link)
        expect(self.pagina.get_by_role('heading', name='Cadastro de paciente')).to_be_visible()
        self.pagina.locator('[name=nome_completo]').fill('Carla Nunes')
        self.pagina.locator('[name=celular]').fill('(31) 99999-0000')
        self.pagina.locator('[name=emergencia1_nome]').fill('Pedro Nunes')
        self.pagina.locator('[name=emergencia1_telefone]').fill('(31) 98888-0000')
        self.pagina.locator('[name=pais]').fill('Brasil')
        self.pagina.locator('[name=data_nascimento]').fill('1990-05-10')
        for campo, valor in [('cep', '30130-000'), ('logradouro', 'Rua A'), ('numero', '10'),
                             ('bairro', 'Centro'), ('cidade', 'Belo Horizonte')]:
            self.pagina.locator(f'[name={campo}]').fill(valor)
        self.pagina.locator('[name=uf]').select_option('MG')
        self.pagina.locator('[name=consentimento]').check()
        self.conferir_que_cabe_na_tela()
        self.foto('cadastro-pelo-paciente')
        self.pagina.locator('form button.primario').click()
        expect(self.pagina.get_by_role('heading', name='Cadastro enviado')).to_be_visible()

        self.abrir('/pacientes/convites/')
        self.pagina.get_by_role('link', name='Revisar e cadastrar').click()
        expect(self.pagina.locator('[name=nome_completo]')).to_have_value('Carla Nunes')
        self.assertTrue(ConviteDeCadastro.objetos.do(self.ana).exists())

    def test_emitir_declaracao_e_baixar_o_pdf(self):
        self.ana.crp, self.ana.cidade = '04/123456', 'Belo Horizonte'
        self.ana.save()
        self.aceitar_confirmacoes()
        self.entrar()
        self.ir_pelo_menu('Documentos')
        self.pagina.get_by_role('link', name='Preencher Declaração').click()
        self.pagina.locator('select[name=paciente]').select_option(label='Maria Silva')
        self.pagina.get_by_label('Finalidade').fill('apresentação à Escola Municipal Crescer')
        self.pagina.get_by_label('Nome de quem a declaração identifica').fill('Maria Silva')
        self.pagina.get_by_label('O que se declara').fill(
            'compareceu a atendimento psicológico hoje, das 10h às 11h')
        self.conferir_que_cabe_na_tela()
        self.pagina.get_by_role('button', name='Emitir').click()

        expect(self.pagina.get_by_role('link', name='PDF')).to_be_visible()
        self.foto('declaracao')
        documento = Documento.objetos.do(self.ana).get()
        self.assertFalse(documento.rascunho)
        with self.pagina.expect_download() as baixado:
            self.pagina.get_by_role('link', name='PDF').click()
        self.assertTrue(baixado.value.suggested_filename.endswith('.pdf'))

    def test_registro_de_sessao_assinado_vira_versao(self):
        self.aceitar_confirmacoes()
        self.entrar()
        self.abrir('/prontuario/novo/')
        self.pagina.locator('select[name=paciente]').select_option(label='Maria Silva')
        self.pagina.get_by_label('Data da sessão').fill(date.today().isoformat())
        self.pagina.get_by_role('button', name='Abrir registro').click()

        expect(self.pagina.get_by_role('heading', name='Sessão nº 1')).to_be_visible()
        self.pagina.locator('textarea[name=evolucao]').fill('Paciente trouxe a demanda inicial.')
        self.conferir_que_cabe_na_tela()
        self.foto('registro-de-sessao')
        self.pagina.get_by_role('button', name='Assinar').click()
        expect(self.pagina.get_by_role('button', name='Corrigir')).to_be_visible()

        registro = RegistroDeSessao.objetos.do(self.ana).get()
        self.assertTrue(registro.assinado)
        self.assertEqual(VersaoProntuario.objetos.do(self.ana).count(), 1)

    def test_preencher_a_anamnese(self):
        self.entrar()
        self.abrir(f'/prontuario/paciente/{self.maria.pk}/anamnese/')
        self.pagina.locator('textarea').first.fill('Procura atendimento por ansiedade.')
        self.conferir_que_cabe_na_tela()
        self.foto('anamnese')
        self.pagina.get_by_role('button', name='Salvar anamnese').click()
        expect(self.pagina.get_by_text('Anamnese salva.')).to_be_visible()
        self.assertTrue(Anamnese.objetos.do(self.ana).filter(paciente=self.maria).exists())

    def test_despesa_aparece_no_fluxo_de_caixa(self):
        self.entrar()
        self.abrir('/financeiro/despesas/nova/')
        self.pagina.get_by_label('Data').fill(date.today().isoformat())
        self.pagina.get_by_label('Descrição').fill('Aluguel da sala')
        self.pagina.locator('[name=valor]').fill('1500,00')
        self.pagina.get_by_label('Categoria').fill('Aluguel')
        self.conferir_que_cabe_na_tela()
        self.pagina.locator('form button.primario').click()
        expect(self.pagina.get_by_text('Aluguel da sala: salvo.')).to_be_visible()
        self.assertTrue(Despesa.objetos.do(self.ana).filter(descricao='Aluguel da sala').exists())

        self.abrir('/financeiro/fluxo-de-caixa/')
        expect(self.pagina.get_by_role('heading', name='Fluxo de caixa')).to_be_visible()
        expect(self.pagina.get_by_text('1.500,00').first).to_be_visible()
        self.conferir_que_cabe_na_tela()
        self.foto('fluxo-de-caixa')

    def test_ligar_os_lembretes_por_whatsapp(self):
        self.ana.telefone = '(31) 97777-0000'
        self.ana.save()
        self.maria.celular = '(31) 96666-0000'
        self.maria.save()
        self.entrar()
        self.abrir('/configuracoes/whatsapp/')
        self.pagina.get_by_label('Lembretes por WhatsApp ligados').check()
        self.conferir_que_cabe_na_tela()
        self.pagina.get_by_role('button', name='Salvar').click()
        expect(self.pagina.get_by_text('Lembretes por WhatsApp atualizados.')).to_be_visible()

        self.abrir(f'/pacientes/{self.maria.pk}/whatsapp/')
        self.pagina.get_by_label('O paciente consentiu em receber mensagens por WhatsApp').check()
        self.pagina.get_by_label('Lembrete de sessão por WhatsApp').check()
        self.foto('whatsapp-do-paciente')
        self.pagina.get_by_role('button', name='Salvar').click()
        expect(self.pagina.get_by_text('Lembretes deste paciente atualizados.')).to_be_visible()

        self.ana.refresh_from_db()
        self.maria.refresh_from_db()
        self.assertTrue(self.ana.whatsapp_ligado)
        self.assertTrue(self.maria.whatsapp_lembrete_sessao)


class NoComputador(FluxosNovos, TesteDeTela):
    pass


class NoCelular(FluxosNovos, TesteDeTela):
    largura, altura = 390, 844
    celular = True
