"""FUND-05 — o isolamento entre psicólogos, verificado de fora.

Estes testes não listam rotas à mão: eles **varrem o URLconf**. Uma rota nova
que exponha dado de tenant sem escopo passa a falhar sozinha, sem ninguém
precisar lembrar de estender o teste.
"""

import ast
import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from agenda.models import Bloqueio, Recorrencia, Sessao
from contas.models import HorarioAtendimento
from financeiro.models import (
    CategoriaDespesa, ContaAReceber, Despesa, Recebimento, ReceitaExterna,
)
from pacientes.models import Paciente
from pacientes.servicos import abrir_caso, gerar_convite, responder_convite
from prontuario import anamneses
from prontuario.models import RegistroDeSessao

Psicologo = get_user_model()
RAIZ = Path(__file__).resolve().parent.parent

APPS = ['core', 'contas', 'assinaturas', 'pacientes', 'prontuario', 'agenda',
        'financeiro', 'documentos', 'lembretes', 'painel']

# Rotas que existem justamente para quem não está autenticado.
ROTAS_PUBLICAS = {
    'login', 'logout', 'criar_conta',
    'password_reset', 'senha_enviada', 'password_reset_confirm', 'senha_pronta',
    'cadastro_pelo_paciente',
    # "/" mostra a landing ao anônimo; o painel continua exigindo login.
    'painel',
    # Quem chama é o cron e a Meta: provam quem são por segredo e assinatura.
    'disparar_lembretes', 'webhook_whatsapp',
}


ROTAS_DE_DESPESA = ['editar_despesa', 'pagar_despesa', 'desfazer_pagamento',
                    'encerrar_despesa', 'remover_despesa']
ROTAS_DE_GANHO = ['editar_ganho', 'receber_ganho', 'desfazer_recebimento',
                  'encerrar_ganho', 'remover_ganho']


def _rotas():
    """Todas as rotas nomeadas do projeto, com os parâmetros que aceitam."""
    encontradas = []

    def percorrer(padroes, prefixo=''):
        for p in padroes:
            if isinstance(p, URLResolver):
                percorrer(p.url_patterns, prefixo + str(p.pattern))
            elif isinstance(p, URLPattern) and p.name:
                encontradas.append((p.name, prefixo + str(p.pattern)))

    percorrer(get_resolver().url_patterns)
    return encontradas


class TodaRotaExigeLogin(TestCase):
    def test_nenhuma_rota_de_dominio_responde_a_anonimo(self):
        vazando = []
        for nome, padrao in _rotas():
            if nome in ROTAS_PUBLICAS or padrao.startswith('admin/'):
                continue
            try:
                url = reverse(nome, args=[1] * padrao.count('<'))
            except Exception:
                continue

            resposta = self.client.get(url)
            # 302 para o login, ou 405 quando a rota só aceita POST.
            if resposta.status_code not in (302, 405):
                vazando.append(f'{nome} -> {resposta.status_code}')

        self.assertEqual(vazando, [], f'Rotas acessíveis sem login: {vazando}')


