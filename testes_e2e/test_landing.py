"""Landing pública: o visitante anônimo em "/" conhece o produto e chega ao cadastro."""

from playwright.sync_api import expect

from .base import TesteDeTela


class Landing:
    def test_visitante_ve_a_landing(self):
        self.abrir('/')
        expect(self.pagina.get_by_role('heading', level=1)).to_contain_text('Seu consultório organizado')
        expect(self.pagina.locator('#planos')).to_contain_text('Testar grátis por 7 dias')
        self.conferir_que_cabe_na_tela()
        self.foto('landing')

    def test_criar_conta_leva_ao_cadastro(self):
        self.abrir('/')
        self.pagina.locator('.hero').get_by_role('link', name='Criar conta grátis').click()
        expect(self.pagina).to_have_url(self.live_server_url + '/criar-conta/')

    def test_usuario_logado_vai_direto_aos_pacientes(self):
        self.entrar()
        self.abrir('/')
        expect(self.pagina).to_have_title('Pacientes — Exyo individual')

    def test_menu_do_celular_abre_e_fecha(self):
        self.abrir('/')
        menu = self.pagina.locator('#menu-site')
        botao = self.pagina.get_by_role('button', name='Abrir o menu')
        if not self.celular:
            expect(botao).to_be_hidden()
            expect(menu.get_by_role('link', name='Planos')).to_be_visible()
            return
        expect(menu.get_by_role('link', name='Planos')).to_be_hidden()
        botao.click()
        expect(botao).to_have_attribute('aria-expanded', 'true')
        expect(menu.get_by_role('link', name='Planos')).to_be_visible()
        botao.click()
        expect(menu.get_by_role('link', name='Planos')).to_be_hidden()


class NoComputador(Landing, TesteDeTela):
    pass


class NoCelular(Landing, TesteDeTela):
    largura, altura = 390, 844
    celular = True
