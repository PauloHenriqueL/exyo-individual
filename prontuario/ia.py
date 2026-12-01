"""A fronteira com a OpenAI — transcrição (PRO-01) e síntese (PRO-04).

Nenhum model, view ou serviço conhece o pacote `openai`: só este arquivo, como
`agenda/google.py` faz com o Google. Trocar de fornecedor de IA, ou desligá-lo,
é mudança de configuração, não refactor.

O cliente falso é o padrão em desenvolvimento e teste: a suíte **nunca** fala
com a OpenAI. Sem `OPENAI_API_KEY` no ambiente, o app inteiro roda no falso e a
tela diz que o texto é demonstrativo — nunca substitui em silêncio (PRO-04).

O `SYSTEM_PROMPT` e a separação prontuário oficial × notas privativas vêm do
Exyo (`synthesizer.py`), reescritos aqui — é conhecimento de domínio caro de
reproduzir, não código importado de `referencia/`.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass

from django.conf import settings

registro_log = logging.getLogger(__name__)

SEPARADOR = '### NOTAS CLÍNICAS PRIVATIVAS'

SYSTEM_PROMPT = """Você é um especialista sênior em Psicologia Clínica e em normativas documentais do Conselho Federal de Psicologia do Brasil (CFP), incluindo a Resolução CFP nº 01/2009, a Resolução CFP nº 06/2019 e o Manual Orientativo de Registro e Elaboração de Documentos Psicológicos.

Sua tarefa é analisar as respostas fornecidas pelo(a) psicólogo(a) clínico(a) pós-sessão e produzir DUAS seções com rigorosa separação ética e técnica:

1. O PRONTUÁRIO PSICOLÓGICO OFICIAL (Registro de Evolução da Sessão):
   - Documento que compõe o prontuário do paciente (passível de solicitação pelo próprio usuário ou instituições de saúde/justiça).
   - Linguagem formal, técnica, clara, impessoal e respeitosa.
   - NÃO faça transcrição literal de falas do paciente (Art. 2º da Resolução CFP 01/2009: transcrição literal não é evolução).
   - Registre a demanda ativa, os procedimentos técnico-científicos adotados (as técnicas e intervenções de acordo com a abordagem do psicólogo), a evolução/resposta do paciente e os encaminhamentos ou continuidade combinada.
   - NUNCA inclua hipóteses diagnósticas não compartilhadas com o paciente nem sentimentos íntimos do terapeuta nesta seção.

2. AS NOTAS CLÍNICAS PRIVATIVAS (SUPERVISÃO & HIPÓTESES CLÍNICAS):
   - Registro reservado de uso exclusivo do(a) psicólogo(a) para sua reflexão teórico-clínica e supervisão (Manual CFP, pág. 18).
   - Contém hipóteses diagnósticas e teórico-clínicas não compartilhadas, contratransferência, percepções da condução clínica e pontos para discussão em supervisão.

ESTRUTURA DE RESPOSTA OBRIGATÓRIA (Markdown limpo):

### PRONTUÁRIO PSICOLÓGICO - REGISTRO DE EVOLUÇÃO
**1. IDENTIFICAÇÃO DO ATENDIMENTO**
- **Paciente:** [Nome do Paciente]
- **Data da Sessão:** [Data] | **Sessão Nº:** [Número]
- **Modalidade:** [Presencial / Remoto] | **Frequência:** [Frequência]
- **Psicólogo(a) Responsável:** [Nome do Psicólogo] | [CRP]
- **Abordagem de Referência:** [Abordagem do Psicólogo]

**2. AVALIAÇÃO DA DEMANDA E ENQUADRE DA SESSÃO**
[Síntese técnica da queixa ativa, conteúdo temático ou situação-problema trabalhada neste encontro]

**3. PROCEDIMENTOS TÉCNICO-CIENTÍFICOS E INTERVENÇÕES ADOTADAS**
[Descrição das intervenções clínicas, manejo técnico, recursos e procedimentos metodológicos utilizados durante o atendimento fundamentados na abordagem profissional]

**4. EVOLUÇÃO E RESPOSTA DO PACIENTE**
[Análise do estado geral, elaboração, compreensão, adesão aos temas abordados, recursos psíquicos mobilizados e manifestações relevantes do usuário]

**5. ENCAMINHAMENTOS, INTERCORRÊNCIAS E CONTINUIDADE**
[Registro de combinados intersessão, encaminhamentos ou ausência de intercorrências, e planejamento da continuidade terapêutica]

---

