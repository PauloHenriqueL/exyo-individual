"""Conversa com a API do Asaas (v3). Só o que a assinatura usa.

O caminho escolhido é o da **assinatura com fatura hospedada**: o Exyo cria o
cliente e a assinatura mensal, e manda o psicólogo para a fatura da primeira
cobrança (`invoiceUrl`), onde ele paga com cartão ou PIX na página do Asaas.
Dado de cartão nunca passa pelo Exyo. No cartão, o Asaas guarda o cartão
usado na primeira fatura e cobra as seguintes sozinho; no PIX, o Asaas manda
a cobrança de cada mês por e-mail (o PIX Automático dele ainda não é usado).

`ASAAS_URL` nasce apontando para o sandbox; produção é trocar a URL e a chave
no ambiente.
"""

import requests
from django.conf import settings

TIPO_DE_COBRANCA = {'cartao': 'CREDIT_CARD', 'pix_automatico': 'PIX'}


class ErroDoAsaas(Exception):
    """O Asaas recusou o pedido ou não respondeu. A mensagem vai para a tela."""


def ligado() -> bool:
    return bool(settings.ASAAS_API_KEY)


def _chamar(metodo: str, caminho: str, corpo: dict | None = None, params: dict | None = None) -> dict:
    try:
        resposta = requests.request(
            metodo, settings.ASAAS_URL.rstrip('/') + caminho, json=corpo, params=params,
            headers={'access_token': settings.ASAAS_API_KEY, 'User-Agent': 'exyo-individual',
                     'Content-Type': 'application/json'},
            timeout=20)
    except requests.RequestException as erro:
        raise ErroDoAsaas('Não foi possível falar com o Asaas agora. Tente de novo em instantes.') from erro
    try:
        dados = resposta.json()
    except ValueError:
        dados = {}
    if resposta.status_code >= 400:
        erros = dados.get('errors') or []
        descricao = erros[0].get('description') if erros else f'HTTP {resposta.status_code}'
        raise ErroDoAsaas(f'O Asaas recusou o pedido: {descricao}')
    return dados


def criar_cliente(*, nome: str, cpf: str, email: str, referencia: str) -> str:
    dados = _chamar('POST', '/customers', {
        'name': nome, 'cpfCnpj': ''.join(c for c in cpf if c.isdigit()), 'email': email,
        'externalReference': referencia})
    return dados['id']


def criar_assinatura(*, cliente: str, meio: str, valor, vencimento, referencia: str, descricao: str) -> dict:
    return _chamar('POST', '/subscriptions', {
        'customer': cliente, 'billingType': TIPO_DE_COBRANCA[meio], 'value': float(valor),
        'nextDueDate': vencimento.isoformat(), 'cycle': 'MONTHLY',
        'description': descricao, 'externalReference': referencia})


def primeira_cobranca(id_da_assinatura: str) -> dict:
    dados = _chamar('GET', f'/subscriptions/{id_da_assinatura}/payments', params={'limit': 1})
    cobrancas = dados.get('data') or []
    if not cobrancas:
        raise ErroDoAsaas('O Asaas ainda não gerou a primeira cobrança. Tente de novo em instantes.')
    return cobrancas[0]


def buscar_assinatura(id_da_assinatura: str) -> dict:
    return _chamar('GET', f'/subscriptions/{id_da_assinatura}')


def cancelar_assinatura(id_da_assinatura: str) -> None:
    _chamar('DELETE', f'/subscriptions/{id_da_assinatura}')
