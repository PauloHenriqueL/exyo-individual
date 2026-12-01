"""O isolamento por linha do Postgres, atacado de propósito.

Estes testes passam quando a tentativa **falha**: SQL cru, linha em nome de
outro, papel anônimo lendo dado clínico. A suíte conecta com o papel dono, que
ignora RLS; cada teste desce para o papel da requisição, como o middleware.
"""

from contextlib import contextmanager
from unittest import mock

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import ProgrammingError, connection, transaction
from django.db.utils import InternalError
from django.http import HttpResponse
from django.test import RequestFactory, TestCase

from core import db
from core.middleware import PapelDoBancoMiddleware
from core.models import ModeloDoPsicologo
from core.rls import PAPEL_APLICACAO, PAPEL_WEB
from pacientes.models import Grupo, Paciente

Psicologo = get_user_model()


@contextmanager
def como(papel, psicologo=None):
    """O que o middleware faz por requisição, para o SQL do teste."""
    with transaction.atomic():
        if papel == PAPEL_WEB:
            db.assumir_papel_da_web()
        else:
            db._assumir(PAPEL_APLICACAO, str(psicologo.pk) if psicologo else '')
        yield
        db.devolver_papel()


def consultar(sql, parametros=None):
    with connection.cursor() as cursor:
        cursor.execute(sql, parametros)
        return cursor.fetchall() if cursor.description else cursor.rowcount


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        cls.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        cls.dela = Paciente.todos.create(psicologo=cls.ana, nome_completo='Da Ana')
        cls.dele = Paciente.todos.create(psicologo=cls.bruno, nome_completo='Do Bruno')


class SqlCru(Base):
    def test_so_devolve_as_linhas_do_dono(self):
        with como(PAPEL_APLICACAO, self.ana):
            nomes = consultar('SELECT nome_completo FROM paciente')
        self.assertEqual(nomes, [('Da Ana',)])

    def test_sem_dono_declarado_nao_volta_nada(self):
        """Negar por omissão: esquecer de dizer quem é não devolve tudo."""
        with como(PAPEL_APLICACAO):
            self.assertEqual(consultar('SELECT count(*) FROM paciente'), [(0,)])

    def test_vale_para_as_tabelas_do_caso_e_do_financeiro(self):
        with como(PAPEL_APLICACAO, self.ana):
            for tabela in ('caso', 'participacao', 'condicao_de_cobranca'):
                with self.subTest(tabela=tabela):
                    self.assertEqual(consultar(f'SELECT count(*) FROM {tabela}'), [(1,)])

    def test_nao_insere_linha_em_nome_de_outro(self):
        with self.assertRaises((ProgrammingError, InternalError)), como(PAPEL_APLICACAO, self.ana):
            consultar(
                "INSERT INTO grupo (psicologo_id, nome, criado_em, atualizado_em) "
                "VALUES (%s, 'Infiltrado', now(), now())", [self.bruno.pk])
        self.assertFalse(Grupo.todos.filter(nome='Infiltrado').exists())

    def test_nao_altera_nem_apaga_linha_de_outro(self):
        with como(PAPEL_APLICACAO, self.ana):
            self.assertEqual(consultar(
                "UPDATE paciente SET nome_completo = 'Roubado' WHERE id = %s",
                [self.dele.pk]), 0)
            self.assertEqual(consultar(
                'DELETE FROM responsavel_legal WHERE psicologo_id = %s', [self.bruno.pk]), 0)
        self.dele.refresh_from_db()
        self.assertEqual(self.dele.nome_completo, 'Do Bruno')

    def test_o_orm_sem_escopo_tambem_fica_preso_ao_dono(self):
        """`Model.todos` ignora o escopo em Python; o banco não deixa passar."""
        with como(PAPEL_APLICACAO, self.ana):
            self.assertEqual(list(Paciente.todos.all()), [self.dela])

    def test_o_proprio_cadastro_e_o_unico_que_a_requisicao_ve(self):
        with como(PAPEL_APLICACAO, self.ana):
            self.assertEqual(consultar('SELECT email FROM psicologo'), [('ana@exemplo.com',)])

    def test_a_requisicao_autenticada_nao_le_a_tabela_de_sessao(self):
        """Ler a sessão dos outros é se passar por eles."""
        with self.assertRaises(ProgrammingError), como(PAPEL_APLICACAO, self.ana):
            consultar('SELECT session_key FROM django_session')

    def test_a_tabela_do_irpf_e_so_leitura(self):
        with como(PAPEL_APLICACAO, self.ana):
            self.assertGreater(consultar('SELECT count(*) FROM faixa_irpf')[0][0], 0)
        with self.assertRaises(ProgrammingError), como(PAPEL_APLICACAO, self.ana):
            consultar('DELETE FROM faixa_irpf')


