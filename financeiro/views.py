from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from core.datas import hoje
from core.redirecionamento import destino_seguro

from agenda.emails import enviar_confirmacao
from agenda.models import Sessao
from agenda.servicos import espelhar_sessao
from contas.models import RegimeFiscal
from contas.servicos import PerfilFiscalIncompleto, habilitar_emissao

from . import servicos, servicos_irpf
from .forms import (
    FormularioDeDespesa, FormularioDeRecebimento, FormularioDoPerfilFiscal,
)
from .models import ContaAReceber, Despesa, Recebimento


def _ano_do_parametro(request) -> int:
    """Ano em foco. Fora de um intervalo plausível, cai no atual — a apuração
    varre doze meses e ano absurdo viraria trabalho inútil ou erro de data."""
    bruto = request.GET.get('ano')
    if bruto:
        try:
            ano = int(bruto)
        except (ValueError, TypeError):
            pass
        else:
            if 2020 <= ano <= hoje().year + 1:
                return ano
    return hoje().year


def _competencia(request) -> date:
    """Mês em foco, lido da query string."""
    bruto = request.GET.get('mes')
    if bruto:
        try:
            ano, mes = (int(p) for p in bruto.split('-')[:2])
            # `OverflowError` entra na lista porque `?mes=99999999999-1` estoura
            # o inteiro antes de `date` reclamar do intervalo, e virava 500.
            return date(ano, mes, 1)
        except (ValueError, TypeError, OverflowError):
            pass
    return hoje().replace(day=1)


