"""O que precisa da atenção do psicólogo — NOT-02.

**Tudo aqui é derivado do estado atual, nada é gravado quando acontece.** Uma
tabela de notificações alimentada por evento parece mais simples e mente com o
tempo: a nota foi rejeitada e depois corrigida, mas o aviso fica; a
sincronização voltou, e o alerta persiste. É o mesmo defeito do contador `05`
fixo que existia na topbar, em outra forma. Derivando, o sino nunca mostra algo
que já não é verdade, e um problema resolvido some sozinho.

Grava-se apenas a **dispensa** (`contas.DispensaDeNotificacao`), com a
assinatura do estado. Estado que muda depois de dispensado volta a aparecer.

Mora no `painel` porque precisa enxergar agenda, pacientes, financeiro e
contas, e o `painel` é o único app que pode importar todos (P23). Também
substitui as antigas pendências da tela de abertura: duas funções calculando
"o que está pendente" divergiriam na primeira mudança.

**Um sinal ficou de fora de propósito:** convite do calendário Google não
aceito. Compartilhar não nos diz se ele aceitou, e não lemos a lista de
calendários dele (G21, G24). Esse aviso tocaria para sempre, inclusive para
quem aceitou no primeiro dia.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.urls import reverse
from django.utils import timezone

from agenda.models import Sessao
from contas.models import DispensaDeNotificacao, RegimeFiscal
from core.datas import hoje
from financeiro.models import ContaAReceber, DocumentoFiscal
from financeiro.servicos_irpf import apurar_mes, vencimento_do_darf
from pacientes.models import Paciente

# Sessão passada ainda "agendada" só conta como pendência dentro desta janela.
# Mais antiga que isso é histórico que ninguém vai pontuar, e alarmar sobre ela
# todo dia só ensina a ignorar o sino.
JANELA_SEM_PONTUAR = timedelta(days=45)

# Espelho no Google fica pendente por natureza até o cron horário rodar. Só é
# problema depois de passar desse tempo sem resolver.
TOLERANCIA_ESPELHO = timedelta(hours=2)

# Antecedência do aviso de DARF. Suficiente para pagar sem correria, curta o
# bastante para não virar ruído permanente.
ANTECEDENCIA_DARF = 10


@dataclass
class Notificacao:
    chave: str
    tipo: str
    texto: str
    url: str
    assinatura: str
    urgente: bool = False
    dispensada: bool = False


def _assinar(*partes) -> str:
    bruto = '|'.join(str(p) for p in partes)
    return hashlib.sha1(bruto.encode('utf-8')).hexdigest()


def _plural(n: int, singular: str, plural: str) -> str:
    return f'{n} {singular if n == 1 else plural}'


def _sessoes_sem_pontuar(psicologo, agora) -> list[Notificacao]:
    limite = timezone.make_aware(
        datetime.combine(agora.date() - JANELA_SEM_PONTUAR, time.min),
        timezone.get_current_timezone())
    total = (Sessao.objetos.do(psicologo)
             .filter(status='agendada', inicio__lt=agora, inicio__gte=limite)
             .count())
    if not total:
        return []
    return [Notificacao(
        chave='sessoes-sem-pontuar',
        tipo='Sessões',
        texto=f'{_plural(total, "sessão", "sessões")} sem frequência pontuada '
              f'nos últimos 45 dias',
        url=reverse('agenda'),
        assinatura=_assinar(total),
    )]


def _lista_de_espera(psicologo) -> list[Notificacao]:
    total = Paciente.objetos.do(psicologo).em_espera().count()
    if not total:
        return []
    return [Notificacao(
        chave='lista-de-espera',
        tipo='Cadastros',
        texto=f'{_plural(total, "paciente", "pacientes")} na lista de espera '
              f'aguardando encaixe',
        url=f'{reverse("pacientes")}?status=espera',
        assinatura=_assinar(total),
    )]


def _contas_vencidas(psicologo) -> list[Notificacao]:
    total = ContaAReceber.objetos.do(psicologo).vencidas().count()
    if not total:
        return []
    return [Notificacao(
        chave='contas-vencidas',
        tipo='Financeiro',
        texto=f'{_plural(total, "conta vencida", "contas vencidas")} sem pagamento',
        url=reverse('financeiro'),
        # Pelo total: dispensar três vencidas não pode esconder a quarta.
        assinatura=_assinar(total),
    )]


def _agenda_dessincronizada(psicologo, agora) -> list[Notificacao]:
    """G24: o psicólogo não tem como perceber sozinho que o espelho parou."""
    if not psicologo.google_calendar_id:
        return []
    total = (Sessao.objetos.do(psicologo)
             .filter(google_pendente=True,
                     atualizado_em__lt=agora - TOLERANCIA_ESPELHO)
             .count())
    if not total:
        return []
    return [Notificacao(
        chave='agenda-dessincronizada',
        tipo='Google Agenda',
        texto=f'{_plural(total, "sessão não chegou", "sessões não chegaram")} '
              f'ao seu Google Agenda',
        url=reverse('configuracao'),
        assinatura=_assinar(total),
        urgente=True,
    )]


def _notas_rejeitadas(psicologo) -> list[Notificacao]:
    """Uma notificação por nota: dispensar uma não pode esconder outra."""
    notas = (DocumentoFiscal.objetos.do(psicologo)
             .filter(situacao='rejeitada')
             .select_related('caso')
             .prefetch_related('caso__participacoes__paciente')
             .order_by('-competencia'))
    return [
        Notificacao(
            chave=f'nfse-rejeitada-{nota.pk}',
            tipo='Nota fiscal',
            texto=f'Nota de {nota.competencia:%m/%Y} para '
                  f'{nota.caso.nome_de_tratamento} foi rejeitada',
            url=reverse('perfil_fiscal'),
            # Nova tentativa que falha de novo é notícia nova.
            assinatura=_assinar(nota.tentativas, nota.ultimo_erro),
            urgente=True,
        )
        for nota in notas
    ]


def _fiscal_incompleto(perfil) -> list[Notificacao]:
    if perfil is None or perfil.regime != RegimeFiscal.PJ or perfil.pode_emitir:
        return []
    faltando = perfil.campos_faltando()
    texto = (f'Cadastro fiscal incompleto: falta {", ".join(faltando)}'
             if faltando else 'Dados fiscais completos: falta habilitar a emissão')
    return [Notificacao(
        chave='fiscal-incompleto',
        tipo='Nota fiscal',
        texto=texto,
        url=reverse('perfil_fiscal'),
        assinatura=_assinar(*faltando),
    )]


def _darf_vencendo(psicologo, perfil, dia: date) -> list[Notificacao]:
    """C6: a dor real não é calcular multa, é esquecer o prazo.

    O DARF que vence agora é o do mês **anterior**. A apuração só roda dentro da
    janela de aviso: ela varre o ano inteiro por causa do transporte do livro
    caixa, e não há por que pagar isso em toda abertura do sino.
    """
    if perfil is None or perfil.regime != RegimeFiscal.PF:
        return []

    ano, mes = (dia.year, dia.month - 1) if dia.month > 1 else (dia.year - 1, 12)
    vencimento = vencimento_do_darf(ano, mes)
    faltam = (vencimento - dia).days
    if not 0 <= faltam <= ANTECEDENCIA_DARF:
        return []

    apuracao = apurar_mes(psicologo, ano, mes)
    if apuracao.isento:
        return []

    quando = 'hoje' if faltam == 0 else f'em {vencimento:%d/%m}'
    return [Notificacao(
        chave=f'darf-{ano}-{mes:02d}',
        tipo='Imposto',
        texto=f'Carnê-leão de {mes:02d}/{ano} vence {quando}: estimativa de '
              f'R$ {apuracao.imposto_final}',
        url=reverse('livro_caixa'),
        # O valor entra: recebimento lançado depois muda o imposto, e o aviso
        # dispensado com o número antigo precisa voltar com o novo.
        assinatura=_assinar(apuracao.imposto_final),
        urgente=faltam <= 3,
    )]


def coletar(psicologo, agora=None) -> list[Notificacao]:
    """Todos os avisos, dispensados ou não, urgentes primeiro."""
    agora = agora or timezone.now()
    dia = timezone.localtime(agora).date() if agora else hoje()
    perfil = psicologo.perfil_fiscal_em(dia)

    itens = [
        *_agenda_dessincronizada(psicologo, agora),
        *_notas_rejeitadas(psicologo),
        *_darf_vencendo(psicologo, perfil, dia),
        *_fiscal_incompleto(perfil),
        *_contas_vencidas(psicologo),
        *_sessoes_sem_pontuar(psicologo, agora),
        *_lista_de_espera(psicologo),
    ]

    dispensas = dict(
        DispensaDeNotificacao.objetos.do(psicologo)
        .values_list('chave', 'assinatura'))
    for item in itens:
        item.dispensada = dispensas.get(item.chave) == item.assinatura

    return sorted(itens, key=lambda n: not n.urgente)


def pendentes(psicologo, agora=None) -> list[Notificacao]:
    """O que o sino conta: só o que não foi dispensado."""
    return [n for n in coletar(psicologo, agora) if not n.dispensada]


def dispensar(psicologo, chave: str, agora=None) -> bool:
    """Silencia um aviso **no estado em que ele está agora**.

    A assinatura é recalculada aqui, e não recebida do navegador: a chave
    precisa corresponder a um aviso que existe de verdade para este psicólogo,
    e o estado gravado precisa ser o atual. Devolve `False` se não houver
    aviso com essa chave.
    """
    atual = next((n for n in coletar(psicologo, agora) if n.chave == chave), None)
    if atual is None:
        return False
    DispensaDeNotificacao.todos.update_or_create(
        psicologo=psicologo, chave=chave,
        defaults={'assinatura': atual.assinatura},
    )
    return True
