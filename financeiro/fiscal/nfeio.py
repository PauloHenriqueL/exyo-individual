"""Adapter da NFE.io — o fornecedor escolhido pela P26.

Critério da escolha: **CNPJ ilimitado**. Cobrar por CNPJ inviabiliza o SaaS —
50 emitentes custariam R$ 1.895/mês na Focus Start contra R$ 265 na NFE.io
Crescimento, que cobre as ~500 notas mensais que 50 psicólogos PJ emitem
(F1, com o volume real da N9: no máximo 10 pacientes por psicólogo).

Acima de ~2.000 notas/mês a Focus Growth passa a compensar. Quando esse dia
chegar, é este arquivo que se troca — nada mais.

**Este código nunca falou com a NFE.io.** Foi escrito contra a documentação e
segue sem verificação até rodar com token real em homologação.
"""

from __future__ import annotations

from decimal import Decimal

from .base import DadosDaNota, EmissorFiscal, ErroFiscal, RespostaFiscal

BASE = 'https://api.nfe.io/v1'

# Como cada fornecedor nomeia os estados. Traduzir na fronteira é o que impede
# o vocabulário deles de vazar para o nosso domínio.
SITUACOES = {
    'Issued': 'autorizada',
    'Cancelled': 'cancelada',
    'Error': 'rejeitada',
    'None': 'processando',
    'WaitingCalculateTaxes': 'processando',
    'WaitingDefineRpsNumber': 'processando',
    'WaitingSend': 'processando',
    'WaitingSendRps': 'processando',
    'WaitingReturn': 'processando',
}


class EmissorNfeIo(EmissorFiscal):
    def __init__(self, token: str, ambiente: str = 'homologacao'):
        if not token:
            raise ErroFiscal('FISCAL_TOKEN não definido.')
        self._token = token
        self._ambiente = ambiente
        self.__sessao = None

    @property
    def _sessao(self):
        # Uma sessão por emissor, criada na primeira vez. Antes era uma nova a
        # cada acesso: o cron perdia o reaproveitamento de conexão e ia
        # acumulando socket aberto ao longo do lote.
        if self.__sessao is None:
            # Importado aqui para que o emissor falso — usado em toda a suíte e
            # em todo desenvolvimento — não exija a biblioteca.
            import requests

            self.__sessao = requests.Session()
            self.__sessao.headers.update({
                'Authorization': self._token,
                'Content-Type': 'application/json',
            })
        return self.__sessao

    def _corpo(self, dados: DadosDaNota) -> dict:
        return {
            'cityServiceCode': dados.codigo_servico,
            'description': dados.discriminacao,
            'servicesAmount': float(dados.valor),
            'issRate': float(dados.aliquota_iss / Decimal('100')),
            'issuedOn': dados.competencia.isoformat(),
            'additionalInformation': dados.referencia,
            'borrower': {
                'federalTaxNumber': ''.join(c for c in dados.tomador_cpf if c.isdigit()),
                'name': dados.tomador_nome,
                'email': dados.tomador_email,
            },
        }

    def _empresa(self, dados: DadosDaNota) -> str:
        return ''.join(c for c in dados.emitente_cnpj if c.isdigit())

    def emitir(self, dados: DadosDaNota) -> RespostaFiscal:
        # Antes de emitir, perguntar se já existe: o retry depois de um timeout
        # não pode gerar a segunda nota (F3).
        existente = self.consultar_por_referencia(dados.referencia)
        if existente:
            return existente

        try:
            resposta = self._sessao.post(
                f'{BASE}/companies/{self._empresa(dados)}/serviceinvoices',
                json=self._corpo(dados), timeout=30,
            )
            resposta.raise_for_status()
            corpo = resposta.json()
        except Exception as erro:
            raise ErroFiscal(f'Falha ao emitir: {erro}') from erro
        return self._traduzir(corpo)

    def consultar(self, id_externo: str) -> RespostaFiscal:
        empresa, nota = id_externo.split(':', 1)
        try:
            resposta = self._sessao.get(
                f'{BASE}/companies/{empresa}/serviceinvoices/{nota}', timeout=30)
            resposta.raise_for_status()
        except Exception as erro:
            raise ErroFiscal(f'Falha ao consultar: {erro}') from erro
        return self._traduzir(resposta.json(), empresa)

    def consultar_por_referencia(self, referencia: str) -> RespostaFiscal | None:
        # A NFE.io não expõe busca por referência arbitrária. Devolver `None`
        # aqui é honesto — e é por isso que o serviço, além disto, guarda o
        # `DocumentoFiscal` **antes** de chamar a API: a defesa contra
        # duplicata não pode depender só do fornecedor.
        return None

    def cancelar(self, id_externo: str, motivo: str) -> RespostaFiscal:
        empresa, nota = id_externo.split(':', 1)
        try:
            resposta = self._sessao.delete(
                f'{BASE}/companies/{empresa}/serviceinvoices/{nota}', timeout=30)
            resposta.raise_for_status()
        except Exception as erro:
            raise ErroFiscal(f'Falha ao cancelar: {erro}') from erro
        return self._traduzir(resposta.json(), empresa)

    def baixar(self, url: str) -> bytes:
        try:
            resposta = self._sessao.get(url, timeout=60)
            resposta.raise_for_status()
        except Exception as erro:
            raise ErroFiscal(f'Falha ao baixar {url}: {erro}') from erro
        return resposta.content

    def _traduzir(self, corpo: dict, empresa: str = '') -> RespostaFiscal:
        bruto = corpo.get('flowStatus') or corpo.get('status') or 'None'
        nota_id = corpo.get('id', '')
        empresa = empresa or (corpo.get('company') or {}).get('federalTaxNumber', '')
        return RespostaFiscal(
            id_externo=f'{empresa}:{nota_id}',
            situacao=SITUACOES.get(bruto, 'processando'),
            numero=str(corpo.get('number') or ''),
            link_pdf=(corpo.get('pdf') or {}).get('url', ''),
            link_xml=(corpo.get('xml') or {}).get('url', ''),
            mensagem=corpo.get('flowMessage', ''),
        )