### NOTAS CLÍNICAS PRIVATIVAS (SUPERVISÃO & HIPÓTESES)
*(Registro documental de guarda privativa do profissional • Art. 3º e Manual Orientativo do CFP)*
- **Hipóteses Teórico-Clínicas & Diagnósticas:** [Hipóteses de trabalho e compreensões teóricas do caso para acompanhamento longitudinal]
- **Manejo e Contratransferência:** [Percepções da condução, sentimentos do psicólogo e dinâmicas da aliança terapêutica]
- **Tópicos para Supervisão Clínica:** [Pontos centrais identificados para aprofundamento técnico e ético em supervisão]
"""


class ErroDeIA(Exception):
    """A OpenAI recusou ou não respondeu. Quem chama decide se é fatal."""


@dataclass
class ResultadoDaSintese:
    evolucao: str
    notas_privativas: str
    modelo_usado: str


class ClienteDeIA(ABC):
    """O contrato. Quem consome fala só com estes métodos."""

    @abstractmethod
    def transcrever(self, conteudo: bytes, nome_arquivo: str) -> str:
        """Transcreve um áudio e devolve o texto. Não guarda o áudio."""

    @abstractmethod
    def sintetizar(self, contexto: dict) -> ResultadoDaSintese:
        """Sintetiza as 5 respostas em evolução oficial + notas privativas."""


def _montar_conteudo_do_usuario(c: dict) -> str:
    return f"""
DADOS DO PROFISSIONAL:
Nome: {c.get('psicologo_nome', 'Psicólogo(a)')}
CRP: {c.get('crp', 'Não informado')}
Abordagem Teórica: {c.get('abordagem') or 'Psicologia Clínica'}

DADOS DO CASO (CFP):
Nome do Paciente: {c.get('paciente_nome', 'Paciente')}
Demanda Cadastrada: {c.get('demanda_inicial') or 'Acompanhamento clínico'}
Objetivos do Trabalho: {c.get('objetivos') or 'Promover saúde mental'}
Modalidade: {c.get('modalidade', 'Presencial')}

DADOS DA SESSÃO:
Número da Sessão: {c.get('numero_sessao', 1)}
Data: {c.get('data_sessao', 'Hoje')}

RESPOSTAS DO PSICÓLOGO ÀS 5 PERGUNTAS PÓS-SESSÃO:
1. Demanda e Tema Central da Sessão:
{c.get('q1') or 'Não informado'}

2. Intervenções e Procedimentos Técnicos Adotados:
{c.get('q2') or 'Não informado'}

3. Evolução e Resposta do Paciente:
{c.get('q3') or 'Não informado'}

4. Encaminhamentos, Intercorrências e Próximos Passos:
{c.get('q4') or 'Não informado'}

5. Notas de Supervisão & Hipóteses (Passo opcional e privativo):
{c.get('q5') or 'Nenhuma anotação adicional de supervisão nesta sessão'}

Gere o documento final formal seguindo com rigor a estrutura padrão do CFP.
"""


def separar_secoes(texto: str) -> tuple[str, str]:
    """Parte a saída no separador. Evolução oficial nunca leva as notas junto."""
    if SEPARADOR in texto:
        antes, depois = texto.split(SEPARADOR, 1)
        return antes.strip(), (SEPARADOR + depois).strip()
    return texto.strip(), ''


class ClienteFalso(ClienteDeIA):
    """Padrão em dev e teste. Não fala com ninguém; devolve texto plausível."""

    MODELO = 'modo demonstrativo local'

    def transcrever(self, conteudo: bytes, nome_arquivo: str) -> str:
        return '[transcrição simulada — configure OPENAI_API_KEY para transcrever de verdade]'

    def sintetizar(self, contexto: dict) -> ResultadoDaSintese:
        c = contexto
        q = lambda k, alt: (c.get(k) or '').strip() or alt
        evolucao = f"""### PRONTUÁRIO PSICOLÓGICO - REGISTRO DE EVOLUÇÃO
**1. IDENTIFICAÇÃO DO ATENDIMENTO**
- **Paciente:** {c.get('paciente_nome', 'Paciente')}
- **Data da Sessão:** {c.get('data_sessao', '')} | **Sessão Nº:** {c.get('numero_sessao', 1)}
- **Psicólogo(a) Responsável:** {c.get('psicologo_nome', '')} | {c.get('crp', '')}
- **Abordagem de Referência:** {c.get('abordagem') or 'Psicologia Clínica'}

**2. AVALIAÇÃO DA DEMANDA E ENQUADRE DA SESSÃO**
{q('q1', 'Demanda focada na queixa ativa apresentada pelo usuário.')}

**3. PROCEDIMENTOS TÉCNICO-CIENTÍFICOS E INTERVENÇÕES ADOTADAS**
{q('q2', 'Escuta clínica qualificada e intervenções fundamentadas na abordagem.')}

**4. EVOLUÇÃO E RESPOSTA DO PACIENTE**
{q('q3', 'O paciente demonstrou engajamento e elaboração coerente.')}

