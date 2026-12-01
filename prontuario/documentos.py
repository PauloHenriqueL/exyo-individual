"""A folha do registro de sessão, para exportar em PDF e DOCX (PRO-05).

O documento é montado a cada download, a partir do texto salvo, para sair com as
edições da tela. A evolução (prontuário oficial) leva timbre, CRP e campo de
assinatura; as notas privativas baixam **separadas**, marcadas como registro
privativo e **sem** assinatura — nunca existe um arquivo com as duas (Manual
Orientativo do CFP; PRO-05).

Quem escreve o arquivo é `core.exportacao`, o mesmo gerador dos documentos
clínicos.
"""

from core import exportacao

EVOLUCAO, NOTAS = 'evolucao', 'notas'
TIPOS = (EVOLUCAO, NOTAS)

_AVISO_PRIVATIVO = (
    'REGISTRO PRIVATIVO DE SUPERVISÃO — de guarda exclusiva do profissional; '
    'não integra o documento de acesso do paciente.')


def folha_do_registro(registro, tipo: str) -> exportacao.Folha:
    oficial = tipo == EVOLUCAO
    psicologo = registro.psicologo
    return exportacao.Folha(
        titulo=('Prontuário Psicológico — Registro de Evolução' if oficial
                else 'Notas Privativas de Supervisão'),
        subtitulo=(f'Paciente: {registro.paciente} | Sessão nº {registro.numero_sessao} | '
                   f'{registro.data_sessao:%d/%m/%Y}'),
        timbre=exportacao.timbre_de(psicologo),
        blocos=[('', registro.evolucao if oficial else registro.notas_privativas)],
        aviso='' if oficial else _AVISO_PRIVATIVO,
        assinaturas=(exportacao.assinatura_de(psicologo),) if oficial else (),
    )
