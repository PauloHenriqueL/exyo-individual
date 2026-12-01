"""Regras de escrita da conta.

Leitura vive em manager e property (P3). O que está aqui escreve **e** tem
regra — no caso, a de que trocar de regime fiscal nunca é `UPDATE`.
"""

from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from core.datas import hoje

from .models import CRP_REPETIDO, CRP_UNICO, PerfilFiscal, RegimeFiscal


class MudancaDeRegimeInvalida(Exception):
    """Tentativa de mudar o regime para uma data que não faz sentido."""


class PerfilFiscalIncompleto(Exception):
    """Falta dado para o perfil poder emitir."""


@transaction.atomic
def definir_regime_fiscal(psicologo, regime, a_partir_de: date = None) -> PerfilFiscal:
    """Encerra o perfil vigente e abre um novo — nunca sobrescreve o regime.

    Esta é a razão de `PerfilFiscal` existir como tabela em vez de coluna. Se o
    upgrade PF→PJ fizesse `UPDATE regime='PJ'`, o Carnê-Leão do período em que
    ele era PF sumiria do painel: o passado passaria a ser lido com o regime
    novo. Ver `complicacoes.md` F8.

    É idempotente: chamar duas vezes com o mesmo regime devolve o perfil que já
    está lá, sem abrir um segundo.
    """
    a_partir_de = a_partir_de or hoje()
    regime = RegimeFiscal(regime)

    vigente = psicologo.perfil_fiscal_em(a_partir_de)

    if vigente and vigente.regime == regime:
        return vigente

    # Mudança retroativa que atravessa um perfil já registrado é ambígua: quem
    # pediu "PJ desde março" com um PF gravado a partir de julho pode querer
    # substituir julho ou apenas preencher o buraco antes dele. Adivinhar aqui
    # escreveria histórico fiscal errado em silêncio, então recusamos e
    # mandamos para o admin, onde a correção é explícita.
    posterior = (
        PerfilFiscal.todos
        .filter(psicologo_id=psicologo.pk, vigencia_inicio__gt=a_partir_de)
        .order_by('vigencia_inicio')
        .first()
    )
    if posterior:
        raise MudancaDeRegimeInvalida(
            f'Já existe um perfil {posterior.get_regime_display()} a partir de '
            f'{posterior.vigencia_inicio:%d/%m/%Y}, depois de '
            f'{a_partir_de:%d/%m/%Y}. A troca precisa valer a partir dessa data.'
        )

    if vigente:
        if vigente.vigencia_inicio == a_partir_de:
            # Período de duração zero: o perfil começaria e terminaria no mesmo
            # dia sem cobrir data nenhuma. Isso não é transição de regime, é
            # correção de cadastro — típico de quem cria a conta e marca PJ no
            # mesmo dia. Apagar preserva a regra de nunca mutar um regime que
            # chegou a valer, porque este não chegou.
            vigente.delete()
        else:
            # Encerrar na véspera: `vigencia_fim` é inclusiva, então o dia da
            # virada pertence ao perfil novo, não aos dois.
            vigente.vigencia_fim = a_partir_de - timedelta(days=1)
            vigente.save(update_fields=['vigencia_fim', 'atualizado_em'])

    novo = PerfilFiscal(
        psicologo=psicologo, regime=regime, vigencia_inicio=a_partir_de,
    )
    novo.full_clean()
    novo.save()
    return novo


def definir_regime_inicial(psicologo, regime) -> PerfilFiscal:
    """O regime com que a conta começa vale desde o dia em que ela foi criada.

    É o que o quiz de cadastro chama. Quem volta à pergunta e troca a resposta
    corrige o mesmo perfil, em vez de abrir um histórico de troca que não houve.
    O dia é o local: em UTC, a conta criada à noite começaria "amanhã" e ficaria
    sem regime até a virada.
    """
    return definir_regime_fiscal(
        psicologo, regime, a_partir_de=timezone.localdate(psicologo.criado_em))


def garantir_perfil_fiscal(psicologo) -> PerfilFiscal:
    """Toda conta nasce PF.

    É o regime da esmagadora maioria e o único que o produto atende sem
    habilitação extra (N4: PJ não tem plano gratuito). Conta sem perfil nenhum
    funcionaria — `pode('nfse')` devolveria `False` —, mas deixaria o painel
    fiscal sem saber o que mostrar.
    """
    existente = psicologo.perfil_fiscal
    if existente:
        return existente
    return definir_regime_inicial(psicologo, RegimeFiscal.PF)


def habilitar_emissao(perfil):
    """Destrava a emissão de NFS-e do perfil — PJ-01.

    Mora em `contas` e não em `financeiro` porque só mexe em `PerfilFiscal`, e
    porque `contas` está acima na cadeia da P2: se ficasse do outro lado,
    nenhum teste daqui poderia exercitá-la.

    Habilitar é estado conquistado, não campo preenchido. O gargalo do módulo
    fiscal nunca foi a API — é o psicólogo ter inscrição municipal, código de
    serviço e alíquota certos (`complicacoes.md` F6), e a primeira nota real
    dando erro é cancelamento de assinatura.
    """
    faltando = perfil.campos_faltando()
    if faltando:
        raise PerfilFiscalIncompleto(f'Falta preencher: {", ".join(faltando)}.')

    perfil.habilitado_em = timezone.now()
    perfil.save(update_fields=['habilitado_em', 'atualizado_em'])
    return perfil


# ----------------------------------------------------------------------
# Cadastro em passos e boas-vindas
# ----------------------------------------------------------------------

def primeira_pergunta_pendente(psicologo) -> int | None:
    """A pergunta do quiz que ainda não foi respondida, pelo que já está gravado.

    Ninguém conclui o cadastro pulando pergunta pela barra de endereço: sem
    nome e CPF o documento sairia em branco; sem abordagem e regime o sistema
    não sabe o que propor.
    """
    if not (psicologo.nome_completo and psicologo.cpf and psicologo.telefone):
        return 1
    if not psicologo.abordagens:
        return 2
    if psicologo.perfil_fiscal is None:
        return 3
    return None


def concluir_cadastro(psicologo) -> None:
    psicologo.quiz_concluido_em = timezone.now()
    psicologo.save(update_fields=['quiz_concluido_em'])


def marcar_boas_vindas_vistas(psicologo) -> None:
    """O tour não volta depois de fechado; a data é a da primeira vez."""
    if psicologo.boas_vindas_vistas_em is None:
        psicologo.boas_vindas_vistas_em = timezone.now()
        psicologo.save(update_fields=['boas_vindas_vistas_em'])


def salvar_sem_repetir_crp(formulario) -> bool:
    """Grava o formulário do psicólogo; CRP de outra conta vira erro no campo.

    O formulário não tem como conferir antes: sob o papel da aplicação o
    isolamento por linha esconde as outras contas — que é o que se quer dele.
    Quem sabe é a restrição do banco, e aqui a recusa dela é traduzida. O
    `atomic` é o ponto de retorno: sem ele a transação da requisição ficaria
    inutilizada depois do erro.
    """
    try:
        with transaction.atomic():
            formulario.save()
    except IntegrityError as erro:
        if CRP_UNICO not in str(erro):
            raise
        formulario.add_error('crp', CRP_REPETIDO)
        return False
    return True