class PapelDaWeb(Base):
    def test_le_o_login(self):
        with como(PAPEL_WEB):
            self.assertEqual(consultar('SELECT count(*) FROM psicologo'), [(2,)])

    def test_nao_le_nenhuma_tabela_de_dominio(self):
        for modelo in apps.get_models():
            tabela = modelo._meta.db_table
            # O convite de cadastro é a única fresta do anônimo, e ela é de
            # uma linha: está atacada em `test_convite.py`.
            if not issubclass(modelo, ModeloDoPsicologo) or tabela == 'convite_de_cadastro':
                continue
            with self.subTest(tabela=tabela):
                with self.assertRaises(ProgrammingError), como(PAPEL_WEB):
                    consultar(f'SELECT count(*) FROM {tabela}')


class TodaTabelaDeDominioEstaTrancada(TestCase):
    def test_model_com_dono_tem_policy_forcada(self):
        """Se alguém criar um model de tenant e esquecer a migration de RLS,
        este teste avisa — com o nome da tabela."""
        estado = dict(consultar(
            "SELECT c.relname, c.relrowsecurity AND c.relforcerowsecurity "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relkind = 'r'"))
        com_policy = {linha[0] for linha in consultar('SELECT tablename FROM pg_policies')}

        sem_tranca = [
            m._meta.db_table for m in apps.get_models()
            if issubclass(m, ModeloDoPsicologo)
            and not (estado.get(m._meta.db_table) and m._meta.db_table in com_policy)
        ]
        self.assertEqual(
            sem_tranca, [],
            'Tabela de domínio sem isolamento por linha. Adicione-a à migration '
            '`*_rls.py` do app com `rls.operacoes(...)`.')

    def test_a_tabela_do_psicologo_tambem(self):
        self.assertEqual(consultar(
            "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class "
            "WHERE relname = 'psicologo'"), [(True,)])

    def test_os_papeis_da_requisicao_nao_ignoram_rls(self):
        papeis = dict((nome, (ignora, herda)) for nome, ignora, herda in consultar(
            'SELECT rolname, rolbypassrls OR rolsuper, rolinherit FROM pg_roles '
            'WHERE rolname IN (%s, %s)', [PAPEL_APLICACAO, PAPEL_WEB]))
        self.assertFalse(papeis[PAPEL_APLICACAO][0])
        self.assertEqual(papeis[PAPEL_WEB], (False, False),
                         'exyo_web precisa ser NOINHERIT: pode virar exyo_app, não ser.')


class Middleware(Base):
    """O papel acompanha quem está logado, e não sobra para depois."""

    def _pedir(self, caminho, usuario=None, resposta=None):
        pedido = RequestFactory().get(caminho)
        pedido.user = usuario or AnonymousUser()
        visto = {}

        def view(_pedido):
            visto['papel'] = db.papel_atual()
            visto['pacientes'] = (
                consultar('SELECT count(*) FROM paciente')[0][0]
                if usuario and visto['papel'] == PAPEL_APLICACAO else None)
            return resposta() if resposta else HttpResponse()

        PapelDoBancoMiddleware(view)(pedido)
        return visto

    def test_anonimo_corre_como_web(self):
        self.assertEqual(self._pedir('/entrar/')['papel'], PAPEL_WEB)

    def test_autenticado_corre_como_aplicacao_e_ve_so_o_seu(self):
        visto = self._pedir('/', self.ana)
        self.assertEqual((visto['papel'], visto['pacientes']), (PAPEL_APLICACAO, 1))

    def test_telas_de_autenticacao_correm_como_web_mesmo_logado(self):
        self.assertEqual(self._pedir('/sair/', self.ana)['papel'], PAPEL_WEB)

    def test_rota_inexistente_nao_ganha_escopo(self):
        self.assertEqual(self._pedir('/nao-existe/', self.ana)['papel'], PAPEL_WEB)

    def test_o_papel_nao_sobra_depois_da_requisicao(self):
        antes = db.papel_atual()
        self._pedir('/', self.ana)
        self.assertEqual(db.papel_atual(), antes)
        self.assertEqual(Paciente.todos.count(), 2)

    def test_requisicao_que_quebra_nao_deixa_escrita_pela_metade(self):
        def quebrar():
            Grupo.todos.create(psicologo=self.ana, nome='Pela metade')
            return HttpResponse(status=500)

        self._pedir('/', self.ana, resposta=quebrar)
        self.assertFalse(Grupo.todos.filter(nome='Pela metade').exists())

    def test_fora_de_transacao_o_papel_se_recusa_a_mudar(self):
        """Em autocommit o `SET LOCAL` morreria no ponto e vírgula, em silêncio."""
        with mock.patch.object(connection, 'get_autocommit', return_value=True):
            with self.assertRaises(db.ForaDeTransacao):
                db.assumir_papel_da_web()
