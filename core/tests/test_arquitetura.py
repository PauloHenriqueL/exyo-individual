"""Testes que protegem decisões de arquitetura, não comportamento de tela.

Se um destes falhar, alguém cruzou uma fronteira que o projeto decidiu manter.
"""

import ast
from pathlib import Path

from django.test import SimpleTestCase

RAIZ = Path(__file__).resolve().parent.parent.parent

# P2 + P23 + P41: contas ← pacientes ← {prontuario, agenda ← financeiro} ← painel.
# A chave é o app; o valor é o que ele NÃO pode importar.
# `prontuario` reusa `pacientes` e é uma folha independente da agenda/financeiro
# (P41): só `painel` o compõe. `painel` é o topo: importa todos, ninguém importa
# ele.
PROIBIDO = {
    'core': {'auditoria', 'contas', 'assinaturas', 'pacientes', 'prontuario', 'agenda',
             'financeiro', 'lembretes', 'painel'},
    # `auditoria` só conhece `core`: a trilha guarda rótulos e números, não
    # chaves estrangeiras, justamente para não depender de domínio nenhum.
    'auditoria': {'contas', 'assinaturas', 'pacientes', 'prontuario', 'agenda',
                  'financeiro', 'lembretes', 'painel'},
    'contas': {'assinaturas', 'pacientes', 'prontuario', 'agenda', 'financeiro',
               'lembretes', 'painel'},
    # `assinaturas` não toca dado clínico: só conhece `core`, `auditoria` e
    # `contas`, e nenhum app de domínio o importa.
    'assinaturas': {'pacientes', 'prontuario', 'agenda', 'financeiro', 'lembretes', 'painel'},
    'pacientes': {'assinaturas', 'prontuario', 'agenda', 'financeiro', 'lembretes', 'painel'},
    'prontuario': {'assinaturas', 'agenda', 'financeiro', 'lembretes', 'painel'},
    'agenda': {'assinaturas', 'prontuario', 'financeiro', 'lembretes', 'painel'},
    'financeiro': {'assinaturas', 'prontuario', 'lembretes', 'painel'},
    # `lembretes` lê a agenda e o financeiro para saber o que avisar; só o
    # `painel` pode importá-lo.
    'lembretes': {'assinaturas', 'prontuario', 'painel'},
    'painel': set(),
}

# `documentos` lê o prontuário e a agenda para montar o que se entrega; não
# enxerga o financeiro, e só o `painel` o importa.
PROIBIDO['documentos'] = {'financeiro', 'painel'}
PROIBIDO['documentos'].add('assinaturas')
for _app in ('core', 'auditoria', 'contas', 'assinaturas', 'pacientes', 'prontuario',
             'agenda', 'financeiro', 'lembretes'):
    PROIBIDO[_app].add('documentos')


def _modulos_importados(arquivo: Path) -> set[str]:
    arvore = ast.parse(arquivo.read_text(encoding='utf-8'), filename=str(arquivo))
    saida = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            saida.update(a.name.split('.')[0] for a in no.names)
        elif isinstance(no, ast.ImportFrom) and no.level == 0 and no.module:
            saida.add(no.module.split('.')[0])
    return saida


class DependenciaEntreApps(SimpleTestCase):
    def test_nenhum_app_importa_o_que_nao_deve(self):
        # `testes_integrados/` fica de fora: não é app, e existe justamente
        # para hospedar teste que precisa enxergar mais de um domínio.
        violacoes = []
        for app, proibidos in PROIBIDO.items():
            for arquivo in (RAIZ / app).rglob('*.py'):
                if '__pycache__' in arquivo.parts:
                    continue
                for importado in _modulos_importados(arquivo) & proibidos:
                    violacoes.append(
                        f'{arquivo.relative_to(RAIZ)} importa "{importado}"'
                    )

        self.assertEqual(
            violacoes, [],
            'Fronteira de app violada. A direção permitida é '
            'contas ← pacientes ← agenda ← financeiro ← painel. Para apontar '
            'de um app '
            'para outro na direção proibida, use referência textual '
            "(ForeignKey('financeiro.ContaAReceber')) em vez de import.\n"
            + '\n'.join(violacoes)
        )

    def test_core_nao_tem_model_concreto(self):
        """P2: `core` guarda bases abstratas e utilidades, nunca tabela."""
        from django.apps import apps
        concretos = [
            m.__name__ for m in apps.get_app_config('core').get_models()
        ]
        self.assertEqual(
            concretos, [],
            f'`core` não deve ter model concreto, mas tem: {concretos}'
        )


class ConfiguracaoNaoSabotaASuite(SimpleTestCase):
    """O CI roda com DEBUG=False, e é lá que a configuração morde.

    Este teste existe porque o primeiro push reprovou com 89 falhas e 69 erros
    de uma causa só: `SECURE_SSL_REDIRECT` ligado fazia o cliente de teste
    receber 301 em toda rota. Localmente ninguém via, porque o `.env` de
    desenvolvimento tem DEBUG=True.
    """

    def test_a_suite_nao_roda_com_redirecionamento_para_https(self):
        from django.conf import settings
        self.assertFalse(
            getattr(settings, 'SECURE_SSL_REDIRECT', False),
            'Com SECURE_SSL_REDIRECT ligado, toda rota responde 301 ao cliente '
            'de teste. Ajuste a condição em settings.py para excluir '
            'RODANDO_TESTES.')

    def test_a_suite_nunca_fala_com_servico_externo(self):
        """Integração ligada por engano no CI escreveria em produção."""
        from django.conf import settings
        self.assertFalse(settings.GOOGLE_AGENDA_ATIVO)
        self.assertFalse(settings.FISCAL_ATIVO)
        self.assertFalse(settings.WHATSAPP_ATIVO)
        self.assertTrue(
            settings.WHATSAPP_SIMULADO,
            'Com o WhatsApp fora do modo simulado, a suíte mandaria mensagem '
            'ao celular de gente de verdade.')

    def test_email_de_teste_nao_sai_da_maquina(self):
        from django.conf import settings
        self.assertEqual(
            settings.EMAIL_BACKEND,
            'django.core.mail.backends.locmem.EmailBackend',
            'O runner do Django troca o backend por locmem; se isto falhar, '
            'algo sobrescreveu a configuração e a suíte pode mandar e-mail de '
            'verdade para paciente.')
