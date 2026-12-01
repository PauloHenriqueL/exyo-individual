"""Regras de escrita da conta.

Leitura vive em manager e property (P3). O que está aqui escreve **e** tem
regra — no caso, a de que trocar de regime fiscal nunca é `UPDATE`.
"""

from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction

from core.datas import hoje

from .models import PerfilFiscal, RegimeFiscal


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
            f'{a_partir_de:%d/%m/%Y}. Corrija a vigência no admin antes de '
            f'registrar esta mudança.'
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
    return definir_regime_fiscal(
        psicologo, RegimeFiscal.PF, a_partir_de=psicologo.criado_em.date(),
    )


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
    from django.utils import timezone

    faltando = perfil.campos_faltando()
    if faltando:
        raise PerfilFiscalIncompleto(f'Falta preencher: {", ".join(faltando)}.')

    perfil.habilitado_em = timezone.now()
    perfil.save(update_fields=['habilitado_em', 'atualizado_em'])
    return perfil