@login_required
def visao_geral(request):
    """FIN-01 — contas a receber e o resumo do mês."""
    mes = _competencia(request)
    contas = (ContaAReceber.objetos.do(request.user)
              .na_competencia(mes.year, mes.month)
              .com_caso())

    # `?mes=9999-12` levaria `proximo` para o ano 10000, fora do que `date`
    # aceita — 500 numa navegação que o usuário alcança só mexendo na URL, mas
    # alcança. Nos extremos a seta simplesmente não anda.
    try:
        mes_anterior = (mes.replace(day=1) - date.resolution).replace(day=1)
    except (ValueError, OverflowError):
        mes_anterior = mes
    try:
        proximo = date(mes.year + (mes.month // 12), (mes.month % 12) + 1, 1)
    except (ValueError, OverflowError):
        proximo = mes

    return render(request, 'financeiro/visao_geral.html', {
        'menu': 'financeiro',
        'mes': mes,
        'mes_anterior': mes_anterior,
        'mes_seguinte': proximo,
        'e_mes_atual': mes == hoje().replace(day=1),
        'contas': contas,
        'vencidas': ContaAReceber.objetos.do(request.user).vencidas().com_caso(),
        'resumo': servicos.resumo_do_mes(request.user, mes),
    })


def _valor_da_url(bruto):
    """Saldo sugerido pelo botão "Registrar" da conta, pronto para exibir.

    Vem com ponto (`150.00`) para não depender do formato local, e é devolvido
    com vírgula, que é como o terapeuta lê e digita dinheiro. É só sugestão:
    ele pode alterar antes de salvar, e o formulário valida de novo. Qualquer
    coisa que não seja um valor positivo é ignorada, e o campo fica vazio.
    """
    if not bruto:
        return None
    try:
        valor = Decimal(bruto)
    except (InvalidOperation, ValueError):
        return None
    if not valor.is_finite() or valor <= 0 or valor >= Decimal('100000000'):
        return None
    return f'{valor.quantize(Decimal("0.01"))}'.replace('.', ',')


@login_required
def novo_recebimento(request):
    """FIN-02 — registrar o que entrou."""
    inicial = {}
    if request.GET.get('caso'):
        inicial['caso'] = request.GET['caso']
    valor = _valor_da_url(request.GET.get('valor'))
    if valor is not None:
        inicial['valor'] = valor

    formulario = FormularioDeRecebimento(
        request.POST or None, psicologo=request.user, initial=inicial)

    if request.method == 'POST' and formulario.is_valid():
        dados = formulario.cleaned_data
        servicos.registrar_recebimento(
            psicologo=request.user, caso=dados['caso'],
            valor=dados['valor'], data=dados['data'],
            forma=dados['forma'], observacao=dados['observacao'])
        messages.success(request, 'Recebimento registrado e abatido nas contas abertas.')
        return redirect('financeiro')

    return render(request, 'financeiro/formulario_recebimento.html', {
        'menu': 'financeiro', 'formulario': formulario,
    })


@login_required
def recebimentos(request):
    return render(request, 'financeiro/recebimentos.html', {
        'menu': 'financeiro',
        'recebimentos': (
            Recebimento.objetos.do(request.user).select_related('caso')
            .prefetch_related('caso__participacoes__paciente')[:100]),
    })


@login_required
def estornar(request, recebimento_id):
    recebimento = get_object_or_404(
        Recebimento.objetos.do(request.user), pk=recebimento_id)
    if request.method == 'POST':
        servicos.estornar_recebimento(recebimento)
        messages.success(request, 'Recebimento estornado. O registro fica no histórico.')
    return redirect('recebimentos')


@login_required
def isentar_conta(request, conta_id):
    conta = get_object_or_404(ContaAReceber.objetos.do(request.user), pk=conta_id)
    if request.method == 'POST':
        motivo = request.POST.get('motivo', '').strip() or 'Sem motivo informado'
        servicos.isentar(conta, motivo)
        messages.success(request, 'Conta isenta. O registro continua no histórico.')
    return redirect(destino_seguro(request, request.POST.get('proximo'), 'financeiro'))


@login_required
def despesas(request):
    """FIN-04 — despesas do consultório."""
    mes = _competencia(request)
    lista = (Despesa.objetos.do(request.user)
             .na_competencia(mes.year, mes.month).select_related('categoria'))

    dedutiveis = sum((d.valor for d in lista if d.categoria.dedutivel), start=0)
    total = sum((d.valor for d in lista), start=0)

    return render(request, 'financeiro/despesas.html', {
        'menu': 'financeiro',
        'mes': mes,
        'despesas': lista,
        'total': total,
        'dedutiveis': dedutiveis,
        'nao_dedutiveis': total - dedutiveis,
    })


@login_required
def nova_despesa(request):
    formulario = FormularioDeDespesa(
        request.POST or None, request.FILES or None, psicologo=request.user)

    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        messages.success(request, 'Despesa lançada.')
        return redirect('despesas')

    return render(request, 'financeiro/formulario_despesa.html', {
        'menu': 'financeiro', 'formulario': formulario, 'despesa': None,
    })


@login_required
def editar_despesa(request, despesa_id):
    despesa = get_object_or_404(Despesa.objetos.do(request.user), pk=despesa_id)
    formulario = FormularioDeDespesa(
        request.POST or None, request.FILES or None,
        instance=despesa, psicologo=request.user)

    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        messages.success(request, 'Despesa atualizada.')
        return redirect('despesas')

    return render(request, 'financeiro/formulario_despesa.html', {
        'menu': 'financeiro', 'formulario': formulario, 'despesa': despesa,
    })


@login_required
def remover_despesa(request, despesa_id):
    despesa = get_object_or_404(Despesa.objetos.do(request.user), pk=despesa_id)
    if request.method == 'POST':
        despesa.delete()
        messages.success(request, 'Despesa removida.')
    return redirect('despesas')


@login_required
def pontuar(request, sessao_id):
    """SES-02 — pontuar frequência.

    Mora no `financeiro`, e não na `agenda`, porque pontuar gera conta a
    receber: quem tem a regra é este app, e é ele que pode importar `agenda`.
    A view só encaminha; a regra está em `servicos.pontuar_frequencia`.
    """
    sessao = get_object_or_404(Sessao.objetos.do(request.user), pk=sessao_id)

    if request.method == 'POST':
        status = request.POST.get('status')
        # "Paciente cancelou e eu cobro" chega como uma opção própria da
        # lista, para a escolha caber num gesto só.
        cobrar = None
        if status == 'cancelada_paciente_cobrada':
            status, cobrar = 'cancelada_paciente', True
        validos = {chave for chave, _ in Sessao._meta.get_field('status').choices}
        if status in validos:
            conta = servicos.pontuar_frequencia(sessao, status, cobrar=cobrar)

            # O mesmo efeito precisa acontecer por qualquer porta: cancelar
            # pelo formulário da sessão limpava o evento no Google e avisava o
            # paciente, mas escolher "Cancelada" aqui não fazia nem um nem
            # outro — a consulta ficava no calendário do paciente para sempre,
            # e ele apareceria.
            sessao.refresh_from_db()
            espelhar_sessao(sessao)
            if sessao.cancelada:
                enviar_confirmacao(sessao, cancelada=True)

            if conta is not None:
                messages.success(
                    request,
                    f'Frequência registrada. Conta de R$ {conta.valor} gerada '
                    f'com vencimento em {conta.vencimento:%d/%m/%Y}.')
            else:
                messages.success(request, 'Frequência registrada.')

    from core.datas import inicio_da_semana
    from django.utils import timezone as tz
    padrao = f"/agenda/?semana={inicio_da_semana(tz.localtime(sessao.inicio).date()).isoformat()}"
    return redirect(destino_seguro(request, request.POST.get('proximo'), padrao))


@login_required
def perfil_fiscal(request):
    """PJ-01 — assistente de habilitação da conta PJ.

    Bloqueante por desenho: o módulo só destrava com o cadastro completo **e**
    uma emissão de teste bem-sucedida. O gargalo do fiscal nunca foi a API, é o
    psicólogo ter inscrição municipal e código de serviço certos (F6) — e a
    primeira nota real dando erro é cancelamento de assinatura.
    """
    perfil = request.user.perfil_fiscal

    if perfil is None or perfil.regime != RegimeFiscal.PJ:
        return render(request, 'financeiro/perfil_fiscal.html', {
            'menu': 'financeiro',
            'perfil': perfil,
            'formulario': None,
        })

    formulario = FormularioDoPerfilFiscal(request.POST or None, instance=perfil)

    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        if request.POST.get('habilitar'):
            try:
                habilitar_emissao(perfil)
            except PerfilFiscalIncompleto as erro:
                messages.error(request, str(erro))
            else:
                messages.success(
                    request, 'Emissão habilitada. A conta já pode emitir NFS-e.')
        else:
            messages.success(request, 'Dados fiscais salvos.')
        return redirect('perfil_fiscal')

    return render(request, 'financeiro/perfil_fiscal.html', {
        'menu': 'financeiro',
        'perfil': perfil,
        'formulario': formulario,
        'faltando': perfil.campos_faltando(),
    })


@login_required
def livro_caixa(request):
    """Livro caixa e previsão do carnê-leão (regime PF).

    A tela é deliberadamente explícita sobre ser **estimativa**: o produto
    sugere, o psicólogo e o contador dele confirmam. Categorizar como dedutível
    o que não é transfere para nós a culpa por um prejuízo que é dele
    (`complicacoes.md` C7), e o jeito de não cair nisso é não fingir certeza.
    """
    ano = _ano_do_parametro(request)
    resumo = servicos_irpf.resumo_do_ano(request.user, ano)
    perfil = request.user.perfil_fiscal

    return render(request, 'financeiro/livro_caixa.html', {
        'menu': 'financeiro',
        'ano': ano,
        'ano_anterior': ano - 1,
        'ano_seguinte': ano + 1,
        'resumo': resumo,
        'perfil': perfil,
        'e_pj': perfil is not None and perfil.regime == RegimeFiscal.PJ,
        'codigo_darf': servicos_irpf.CODIGO_DARF,
        # O mês corrente é o que interessa: é dele que sai o DARF a pagar.
        'mes_atual': resumo['meses'][hoje().month - 1] if ano == hoje().year else None,
    })
