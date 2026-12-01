from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from core.redirecionamento import destino_seguro
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .forms import FormularioDePaciente, construir_conjunto_de_responsaveis
from .models import STATUS, Paciente


@login_required
def lista(request):
    """PAC-01 — listagem com filtro por status e busca por nome."""
    status = request.GET.get('status', 'ativo')
    busca = request.GET.get('busca', '')

    pacientes = (
        Paciente.objetos.do(request.user)
        .com_status(status)
        .buscar(busca)
        .select_related('grupo')
    )

    # Uma consulta agregada em vez de uma por status.
    contagem = {s: 0 for s, _ in STATUS}
    contagem.update(Paciente.objetos.do(request.user).contar_por_status())

    return render(request, 'pacientes/lista.html', {
        'menu': 'pacientes',
        'pacientes': pacientes,
        'status': status,
        'busca': busca,
        'contagem': contagem,
        'opcoes_status': STATUS,
        'url_novo': reverse('novo_paciente'),
    })


def _obter(request, paciente_id) -> Paciente:
    """404, e não 403, quando o paciente é de outro psicólogo.

    403 confirmaria que o registro existe — informação que quem tenta adivinhar
    um id não deveria receber.
    """
    return get_object_or_404(Paciente.objetos.do(request.user), pk=paciente_id)


def _e_menor_no_envio(formulario) -> bool:
    """A obrigatoriedade do responsável segue a data enviada, não a do banco.

    Quem corrige a data de nascimento de um adulto para uma de menor precisa ser
    cobrado na mesma submissão, e não só na próxima.
    """
    from core.datas import idade_em_anos
    nascimento = (formulario.data.get('data_nascimento')
                  if formulario.is_bound else None)
    if nascimento:
        try:
            return idade_em_anos(date.fromisoformat(nascimento)) < 18
        except ValueError:
            return False
    if formulario.instance and formulario.instance.pk:
        return formulario.instance.e_menor_de_idade
    return False


def _salvar_paciente(request, paciente=None):
    """PAC-02, PAC-03 e PAC-04 — o mesmo fluxo cria e edita."""
    dados = request.POST or None
    formulario = FormularioDePaciente(
        dados, instance=paciente, psicologo=request.user)

    responsaveis = construir_conjunto_de_responsaveis(
        dados=dados, paciente=paciente,
        e_menor=_e_menor_no_envio(formulario), psicologo=request.user)

    if request.method == 'POST':
        # `is_valid()` dos dois precisa rodar, senão o segundo bloco de erros
        # não aparece na tela e o usuário corrige um problema por vez.
        valido_paciente = formulario.is_valid()
        valido_responsaveis = responsaveis.is_valid()

        if valido_paciente and valido_responsaveis:
            with transaction.atomic():
                salvo = formulario.save()
                responsaveis.instance = salvo
                responsaveis.save()

            if paciente is None:
                messages.success(request, f'{salvo.nome_de_tratamento} foi cadastrado.')
                return redirect('pacientes')

            messages.success(request, 'Cadastro atualizado.')
            return redirect('editar_paciente', paciente_id=salvo.pk)

    return render(request, 'pacientes/formulario.html', {
        'menu': 'pacientes',
        'formulario': formulario,
        'responsaveis': responsaveis,
        'paciente': paciente,
    })


@login_required
def novo(request):
    return _salvar_paciente(request)


@login_required
def editar(request, paciente_id):
    return _salvar_paciente(request, _obter(request, paciente_id))


@login_required
def inativar(request, paciente_id):
    """PAC-05 — inativar. Ninguém apaga (P21)."""
    paciente = _obter(request, paciente_id)

    if request.method == 'POST':
        paciente.status = 'inativo'
        paciente.save(update_fields=['status', 'atualizado_em'])
        messages.success(
            request,
            f'{paciente.nome_de_tratamento} foi inativado. O histórico continua aqui.')
        return redirect('pacientes')

    # GET mostra a confirmação. Sem depender de JavaScript.
    return render(request, 'pacientes/confirmar_inativacao.html', {
        'menu': 'pacientes',
        'paciente': paciente,
    })


@login_required
def reativar(request, paciente_id):
    paciente = _obter(request, paciente_id)
    if request.method == 'POST':
        paciente.status = 'ativo'
        paciente.save(update_fields=['status', 'atualizado_em'])
        messages.success(request, f'{paciente.nome_de_tratamento} voltou a ser atendido.')
    return redirect(destino_seguro(request, request.POST.get('proximo'), 'pacientes'))


@login_required
def busca(request):
    """Autocomplete da topbar."""
    termo = request.GET.get('q', '')
    encontrados = (
        Paciente.objetos.do(request.user).buscar(termo)[:6] if termo.strip() else []
    )
    return JsonResponse({'resultados': [
        {
            'id': p.pk,
            'rotulo': p.rotulo,
            'iniciais': p.iniciais,
            'cor': p.cor_avatar,
            'url': reverse('ficha_paciente', args=[p.pk]),
        }
        for p in encontrados
    ]})
