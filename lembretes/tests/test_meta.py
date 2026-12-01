"""O adaptador da Meta. Nenhum teste toca a rede: `urlopen` é sempre simulado.

Os dois lados que importam: desligado, não abre conexão nenhuma; ligado, monta
o corpo exato, devolve o id da mensagem, e erro da Meta não sobe — vira
`Envio(ok=False)`.
"""

import io
import json
import urllib.error
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from lembretes import meta

from .base import sem_rede


class Normalizacao(SimpleTestCase):
    def test_poe_55_com_ddd_e_so_digitos(self):
        self.assertEqual(meta.normalizar_numero('(31) 98888-7777'), '+5531988887777')
        self.assertEqual(meta.normalizar_numero('+55 31 98888-7777'), '+5531988887777')

    def test_sem_numero_e_vazio(self):
        self.assertEqual(meta.normalizar_numero(''), '')
        self.assertEqual(meta.normalizar_numero(None), '')


class MesmoNumero(SimpleTestCase):
    """O nono dígito, que vai e vem no celular brasileiro, não separa o mesmo telefone."""

    def test_com_e_sem_o_nono_digito_sao_o_mesmo(self):
        self.assertTrue(meta.mesmo_numero('+55 31 99999-0000', '553199990000'))
        self.assertTrue(meta.mesmo_numero('5531999990000', '31999990000'))

    def test_numeros_diferentes_nao_casam(self):
        self.assertFalse(meta.mesmo_numero('5531999990000', '5531988887777'))
        self.assertFalse(meta.mesmo_numero('', '5531999990000'))
        self.assertFalse(meta.mesmo_numero('', ''))


class Desligado(SimpleTestCase):
    """Sem `override_settings`: é a configuração com que a suíte roda."""

    def test_a_suite_roda_com_o_envio_desligado(self):
        self.assertFalse(settings.WHATSAPP_ATIVO)
        self.assertTrue(settings.WHATSAPP_SIMULADO)

    def test_nenhuma_chamada_de_rede_e_tentada(self):
        with sem_rede() as tentativas:
            modelo = meta.enviar_modelo('31988887777', 'resumo_da_agenda', ['Ana', '2 sessões', '08:00'])
            texto = meta.enviar_texto('31988887777', 'Agradecemos sua confirmação!')
        for envio in (modelo, texto):
            self.assertTrue(envio.ok)
            self.assertTrue(envio.simulado)
            self.assertEqual(envio.id_mensagem, '')
        for tentativa in tentativas:
            tentativa.assert_not_called()

    def test_o_log_do_simulado_nao_guarda_o_telefone(self):
        with self.assertLogs('lembretes.meta', level='INFO') as logs:
            meta.enviar_modelo('31988887777', 'lembrete_compromisso', ['João'])
        self.assertNotIn('988887777', ' '.join(logs.output))
        self.assertNotIn('João', ' '.join(logs.output))

    def test_sem_numero_falha_sem_enviar(self):
        envio = meta.enviar_modelo('', 'resumo_da_agenda', ['Ana'])
        self.assertFalse(envio.ok)
        self.assertIn('número', envio.erro)

    @override_settings(WHATSAPP_ATIVO=True, WHATSAPP_SIMULADO=True)
    def test_ligado_mas_sem_credencial_continua_simulado(self):
        with sem_rede() as tentativas:
            self.assertTrue(meta.enviar_modelo('31988887777', 'aviso_pagamento', ['João']).simulado)
        tentativas[0].assert_not_called()


def _resposta_da_meta(corpo: dict) -> mock.MagicMock:
    resposta = mock.MagicMock()
    resposta.read.return_value = json.dumps(corpo).encode()
    contexto = mock.MagicMock()
    contexto.__enter__.return_value = resposta
    return contexto


@override_settings(WHATSAPP_SIMULADO=False, WHATSAPP_TOKEN='token-de-teste',
                   WHATSAPP_PHONE_NUMBER_ID='1234567890', WHATSAPP_API_VERSION='v26.0')
