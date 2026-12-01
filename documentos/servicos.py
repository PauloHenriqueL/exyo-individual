"""Documentos clínicos: sugerir o que é administrativo, guardar rascunho, emitir e copiar.

**Nada aqui lê prontuário, sessão ou qualquer dado clínico**: o que o sistema
sugere é a identificação do paciente escolhido e o bloco de assinatura do
perfil. O texto do documento é de quem o assina.
"""

from django.core.exceptions import ValidationError
from django.utils import timezone

from core import exportacao
from core.datas import hoje

from . import modelos
from .models import Documento


def sugestoes(modelo: modelos.ModeloDeDocumento, psicologo, paciente=None) -> dict:
    """Os valores que o sistema propõe para um modelo em branco."""
    fontes = {
        'hoje': hoje().isoformat(),
        'psicologo.nome': psicologo.nome_completo,
        'psicologo.crp': psicologo.crp_formatado,
        'psicologo.nome_e_crp': ' — '.join(
            p for p in [psicologo.nome_completo, psicologo.crp_formatado] if p),
        'psicologo.cidade': psicologo.cidade,
        'psicologo.contato': ' ou '.join(p for p in [psicologo.telefone, psicologo.email] if p),
    }
    if paciente is not None:
        identificacao = []
        if paciente.data_nascimento:
            identificacao.append(f'Data de nascimento: {paciente.data_nascimento:%d/%m/%Y}')
        if paciente.cpf:
            identificacao.append(f'CPF: {paciente.cpf_formatado}')
        fontes.update({
            'paciente.nome': paciente.nome_de_tratamento,
            'paciente.cpf': paciente.cpf_formatado,
            'paciente.data_nascimento': (
                paciente.data_nascimento.isoformat() if paciente.data_nascimento else ''),
            'paciente.identificacao': '\n'.join(identificacao),
        })
    return {campo.nome: fontes[campo.origem] for campo in modelo.campos if fontes.get(campo.origem)}


def salvar_rascunho(psicologo, modelo: modelos.ModeloDeDocumento, dados: dict, *,
                    paciente=None, documento: Documento | None = None) -> Documento:
    """Cria o rascunho ou grava por cima dele.

    Rascunho aceita campo em branco: quem exige é a emissão. Só entram os
    campos do modelo, e campo vazio não é gravado.
    """
    if documento is None:
        documento = Documento(psicologo=psicologo, modelo=modelo.codigo)
    limpos = {campo.nome: (dados.get(campo.nome) or '').strip() for campo in modelo.campos}
    documento.paciente = paciente
    documento.dados = {nome: valor for nome, valor in limpos.items() if valor}
    documento.save()
    return documento


def faltando(documento: Documento) -> list:
    """Os campos obrigatórios do modelo que ainda estão em branco."""
    return [campo for campo in documento.definicao.obrigatorios
            if not documento.dados.get(campo.nome)]


def emitir(documento: Documento) -> Documento:
    """Congela o documento: a partir daqui ele é a cópia do que foi entregue."""
    pendentes = faltando(documento)
    if pendentes:
        raise ValidationError(
            'Para emitir, preencha: ' + '; '.join(campo.rotulo for campo in pendentes) + '.')
    documento.emitido_em = timezone.now()
    documento.save(update_fields=['emitido_em', 'atualizado_em'])
    return documento


def duplicar(documento: Documento) -> Documento:
    """Um rascunho novo com o mesmo conteúdo — é como se corrige ou se
    reemite um documento já entregue."""
    dados = dict(documento.dados)
    if 'data' in dados:
        dados['data'] = hoje().isoformat()
    return salvar_rascunho(
        documento.psicologo, documento.definicao, dados, paciente=documento.paciente)


def folha_do_documento(documento: Documento) -> exportacao.Folha:
    return modelos.compor(
        documento.definicao, documento.dados,
        timbre=exportacao.timbre_de(documento.psicologo), rascunho=documento.rascunho)
