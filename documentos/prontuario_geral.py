"""O prontuário geral do paciente, na forma da Res. CFP nº 001/2009 (Art. 2º).

É **documento** — o que se entrega à pessoa atendida ou a quem o solicitar — e
por isso mora aqui, e não em `prontuario`, onde ficam os registros de sessão.
Nada se escreve por esta folha: a identificação vem do cadastro, a demanda e
os objetivos vêm da ficha clínica, e a evolução é montada com os registros de
sessão **assinados**. Rascunho não é prontuário, e as notas privativas nunca
entram: são o caderno de supervisão, que a pessoa atendida não recebe.

A anamnese também fica de fora: é material de trabalho, não parte da estrutura
mínima que a resolução define.

A resolução é ato oficial e pode ser citada; o Manual Orientativo do CFP é
obra protegida, então as orientações abaixo são redação nossa.
"""

from core import exportacao
from core.datas import data_longa, hoje
from prontuario.models import FichaClinica, RegistroDeSessao

from .modelos import MANUAL_CFP, Orientacao

RESOLUCAO_01_2009 = 'https://site.cfp.org.br/wp-content/uploads/2009/04/resolucao2009_01.pdf'
VERSAO_DA_NORMA = 'Res. CFP nº 001/2009 · Manual Orientativo do CFP, 1ª ed., 2025'

SEM_REGISTRO = 'Sem registro até esta data.'

ORIENTACOES = (
    Orientacao(
        'Quatro partes, e nenhuma é opcional',
        'A Res. CFP nº 001/2009 (Art. 2º) pede: identificação; avaliação da demanda e '
        'definição dos objetivos do trabalho; evolução do trabalho, com os procedimentos '
        'técnico-científicos adotados; e registro de encaminhamento ou encerramento. '
        'Prontuário sem essa estrutura precisa de adequação numa fiscalização.'),
    Orientacao(
        'É também da pessoa atendida',
        'Ela, ou o responsável legal, pode pedir acesso e cópia. Por isso só entra a '
        'evolução assinada: hipótese ainda não compartilhada, impressão pessoal e ponto '
        'de supervisão ficam nas notas privativas, que não saem daqui.'),
    Orientacao(
        'Evolução é síntese, não transcrição',
        'Cada atendimento ganha um registro datado, com o que foi trabalhado e o '
        'procedimento usado. O registro existe para que o trabalho possa ser conhecido '
        'e continuado, e o sigilo pede o mínimo necessário.'),
    Orientacao(
        'Por quanto tempo guardar',
        'No mínimo cinco anos a contar do último registro (Art. 4º); de criança e '
        'adolescente, até a maioridade e então os prazos gerais.'),
)


def _ficha_do(psicologo, paciente) -> FichaClinica | None:
    # Depois do merge da etapa 5, passar a chamar `prontuario.servicos.ficha_vigente`.
    return (FichaClinica.objetos.do(psicologo)
            .filter(paciente=paciente).order_by('-pk').first())


def _demanda_e_encerramento(ficha) -> tuple[str, str]:
    if ficha is None:
        return '', ''
    partes = [ficha.demanda_inicial.strip()]
    if ficha.objetivos.strip():
        partes += ['#### Objetivos do trabalho', ficha.objetivos.strip()]
    # `encerramento` chega com a ficha que só acrescenta (etapa 5).
    return '\n'.join(p for p in partes if p), getattr(ficha, 'encerramento', '').strip()


def _identificacao(psicologo, paciente) -> str:
    linhas = [f'Nome completo: {paciente.nome_completo}']
    if paciente.usa_nome_social and paciente.nome_social:
        linhas.append(f'Nome social: {paciente.nome_social}')
    if paciente.data_nascimento:
        linhas.append(f'Data de nascimento: {paciente.data_nascimento:%d/%m/%Y}')
    if paciente.cpf:
        linhas.append(f'CPF: {paciente.cpf_formatado}')
    linhas += [f'Responsável legal: {r}' for r in paciente.responsaveis.all()]
    linhas.append('Psicóloga(o) responsável: ' + ' — '.join(
        p for p in [psicologo.nome_completo, psicologo.crp_formatado] if p))
    return '\n'.join(linhas)


def _registros(psicologo, paciente):
    return RegistroDeSessao.objetos.do(psicologo).do_paciente(paciente)


def sem_assinatura(psicologo, paciente) -> int:
    """Quantos registros de sessão ainda não entram no prontuário."""
    return _registros(psicologo, paciente).filter(assinado_em__isnull=True).count()


def folha_do_prontuario(psicologo, paciente) -> exportacao.Folha:
    demanda, encerramento = _demanda_e_encerramento(_ficha_do(psicologo, paciente))
    # Só as três colunas: as notas privativas nem saem do banco.
    assinados = (_registros(psicologo, paciente)
                 .filter(assinado_em__isnull=False)
                 .order_by('data_sessao', 'numero_sessao')
                 .values_list('numero_sessao', 'data_sessao', 'evolucao'))
    evolucao = '\n'.join(
        f'## Sessão nº {numero} — {data:%d/%m/%Y}\n{texto.strip()}'
        for numero, data, texto in assinados)
    return exportacao.Folha(
        titulo='PRONTUÁRIO PSICOLÓGICO',
        timbre=exportacao.timbre_de(psicologo),
        blocos=[
            ('Identificação', _identificacao(psicologo, paciente)),
            ('Avaliação da demanda e objetivos do trabalho', demanda or SEM_REGISTRO),
            ('Evolução do trabalho e procedimentos adotados', evolucao or SEM_REGISTRO),
            ('Encaminhamento ou encerramento', encerramento or SEM_REGISTRO),
        ],
        local_e_data=', '.join(p for p in [psicologo.cidade, data_longa(hoje())] if p),
        assinaturas=(exportacao.assinatura_de(psicologo),),
    )