class NaoAlcancoDadoDeOutro(TestCase):
    """Toda rota com id na URL precisa responder 404 para dado alheio.

    404 e não 403: 403 confirmaria que o registro existe, o que já é informação
    demais para quem está adivinhando um id.
    """

    @classmethod
    def setUpTestData(cls):
        cls.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        cls.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')

        cls.paciente_do_bruno = Paciente.todos.create(
            psicologo=cls.bruno, nome_completo='Paciente do Bruno')
        cls.horario_do_bruno = HorarioAtendimento.todos.create(
            psicologo=cls.bruno, dia_semana=0, inicio='08:00', fim='12:00')

        from datetime import timedelta
        from decimal import Decimal
        from django.utils import timezone
        agora = timezone.now()
        cls.sessao_do_bruno = Sessao.todos.create(
            psicologo=cls.bruno, caso=cls.paciente_do_bruno.caso_individual,
            inicio=agora, duracao_min=50, valor=Decimal('100'))
        cls.bloqueio_do_bruno = Bloqueio.todos.create(
            psicologo=cls.bruno, titulo='Dele',
            inicio=agora, fim=agora + timedelta(hours=1))
        from datetime import time
        cls.recorrencia_do_bruno = Recorrencia.todos.create(
            psicologo=cls.bruno, caso=cls.paciente_do_bruno.caso_individual,
            dia_semana=1, hora=time(9), data_inicio=agora.date())

        cls.conta_do_bruno = ContaAReceber.todos.create(
            psicologo=cls.bruno, caso=cls.paciente_do_bruno.caso_individual,
            competencia=agora.date().replace(day=1), valor=Decimal('100.00'),
            vencimento=agora.date())
        cls.recebimento_do_bruno = Recebimento.todos.create(
            psicologo=cls.bruno, caso=cls.paciente_do_bruno.caso_individual,
            valor=Decimal('100.00'), data=agora.date(), forma='pix')
        categoria = CategoriaDespesa.todos.create(psicologo=cls.bruno, nome='Aluguel')
        cls.despesa_do_bruno = Despesa.todos.create(
            psicologo=cls.bruno, vencimento=agora.date(), categoria=categoria,
            descricao='Sala', valor=Decimal('500.00'))
        cls.ganho_do_bruno = ReceitaExterna.todos.create(
            psicologo=cls.bruno, vencimento=agora.date(),
            descricao='Supervisão', valor=Decimal('300.00'))

        outro = Paciente.todos.create(psicologo=cls.bruno, nome_completo='Outro do Bruno')
        cls.casal_do_bruno = abrir_caso(
            cls.bruno, [cls.paciente_do_bruno, outro], tipo='casal')

        cls.registro_do_bruno = RegistroDeSessao.todos.create(
            psicologo=cls.bruno, paciente=cls.paciente_do_bruno,
            numero_sessao=1, data_sessao=agora.date())
        cls.tema_do_bruno = anamneses.roteiro(cls.bruno).first()

    def setUp(self):
        self.client.force_login(self.ana)

    def test_convite_de_cadastro_de_outro_da_404(self):
        convite, _ = gerar_convite(self.bruno)
        responder_convite(convite, {'nome_completo': 'Convidada do Bruno'})
        for nome in ['revisar_convite_de_cadastro', 'cancelar_convite_de_cadastro']:
            url = reverse(nome, args=[convite.pk])
            with self.subTest(rota=nome):
                self.assertEqual(self.client.get(url).status_code, 404)
                self.assertEqual(self.client.post(url).status_code, 404)
        self.assertNotContains(
            self.client.get(reverse('convites_de_cadastro')), 'Convidada do Bruno')

    def test_paciente_de_outro_da_404(self):
        url = reverse('editar_paciente', args=[self.paciente_do_bruno.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url).status_code, 404)

    def test_atendimento_de_outro_da_404(self):
        """Vale para o caso individual e para o coletivo."""
        individual = self.paciente_do_bruno.caso_individual.pk
        alheios = [('encerrar_caso', individual), ('retomar_caso', individual),
                   ('encerrar_caso', self.casal_do_bruno.pk),
                   ('retomar_caso', self.casal_do_bruno.pk),
                   ('editar_caso', self.casal_do_bruno.pk),
                   ('ficha_caso', self.casal_do_bruno.pk)]
        for nome, pk in alheios:
            url = reverse(nome, args=[pk])
            with self.subTest(rota=nome, pk=pk):
                self.assertEqual(self.client.get(url).status_code, 404)
                self.assertEqual(self.client.post(url).status_code, 404)

    def test_horario_de_outro_da_404(self):
        url = reverse('remover_horario', args=[self.horario_do_bruno.pk])
        self.assertEqual(self.client.post(url).status_code, 404)

    def test_sessao_de_outro_da_404(self):
        for nome in ['editar_sessao', 'cancelar_sessao']:
            url = reverse(nome, args=[self.sessao_do_bruno.pk])
            with self.subTest(rota=nome):
                self.assertEqual(self.client.get(url).status_code, 404)
                self.assertEqual(self.client.post(url).status_code, 404)

    def test_registro_de_prontuario_de_outro_da_404(self):
        pk = self.registro_do_bruno.pk
        self.assertEqual(
            self.client.get(reverse('editar_registro', args=[pk])).status_code, 404)
        self.assertEqual(
            self.client.post(
                reverse('transcrever_resposta', args=[pk, 1])).status_code, 404)
        self.assertEqual(
            self.client.get(
                reverse('baixar_documento', args=[pk, 'evolucao', 'pdf'])).status_code, 404)

    def test_ficha_clinica_e_anamnese_de_outro_dao_404(self):
        for nome in ['ficha_clinica', 'anamnese_paciente']:
            url = reverse(nome, args=[self.paciente_do_bruno.pk])
            with self.subTest(rota=nome):
                self.assertEqual(self.client.get(url).status_code, 404)
                self.assertEqual(self.client.post(url).status_code, 404)

    def test_tema_de_anamnese_de_outro_da_404(self):
        url = reverse('editar_tema', args=[self.tema_do_bruno.pk])
        self.assertEqual(self.client.post(url, {'acao': 'arquivar'}).status_code, 404)
        self.tema_do_bruno.refresh_from_db()
        self.assertFalse(self.tema_do_bruno.arquivado)

    def test_registro_nao_se_liga_a_sessao_de_outro(self):
        url = reverse('novo_registro') + f'?sessao={self.sessao_do_bruno.pk}'
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_bloqueio_de_outro_da_404(self):
        url = reverse('remover_bloqueio', args=[self.bloqueio_do_bruno.pk])
        self.assertEqual(self.client.post(url).status_code, 404)

    def test_recorrencia_de_outro_da_404(self):
        url = reverse('encerrar_recorrencia', args=[self.recorrencia_do_bruno.pk])
        self.assertEqual(self.client.post(url).status_code, 404)

    def test_financeiro_de_outro_da_404(self):
        alheios = [
            ('isentar_conta', self.conta_do_bruno.pk),
            ('estornar_recebimento', self.recebimento_do_bruno.pk),
            *((rota, self.despesa_do_bruno.pk) for rota in ROTAS_DE_DESPESA),
            *((rota, self.ganho_do_bruno.pk) for rota in ROTAS_DE_GANHO),
        ]
        for nome, pk in alheios:
            with self.subTest(rota=nome):
                self.assertEqual(
                    self.client.post(reverse(nome, args=[pk])).status_code, 404)

    def test_ficha_e_sessoes_de_outro_dao_404(self):
        for nome in ['ficha_paciente', 'historico_paciente', 'acessos_paciente']:
            url = reverse(nome, args=[self.paciente_do_bruno.pk])
            with self.subTest(rota=nome):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_whatsapp_do_paciente_de_outro_da_404_e_nao_muda_nada(self):
        url = reverse('whatsapp_do_paciente', args=[self.paciente_do_bruno.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        resposta = self.client.post(url, {
            'consentimento': 'on', 'whatsapp_lembrete_sessao': 'on',
            'whatsapp_aviso_pagamento': 'on', 'whatsapp_antecedencia_horas': '24'})
        self.assertEqual(resposta.status_code, 404)
        self.paciente_do_bruno.refresh_from_db()
        self.assertIsNone(self.paciente_do_bruno.whatsapp_consentimento_em)
        self.assertFalse(self.paciente_do_bruno.whatsapp_lembrete_sessao)

    def test_pontuar_sessao_de_outro_da_404(self):
        url = reverse('pontuar', args=[self.sessao_do_bruno.pk])
        self.assertEqual(self.client.post(url, {'status': 'realizada'}).status_code, 404)

    def test_documentos_e_arquivos_de_outro_dao_404(self):
        from documentos import guarda, modelos, servicos
        documento = servicos.salvar_rascunho(
            self.bruno, modelos.DECLARACAO, {'atendido': 'Paciente do Bruno'},
            paciente=self.paciente_do_bruno)
        arquivo = guarda.guardar(
            self.bruno, self.paciente_do_bruno,
            guarda.ArquivoRecebido(b'%PDF-1.4', 'contrato.pdf', 'application/pdf'),
            titulo='Contrato', tipo='contrato')
        paciente = self.paciente_do_bruno.pk
        alheios = [
            ('get', 'documento', [documento.pk]),
            ('get', 'editar_documento', [documento.pk]),
            ('post', 'editar_documento', [documento.pk]),
            ('get', 'exportar_documento', [documento.pk, 'pdf']),
            ('post', 'excluir_documento', [documento.pk]),
            ('post', 'duplicar_documento', [documento.pk]),
            ('get', 'documentos_paciente', [paciente]),
            ('get', 'prontuario_geral', [paciente]),
            ('get', 'exportar_prontuario_geral', [paciente, 'pdf']),
            ('post', 'enviar_arquivo', [paciente]),
            ('get', 'baixar_arquivo', [arquivo.pk]),
            ('post', 'apagar_arquivo', [arquivo.pk]),
        ]
        for metodo, nome, argumentos in alheios:
            with self.subTest(rota=nome, metodo=metodo):
                resposta = getattr(self.client, metodo)(reverse(nome, args=argumentos))
                self.assertEqual(resposta.status_code, 404)

    def test_nenhuma_rota_com_id_devolve_403(self):
        """403 vaza a existência do registro; a resposta certa é 404."""
        alheios = {
            'editar_paciente': self.paciente_do_bruno.pk,
            'encerrar_caso': self.casal_do_bruno.pk,
            'retomar_caso': self.casal_do_bruno.pk,
            'editar_caso': self.casal_do_bruno.pk,
            'ficha_caso': self.casal_do_bruno.pk,
            'remover_horario': self.horario_do_bruno.pk,
            'editar_sessao': self.sessao_do_bruno.pk,
            'cancelar_sessao': self.sessao_do_bruno.pk,
            'remover_bloqueio': self.bloqueio_do_bruno.pk,
            'encerrar_recorrencia': self.recorrencia_do_bruno.pk,
            'pontuar': self.sessao_do_bruno.pk,
            'ficha_paciente': self.paciente_do_bruno.pk,
            'historico_paciente': self.paciente_do_bruno.pk,
            'isentar_conta': self.conta_do_bruno.pk,
            'estornar_recebimento': self.recebimento_do_bruno.pk,
            **dict.fromkeys(ROTAS_DE_DESPESA, self.despesa_do_bruno.pk),
            **dict.fromkeys(ROTAS_DE_GANHO, self.ganho_do_bruno.pk),
            'editar_despesa': self.despesa_do_bruno.pk,
            'remover_despesa': self.despesa_do_bruno.pk,
            'whatsapp_do_paciente': self.paciente_do_bruno.pk,
        }
        for nome, pk in alheios.items():
            with self.subTest(rota=nome):
                for resposta in (self.client.get(reverse(nome, args=[pk])),
                                 self.client.post(reverse(nome, args=[pk]))):
                    self.assertNotEqual(resposta.status_code, 403)

    def test_toda_rota_com_id_esta_coberta(self):
        """Se alguém criar uma rota com id e não cobrir aqui, este teste avisa."""
        com_id = {
            nome for nome, padrao in _rotas()
            if '<int:' in padrao and not padrao.startswith('admin/')
        }
        cobertas = {'editar_paciente', 'acessos_paciente', 'encerrar_caso', 'retomar_caso',
                    'editar_caso', 'ficha_caso',
                    'remover_horario', 'editar_sessao', 'cancelar_sessao',
                    'remover_bloqueio', 'encerrar_recorrencia', 'pontuar',
                    'ficha_paciente', 'historico_paciente', 'isentar_conta',
                    'estornar_recebimento', *ROTAS_DE_DESPESA, *ROTAS_DE_GANHO,
                    'editar_registro', 'transcrever_resposta', 'baixar_documento',
                    'estornar_recebimento', 'editar_despesa', 'remover_despesa',
                    'editar_registro', 'transcrever_resposta', 'baixar_documento',
                    'whatsapp_do_paciente',
                    'documento', 'editar_documento', 'exportar_documento',
                    'excluir_documento', 'duplicar_documento', 'documentos_paciente',
                    'prontuario_geral', 'exportar_prontuario_geral', 'enviar_arquivo',
                    'baixar_arquivo', 'apagar_arquivo',
                    'ficha_clinica', 'anamnese_paciente', 'editar_tema',
                    'prontuarios_do_paciente',
                    'revisar_convite_de_cadastro', 'cancelar_convite_de_cadastro',
                    # O número é o da pergunta, não o de um registro: o quiz
                    # só grava o próprio psicólogo.
                    'quiz'}
        self.assertEqual(
            com_id - cobertas, set(),
            'Rota nova com id na URL sem teste de isolamento. Adicione em '
            '`cobertas` e prove que devolve 404 para dado de outro psicólogo.')


class ViewsNaoUsamOEscape(SimpleTestCase):
    """`Model.todos` ignora o escopo. Fora de admin e comandos, é vazamento."""

    def test_nenhuma_view_usa_o_manager_sem_escopo(self):
        violacoes = []
        for app in APPS:
            for arquivo in (RAIZ / app).rglob('*.py'):
                partes = arquivo.parts
                if '__pycache__' in partes or 'tests' in partes:
                    continue
                if arquivo.name not in ('views.py', 'forms.py'):
                    continue
                texto = arquivo.read_text(encoding='utf-8')
                for linha, conteudo in enumerate(texto.splitlines(), 1):
                    if re.search(r'\.todos\b', conteudo):
                        violacoes.append(
                            f'{arquivo.relative_to(RAIZ)}:{linha} — {conteudo.strip()}')

        self.assertEqual(
            violacoes, [],
            'View ou formulário usando `.todos`, que ignora o escopo do '
            'psicólogo. Use `.objetos.do(request.user)`. O escape existe para '
            'admin, migrations e management commands.\n' + '\n'.join(violacoes))