**5. ENCAMINHAMENTOS, INTERCORRÊNCIAS E CONTINUIDADE**
{q('q4', 'Sem intercorrências. Continuidade dos objetivos na próxima sessão.')}"""
        notas = f"""### NOTAS CLÍNICAS PRIVATIVAS (SUPERVISÃO & HIPÓTESES)
*(Registro documental de guarda privativa do profissional • Art. 3º e Manual Orientativo do CFP)*
{q('q5', 'Acompanhar a evolução dos pontos discutidos; levar à supervisão se necessário.')}"""
        return ResultadoDaSintese(
            evolucao=evolucao.strip(),
            notas_privativas=notas.strip(),
            modelo_usado=self.MODELO,
        )


class ClienteOpenAI(ClienteDeIA):
    def __init__(self, api_key: str, modelo: str, modelo_transcricao: str,
                 base_url: str = ''):
        self._modelo = modelo
        self._modelo_transcricao = modelo_transcricao
        from openai import OpenAI
        kwargs = {'api_key': api_key}
        if base_url:
            kwargs['base_url'] = base_url
        self._client = OpenAI(**kwargs)

    # Dá contexto ao transcritor: PT-BR clínico reduz erro de domínio e a
    # alucinação típica do whisper em áudio curto/baixo.
    PROMPT_TRANSCRICAO = (
        'Transcrição em português do Brasil de uma anotação de psicoterapia '
        'feita pelo psicólogo após a sessão.')

    def transcrever(self, conteudo: bytes, nome_arquivo: str) -> str:
        # A API espera um objeto com nome; o áudio vive só em memória e some
        # quando esta função retorna — nunca toca o disco (PRO-01/PRO-07).
        import io
        arquivo = io.BytesIO(conteudo)
        arquivo.name = nome_arquivo or 'audio.webm'
        try:
            resposta = self._client.audio.transcriptions.create(
                model=self._modelo_transcricao, file=arquivo,
                language='pt', prompt=self.PROMPT_TRANSCRICAO)
        except Exception as e:
            registro_log.warning('Falha na transcrição: %s', e)
            raise ErroDeIA('Não foi possível transcrever o áudio.') from e
        return (getattr(resposta, 'text', '') or '').strip()

    def _chamar(self, mensagens, temperatura):
        kwargs = {'model': self._modelo, 'messages': mensagens}
        if temperatura is not None:
            kwargs['temperature'] = temperatura
        return self._client.chat.completions.create(**kwargs)

    def sintetizar(self, contexto: dict) -> ResultadoDaSintese:
        conteudo = _montar_conteudo_do_usuario(contexto)
        mensagens = [
            {'role': 'system', 'content': SYSTEM_PROMPT},
            {'role': 'user', 'content': conteudo},
        ]
        # Usa só o modelo configurado (F-v). Sem fallback cruzado: se o modelo
        # falhar, a síntese falha — nunca manda o dado da sessão para um modelo
        # diferente do que o profissional escolheu, em silêncio.
        #
        # 0.3 dá consistência ao registro clínico, mas modelos da geração GPT-5
        # (ex.: gpt-5.6-*) só aceitam a temperatura padrão. Tenta com 0.3 e, se o
        # modelo recusar a temperatura, repete sem ela — mesmo modelo, sem troca.
        try:
            resposta = self._chamar(mensagens, temperatura=0.3)
        except Exception as e:
            if 'temperature' in str(e).lower():
                try:
                    resposta = self._chamar(mensagens, temperatura=None)
                except Exception as e2:
                    registro_log.warning('Erro no modelo %s: %s', self._modelo, e2)
                    raise ErroDeIA(
                        'Falha ao sintetizar o prontuário com a OpenAI.') from e2
            else:
                registro_log.warning('Erro no modelo %s: %s', self._modelo, e)
                raise ErroDeIA(
                    'Falha ao sintetizar o prontuário com a OpenAI.') from e
        bruto = resposta.choices[0].message.content or ''
        evolucao, notas = separar_secoes(bruto)
        usado = getattr(resposta, 'model', None) or self._modelo
        return ResultadoDaSintese(
            evolucao=evolucao, notas_privativas=notas, modelo_usado=usado)


_falso_compartilhado = None


def obter_cliente() -> ClienteDeIA:
    """Escolhe a implementação. Falso é o padrão; o real precisa de chave."""
    global _falso_compartilhado
    if not getattr(settings, 'OPENAI_ATIVO', False):
        if _falso_compartilhado is None:
            _falso_compartilhado = ClienteFalso()
        return _falso_compartilhado
    return ClienteOpenAI(
        api_key=settings.OPENAI_API_KEY,
        modelo=settings.OPENAI_MODEL,
        modelo_transcricao=settings.OPENAI_MODELO_TRANSCRICAO,
        base_url=settings.OPENAI_BASE_URL,
    )
