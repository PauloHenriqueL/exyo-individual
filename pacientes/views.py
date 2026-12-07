from datetime import date
from urllib.parse import quote

from django.contrib import messages
from django.core.paginator import Paginator
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from auditoria.api import Acao, historico_de, registrar
from contas.boas_vindas import PASSOS as PASSOS_DE_BOAS_VINDAS
from core.escopo import dispensa_escopo

from . import servicos
from .forms import (
    FormularioDeCaso, FormularioDePaciente, FormularioDoConvite,
    construir_conjunto_de_contatos, construir_conjunto_de_responsaveis,
)
from .models import STATUS, Caso, ConviteDeCadastro, Paciente


@login_required
def lista(request):
    """PAC-01 — listagem com filtro por status e busca por nome."""
    status = request.GET.get('status', 'ativo')
    busca = request.GET.get('busca', '')

    # O id do caso individual sai anotado na própria listagem (Subquery), para
    # o botão "Agendar" não disparar uma consulta por linha no template.
    caso_individual = Caso.objetos.do(request.user).filter(
        tipo='individual', participacoes__paciente=OuterRef('pk')).values('pk')[:1]
    pacientes = (
        Paciente.objetos.do(request.user)
        .com_status(status)
        .buscar(busca)
        .select_related('grupo')
        .annotate(caso_individual_id=Subquery(caso_individual))
    )

    # Uma consulta agregada em vez de uma por status.
    contagem = {s: 0 for s, _ in STATUS}
    contagem.update(Paciente.objetos.do(request.user).contar_por_status())

    return render(request, 'pacientes/lista.html', {
        'menu': 'pacientes',
        'aba': 'espera' if status == 'espera' else 'lista',
        'pacientes': pacientes,
        'status': status,
        'busca': busca,
        'contagem': contagem,
        'opcoes_status': STATUS,
        'url_novo': reverse('novo_paciente'),
        # A lista de pacientes é a tela de abertura (o painel saiu): o tour de
        # boas-vindas, que morava lá, aparece aqui na primeira vez.
        'boas_vindas': (PASSOS_DE_BOAS_VINDAS
                        if request.user.boas_vindas_vistas_em is None else None),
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


def _salvar_paciente(request, paciente=None, convite=None):
    """PAC-02, PAC-03 e PAC-04 — o mesmo fluxo cria e edita.

    Com `convite`, o cadastro nasce preenchido com o que o paciente respondeu
    pelo link, e salvar é aceitar: vale a mesma validação de qualquer cadastro.
    """
    dados = request.POST or None
    # Só na abertura: no envio, o Django compara cada linha de contato com o
    # valor inicial, e a que o psicólogo não alterou seria tida como vazia.
    do_paciente, dos_contatos = (
        servicos.iniciais_do_convite(convite) if convite and dados is None else (None, None))
    formulario = FormularioDePaciente(
        dados, instance=paciente, psicologo=request.user, initial=do_paciente)

    responsaveis = construir_conjunto_de_responsaveis(
        dados=dados, paciente=paciente,
        e_menor=_e_menor_no_envio(formulario), psicologo=request.user)
    contatos = construir_conjunto_de_contatos(
        dados=dados, paciente=paciente, psicologo=request.user, iniciais=dos_contatos)

    if request.method == 'POST':
        # `is_valid()` de todos precisa rodar, senão os outros blocos de erro
        # não aparecem na tela e o usuário corrige um problema por vez.
        validos = [formulario.is_valid(), responsaveis.is_valid(), contatos.is_valid()]

        if all(validos):
            with transaction.atomic():
                salvo = formulario.save()
                for conjunto in (responsaveis, contatos):
                    conjunto.instance = salvo
                    conjunto.save()
                if convite is not None:
                    servicos.aceitar_convite(convite, salvo)

            if convite is not None:
                messages.success(request, f'{salvo.nome_de_tratamento} foi cadastrado.')
                return redirect('convites_de_cadastro')
            if paciente is None:
                messages.success(request, f'{salvo.nome_de_tratamento} foi cadastrado.')
                return redirect('pacientes')

            messages.success(request, 'Cadastro atualizado.')
            return redirect('editar_paciente', paciente_id=salvo.pk)

    if paciente is not None and request.method == 'GET':
        registrar(Acao.VER, paciente)  # o formulário mostra o cadastro inteiro
    return render(request, 'pacientes/formulario.html', {
        'menu': 'pacientes',
        'formulario': formulario,
        'responsaveis': responsaveis,
        'contatos': contatos,
        'paciente': paciente,
        'convite': convite,
    })


@login_required
def novo(request):
    return _salvar_paciente(request)


@login_required
def editar(request, paciente_id):
    return _salvar_paciente(request, _obter(request, paciente_id))


@login_required
def acessos(request, paciente_id):
    """A trilha de auditoria do paciente: quem viu, criou, alterou e exportou.

    Junta o que é dele (cadastro, responsável, prontuário) e o que é dos
    atendimentos de que participa (sessões, contas). Mostra nomes de campo,
    nunca valores.
    """
    paciente = _obter(request, paciente_id)
    casos = Caso.objetos.do(request.user).do_paciente(paciente)
    pagina = Paginator(
        historico_de(request.user, paciente, *casos), 50,
    ).get_page(request.GET.get('pagina'))
    return render(request, 'pacientes/acessos.html', {
        'menu': 'pacientes',
        'aba': 'acessos',
        'paciente': paciente,
        'pagina': pagina,
    })


# ── Atendimentos coletivos: casal, família e grupo ──────────────────────────
#
# Encerrar e retomar moram em `agenda`, e a ficha, em `painel`: as duas
# precisam enxergar a agenda, que este app não pode importar.

@login_required
def casos(request):
    return render(request, 'pacientes/casos.html', {
        'menu': 'pacientes',
        'aba': 'casos',
        'casos': (Caso.objetos.do(request.user).coletivos()
                  .prefetch_related('participacoes__paciente', 'condicoes', 'desfechos')),
    })


def _salvar_caso(request, caso=None):
    formulario = FormularioDeCaso(
        request.POST or None, psicologo=request.user, caso=caso)

    if request.method == 'POST' and formulario.is_valid():
        salvo = formulario.save()
        messages.success(
            request,
            'Atendimento atualizado.' if caso else f'Atendimento de {salvo.rotulo} criado.')
        return redirect(salvo.get_absolute_url())

    return render(request, 'pacientes/formulario_caso.html', {
        'menu': 'pacientes',
        'formulario': formulario,
        'caso': caso,
    })


@login_required
def novo_caso(request):
    return _salvar_caso(request)


@login_required
def editar_caso(request, caso_id):
    caso = get_object_or_404(
        Caso.objetos.do(request.user).coletivos().com_participantes(), pk=caso_id)
    return _salvar_caso(request, caso)


# ── Link para o paciente se cadastrar sozinho ───────────────────────────────

_LINK_RECEM_GERADO = 'convite_recem_gerado'
_ORDEM_DOS_CONVITES = {'respondido': 0, 'aguardando': 1, 'expirado': 2, 'cadastrado': 3}


@login_required
def convites(request):
    """Os links gerados: primeiro o que espera revisão, depois o resto."""
    contexto = {
        'menu': 'pacientes',
        'aba': 'convites',
        'convites': sorted(
            ConviteDeCadastro.objetos.do(request.user).select_related('paciente')[:100],
            key=lambda convite: _ORDEM_DOS_CONVITES[convite.situacao]),
        'validade': servicos.VALIDADE_DO_CONVITE.days,
    }
    # O link em claro só existe agora, logo depois de gerar: no banco fica o
    # hash. Sai da sessão ao ser lido.
    recem = request.session.pop(_LINK_RECEM_GERADO, None)
    if recem:
        link = request.build_absolute_uri(
            reverse('cadastro_pelo_paciente', args=[recem['token']]))
        mensagem = (f'Olá! Para começarmos, preencha seu cadastro neste link: {link} '
                    f'Ele vale por {contexto["validade"]} dias e só pode ser enviado uma vez.')
        contexto.update(link=link, rotulo_do_link=recem['rotulo'],
                        whatsapp=f'https://wa.me/?text={quote(mensagem)}')
    return render(request, 'pacientes/convites.html', contexto)


@login_required
def gerar_convite(request):
    if request.method == 'POST':
        rotulo = request.POST.get('rotulo', '')[:120]
        _, token = servicos.gerar_convite(request.user, rotulo)
        request.session[_LINK_RECEM_GERADO] = {'token': token, 'rotulo': rotulo}
    return redirect('convites_de_cadastro')


@login_required
def revisar_convite(request, convite_id):
    """A resposta do paciente no formulário de cadastro; salvar é aceitar.

    `select_for_update`: dois envios ao mesmo tempo não criam dois pacientes —
    o segundo espera o primeiro e já não encontra o convite por aceitar.
    """
    convite = get_object_or_404(
        ConviteDeCadastro.objetos.do(request.user).select_for_update(),
        pk=convite_id, respondido_em__isnull=False, aceito_em__isnull=True)
    return _salvar_paciente(request, convite=convite)


@login_required
def cancelar_convite(request, convite_id):
    """Apaga o link e o que tiver sido respondido nele. O que já virou
    cadastro fica."""
    convite = get_object_or_404(
        ConviteDeCadastro.objetos.do(request.user), pk=convite_id, aceito_em__isnull=True)
    if request.method == 'POST':
        convite.delete()
        messages.success(
            request, 'Link cancelado. O que tinha sido respondido nele foi apagado.')
    return redirect('convites_de_cadastro')


_CODIGO_DO_BECO = {'invalido': 404, 'expirado': 410}


@dispensa_escopo
def cadastro_pelo_paciente(request, token):
    """`/cadastro/<token>/` — a única tela pública com dado de paciente.

    Anônima, e sob o papel da web mesmo se houver alguém logado: só alcança a
    linha do convite cujo token foi apresentado, e só para respondê-la uma
    vez. Uma consulta a `Paciente` escrita aqui seria recusada pelo banco.
    """
    convite = servicos.apresentar_convite(token)
    if convite is None:
        estado = 'invalido'
    elif convite.situacao == 'aguardando':
        estado = None
    else:
        estado = 'expirado' if convite.situacao == 'expirado' else 'respondido'

    formulario = None
    if estado is None:
        formulario = FormularioDoConvite(request.POST or None)
        if request.method == 'POST' and formulario.is_valid():
            enviado = servicos.responder_convite(convite, formulario.respostas())
            estado = 'enviado' if enviado else 'respondido'

    contexto = {'psicologo': convite and convite.psicologo.nome_completo}
    if estado is None:
        resposta = render(request, 'pacientes/cadastro_publico.html',
                          {**contexto, 'formulario': formulario})
    else:
        resposta = render(request, 'pacientes/cadastro_publico_fim.html',
                          {**contexto, 'estado': estado},
                          status=_CODIGO_DO_BECO.get(estado, 200))
    # O token está na URL: nada de mandá-la como referência para fora, nem de
    # guardar a página. `same-origin`, e não `no-referrer`: sob HTTPS o Django
    # exige `Origin` ou `Referer` para aceitar o POST, e o navegador embutido
    # do WhatsApp — por onde o link viaja — nem sempre manda `Origin`.
    resposta['Referrer-Policy'] = 'same-origin'
    resposta['Cache-Control'] = 'no-store'
    resposta['X-Robots-Tag'] = 'noindex, nofollow'
    return resposta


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
