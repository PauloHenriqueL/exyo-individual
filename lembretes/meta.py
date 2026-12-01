"""WhatsApp Cloud API (Meta) — a fronteira com o mundo de fora.

É o único arquivo do sistema que conhece a Meta. O motor pede "envie este
modelo a este número"; aqui não se sabe o que é paciente, sessão ou conta.

Duas garantias:

- **Modo simulado é o padrão** (`settings.WHATSAPP_SIMULADO`). Sem
  `WHATSAPP_ATIVO` e credenciais, nenhuma conexão é aberta: o envio é anotado
  no log e devolvido como feito. A suíte roda sempre assim.
- **Erro da Meta nunca sobe como exceção.** Toda falha vira `Envio(ok=False)`,
  para o cron seguir com os demais. `urllib` da biblioteca padrão, com tempo
  limite: uma dependência a menos, e um envio preso não segura o disparo.
"""

import json
import logging
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from django.conf import settings

registro = logging.getLogger(__name__)

TEMPO_LIMITE = 10  # segundos


@dataclass
class Envio:
    """O resultado de uma tentativa, para decidir sem tratar exceção."""

    ok: bool
    simulado: bool
    id_mensagem: str = ''
    erro: str = ''


def _digitos(telefone: str) -> str:
    return re.sub(r'\D', '', telefone or '')


def normalizar_numero(telefone: str) -> str:
    """Só dígitos, com `+55` e DDD, como a Meta exige. Vazio se não há número."""
    digitos = _digitos(telefone)
    if not digitos:
        return ''
    if not digitos.startswith('55'):
        digitos = '55' + digitos
    return '+' + digitos


def _nucleo(telefone: str) -> str:
    """DDD + os oito dígitos finais: o que não muda entre as grafias.

    O número que a Meta devolve no webhook às vezes vem sem o 9 que o Brasil
    acrescentou aos celulares, e o cadastro pode tê-lo guardado com ou sem.
    """
    digitos = _digitos(telefone)
    if digitos.startswith('55'):
        digitos = digitos[2:]
    ddd, resto = digitos[:2], digitos[2:]
    if len(resto) == 9 and resto.startswith('9'):
        resto = resto[1:]
    return ddd + resto


def mesmo_numero(a: str, b: str) -> bool:
    """O mesmo telefone, com ou sem o `+55` e o nono dígito."""
    nucleo = _nucleo(a)
    return bool(nucleo) and nucleo == _nucleo(b)


def enviar_modelo(telefone: str, modelo: str, variaveis: list) -> Envio:
    """Envia um modelo aprovado (`pt_BR`), preenchendo `{{1}}, {{2}}…` na ordem.

    Modelo é o que a Meta aceita fora da janela de 24 horas — todo lembrete
    que o sistema dispara por conta própria. Os botões Sim/Não, quando
    existem, fazem parte do modelo aprovado e não entram aqui.
    """
    return _enviar(telefone, modelo, {
        'type': 'template',
        'template': {
            'name': modelo,
            'language': {'code': 'pt_BR'},
            'components': [{
                'type': 'body',
                'parameters': [{'type': 'text', 'text': str(v)} for v in variaveis],
            }],
        },
    })


def enviar_texto(telefone: str, texto: str) -> Envio:
    """Texto livre: a Meta só aceita dentro das 24 horas seguintes a uma
    mensagem de quem recebe. Serve à resposta de cortesia ao Sim/Não."""
    return _enviar(telefone, 'texto', {'type': 'text', 'text': {'body': texto}})


def _enviar(telefone: str, rotulo: str, conteudo: dict) -> Envio:
    simulado = settings.WHATSAPP_SIMULADO
    destino = normalizar_numero(telefone)
    if not destino:
        return Envio(ok=False, simulado=simulado, erro='sem número de WhatsApp')
    if simulado:
        # Sem o número: log não guarda telefone de paciente.
        registro.info('WhatsApp simulado: enviaria "%s"', rotulo)
        return Envio(ok=True, simulado=True)

    requisicao = urllib.request.Request(
        f'https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}'
        f'/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages',
        data=json.dumps(
            {'messaging_product': 'whatsapp', 'to': destino, **conteudo}).encode(),
        method='POST',
        headers={'Authorization': f'Bearer {settings.WHATSAPP_TOKEN}',
                 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(requisicao, timeout=TEMPO_LIMITE) as resposta:
            dados = json.loads(resposta.read().decode())
    except urllib.error.HTTPError as erro:
        detalhe = _detalhe_do_erro(erro)
    except (OSError, ValueError) as erro:  # rede, tempo limite ou resposta ilegível
        detalhe = str(erro)
    else:
        return Envio(ok=True, simulado=False,
                     id_mensagem=(dados.get('messages') or [{}])[0].get('id', ''))
    registro.warning('WhatsApp: "%s" não saiu (%s)', rotulo, detalhe)
    return Envio(ok=False, simulado=False, erro=detalhe)


def _detalhe_do_erro(erro: urllib.error.HTTPError) -> str:
    """Código e mensagem da Meta ("131042: …"), que é por onde se diagnostica."""
    try:
        meta = json.loads(erro.read().decode()).get('error', {})
    except ValueError:
        meta = {}
    return f"{meta.get('code', erro.code)}: {meta.get('message', erro.reason)}"
