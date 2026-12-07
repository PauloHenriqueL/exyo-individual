"""Base dos testes de tela: o app de verdade, num navegador de verdade.

Cada fluxo roda duas vezes — no computador (1440px) e no celular (390px) —,
porque as duas faixas têm navegação diferente: menu na barra do topo de um
lado, gaveta lateral do outro.

Sobe o servidor de teste do Django e dirige um Chromium sem janela pelo
Playwright. Para guardar as telas, rode com `E2E_FOTOS=pasta`.
"""

import os
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from agenda.models import Sessao
from contas.models import HorarioAtendimento
from pacientes.models import Paciente

# O Playwright síncrono mantém um laço de eventos na thread do teste, e o
# Django recusa ORM "em contexto assíncrono". Aqui não há concorrência: o
# teste prepara os dados, e quem serve as páginas é a thread do servidor.
os.environ.setdefault('DJANGO_ALLOW_ASYNC_UNSAFE', 'true')

SENHA = 'senha-de-teste-e2e'
FOTOS = os.getenv('E2E_FOTOS')


class TesteDeTela(StaticLiveServerTestCase):
    largura, altura = 1440, 900
    celular = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._playwright = sync_playwright().start()
        # Microfone de mentira do próprio Chromium: o teste de gravação usa o
        # `MediaRecorder` de verdade, sem pedir permissão nem depender de
        # hardware.
        cls._navegador = cls._playwright.chromium.launch(args=[
            '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'])

    @classmethod
    def tearDownClass(cls):
        cls._navegador.close()
        cls._playwright.stop()
        super().tearDownClass()

    def setUp(self):
        self.ana = get_user_model().objects.create_user(
            email='ana@exemplo.com', password=SENHA, nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'),
            # O tour de boas-vindas (4a) cobre a tela e tomaria os cliques.
            boas_vindas_vistas_em=timezone.now())
        for dia in range(5):
            HorarioAtendimento.todos.create(
                psicologo=self.ana, dia_semana=dia, inicio=time(8), fim=time(18))
        self.maria = Paciente.todos.create(psicologo=self.ana, nome_completo='Maria Silva')
        self.joao = Paciente.todos.create(psicologo=self.ana, nome_completo='João Silva')

        self._contexto = self._navegador.new_context(
            viewport={'width': self.largura, 'height': self.altura},
            is_mobile=self.celular, has_touch=self.celular, locale='pt-BR')
        self.pagina = self._contexto.new_page()
        # Folga para a máquina carregada (suítes em paralelo).
        self.pagina.set_default_timeout(30_000)
        expect.set_options(timeout=30_000)
        self.erros_do_console = []
        self.pagina.on('pageerror', lambda erro: self.erros_do_console.append(str(erro)))
        self.pagina.on('console', lambda m: m.type == 'error'
                       and self.erros_do_console.append(m.text))

    def tearDown(self):
        self._contexto.close()
        self.assertEqual(self.erros_do_console, [], 'erro no console do navegador')

    # ── ajudantes ─────────────────────────────────────────────────────────

    def sessao(self, caso, dias=0, hora=10, **extra):
        quando = timezone.make_aware(
            datetime.combine(date.today() + timedelta(days=dias), time(hora)))
        return Sessao.todos.create(
            psicologo=self.ana, caso=caso, inicio=quando,
            valor=caso.valor_da_sessao(), **extra)

    def abrir(self, caminho):
        self.pagina.goto(self.live_server_url + caminho)

    def entrar(self):
        self.abrir('/entrar/')
        self.pagina.get_by_label('E-mail').fill(self.ana.email)
        self.pagina.get_by_label('Senha').fill(SENHA)
        self.pagina.get_by_role('button', name='Entrar').click()
        # Ao entrar, cai-se direto na lista de pacientes (a home redireciona).
        expect(self.pagina).to_have_title('Pacientes — Exyo individual')

    def ir_pelo_menu(self, rotulo):
        """No celular o menu é uma gaveta: precisa abrir antes de escolher."""
        if self.celular:
            # O Alpine chega por `defer`: um clique antes dele não abre nada.
            self.pagina.wait_for_function('window.Alpine !== undefined')
            self.pagina.get_by_role('button', name='Abrir o menu').click()
        self.pagina.get_by_role('navigation', name='Navegação principal') \
            .get_by_role('link', name=rotulo).click()

    def conferir_que_cabe_na_tela(self):
        """A página não pode rolar para o lado: é o defeito que mais aparece
        quando uma tela nova esquece o celular."""
        largura = self.pagina.evaluate('document.documentElement.scrollWidth')
        self.assertLessEqual(largura, self.largura, 'a página rola na horizontal')

    def foto(self, nome):
        if FOTOS:
            faixa = 'celular' if self.celular else 'computador'
            Path(FOTOS).mkdir(parents=True, exist_ok=True)
            self.pagina.screenshot(path=str(Path(FOTOS) / f'{nome}-{faixa}.png'))