class Ligado(SimpleTestCase):
    def _enviar(self, funcao, *argumentos):
        capturado = {}

        def urlopen(requisicao, timeout=None):
            capturado.update(
                url=requisicao.full_url, autorizacao=requisicao.get_header('Authorization'),
                corpo=json.loads(requisicao.data.decode()), timeout=timeout)
            return _resposta_da_meta({'messages': [{'id': 'wamid.ABC'}]})

        with mock.patch('lembretes.meta.urllib.request.urlopen', side_effect=urlopen):
            return funcao(*argumentos), capturado

    def test_modelo_monta_o_corpo_certo_e_devolve_o_id(self):
        envio, capturado = self._enviar(
            meta.enviar_modelo, '(31) 98888-7777', 'resumo_da_agenda', ['Ana', 5, '08:00'])

        self.assertTrue(envio.ok)
        self.assertFalse(envio.simulado)
        self.assertEqual(envio.id_mensagem, 'wamid.ABC')
        self.assertEqual(capturado['url'],
                         'https://graph.facebook.com/v26.0/1234567890/messages')
        self.assertEqual(capturado['autorizacao'], 'Bearer token-de-teste')
        self.assertEqual(capturado['timeout'], meta.TEMPO_LIMITE)
        corpo = capturado['corpo']
        self.assertEqual(corpo['messaging_product'], 'whatsapp')
        self.assertEqual(corpo['to'], '+5531988887777')
        self.assertEqual(corpo['type'], 'template')
        self.assertEqual(corpo['template']['name'], 'resumo_da_agenda')
        self.assertEqual(corpo['template']['language']['code'], 'pt_BR')
        parametros = corpo['template']['components'][0]['parameters']
        self.assertEqual([p['text'] for p in parametros], ['Ana', '5', '08:00'])

    def test_texto_livre_vai_como_texto(self):
        envio, capturado = self._enviar(meta.enviar_texto, '31988887777', 'Agradecemos!')
        self.assertTrue(envio.ok)
        self.assertEqual(capturado['corpo']['type'], 'text')
        self.assertEqual(capturado['corpo']['text'], {'body': 'Agradecemos!'})

    def test_erro_da_meta_nao_sobe_e_vira_envio_falho(self):
        erro = urllib.error.HTTPError(
            url='x', code=400, msg='Bad Request', hdrs=None,
            fp=io.BytesIO(json.dumps(
                {'error': {'code': 131042, 'message': 'falta cartão'}}).encode()))
        with mock.patch('lembretes.meta.urllib.request.urlopen', side_effect=erro), \
                self.assertLogs('lembretes.meta', level='WARNING'):
            envio = meta.enviar_modelo('31988887777', 'resumo_da_agenda', ['Ana'])
        self.assertFalse(envio.ok)
        self.assertFalse(envio.simulado)
        self.assertIn('131042', envio.erro)

    def test_erro_sem_corpo_legivel_usa_o_codigo_http(self):
        erro = urllib.error.HTTPError(
            url='x', code=502, msg='Bad Gateway', hdrs=None, fp=io.BytesIO(b'<html>'))
        with mock.patch('lembretes.meta.urllib.request.urlopen', side_effect=erro), \
                self.assertLogs('lembretes.meta', level='WARNING'):
            envio = meta.enviar_modelo('31988887777', 'resumo_da_agenda', ['Ana'])
        self.assertEqual(envio.erro, '502: Bad Gateway')

    def test_rede_fora_do_ar_tambem_nao_sobe(self):
        for falha in (urllib.error.URLError('sem rota'), TimeoutError('demorou')):
            with self.subTest(falha=falha), \
                    mock.patch('lembretes.meta.urllib.request.urlopen', side_effect=falha), \
                    self.assertLogs('lembretes.meta', level='WARNING'):
                self.assertFalse(meta.enviar_modelo('31988887777', 'x', ['Ana']).ok)
