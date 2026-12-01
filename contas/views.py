from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import (
    LoginView, LogoutView, PasswordResetCompleteView, PasswordResetConfirmView,
    PasswordResetDoneView, PasswordResetView,
)
from django.http import Http404, HttpResponse
from django.urls import reverse, reverse_lazy
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import servicos
from .forms import (
    PASSOS_DO_QUIZ, FormularioDeCriarConta, FormularioDeHorario, FormularioDeLogin,
    FormularioDeTrocaDeRegime, FormularioDoConsultorio,
)
from .models import HorarioAtendimento, PerfilFiscal


class Entrar(LoginView):
    template_name = 'contas/login.html'
    authentication_form = FormularioDeLogin
    redirect_authenticated_user = True


class Sair(LogoutView):
    """Só aceita POST — logout por GET permitiria deslogar alguém por link."""
    http_method_names = ['post', 'options']


class PedirNovaSenha(PasswordResetView):
    """CONT-03 — recuperação de senha.

    A tela de confirmação é a mesma para e-mail cadastrado e não cadastrado: o
    Django já se comporta assim, e é o que evita usar o formulário para
    descobrir quem tem conta.
    """

    template_name = 'contas/senha_pedir.html'
    email_template_name = 'contas/senha_email.txt'
    subject_template_name = 'contas/senha_assunto.txt'
    success_url = reverse_lazy('senha_enviada')


class SenhaEnviada(PasswordResetDoneView):
    template_name = 'contas/senha_enviada.html'


class DefinirNovaSenha(PasswordResetConfirmView):
    """O link é de uso único e expira — o Django cuida disso."""
    template_name = 'contas/senha_definir.html'
    success_url = reverse_lazy('senha_pronta')


class SenhaPronta(PasswordResetCompleteView):
    template_name = 'contas/senha_pronta.html'


def criar_conta(request):
    """A conta passa a existir, o psicólogo já entra logado e vai para o quiz.

    Corre sob o papel da web (`dispensa_escopo` na rota): ainda não há
    psicólogo autenticado de quem derivar o escopo.
    """
    if request.user.is_authenticated:
        return redirect('painel')

    formulario = FormularioDeCriarConta(request.POST or None)
    if request.method == 'POST':
        conta = formulario.save() if formulario.is_valid() else formulario.envio_repetido()
        if conta is not None:
            login(request, conta)
            return redirect('quiz', passo=1)

    return render(request, 'contas/criar_conta.html', {'formulario': formulario})


@login_required
def quiz(request, passo):
    """O que o sistema precisa saber para propor as coisas certas (ADR-094).

    Cada pergunta grava o que coletou: quem larga no meio volta de onde parou.
    A última marca o cadastro como concluído, que é o que libera o resto. Daí
    em diante o quiz não reabre — os mesmos dados se editam em Configurações,
    e o regime só troca com data.
    """
    if request.user.cadastro_completo:
        return redirect('painel')
    if not 1 <= passo <= len(PASSOS_DO_QUIZ):
        raise Http404('Passo inexistente.')
    pendente = servicos.primeira_pergunta_pendente(request.user)
    if pendente is not None and passo > pendente:
        return redirect('quiz', passo=pendente)

    classe, titulo = PASSOS_DO_QUIZ[passo - 1]
    ultimo = passo == len(PASSOS_DO_QUIZ)
    formulario = classe(request.POST or None, instance=request.user)

    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        if not ultimo:
            return redirect('quiz', passo=passo + 1)
        servicos.concluir_cadastro(request.user)
        messages.success(request, 'Cadastro concluído. Boas-vindas ao Exyo.')
        return redirect('painel')

    return render(request, 'contas/quiz.html', {
        'formulario': formulario,
        'passo': passo,
        'total': len(PASSOS_DO_QUIZ),
        'titulo': titulo,
        'ultimo': ultimo,
    })


@login_required
@require_POST
def boas_vindas_vistas(request):
    """O tour de boas-vindas foi fechado: não aparece de novo (ADR-138)."""
    servicos.marcar_boas_vindas_vistas(request.user)
    return HttpResponse(status=204)


@login_required
def configuracoes(request):
    """CFG-01 — hub com abas: absorve o antigo 'Meu consultório'.

    Perfil e Atendimento vêm do mesmo formulário; horários têm formulário
    próprio (CONT-04/CONT-05). A aba de IA/prontuário não guarda chave: a
    credencial da OpenAI é só de ambiente (P41).
    """
    formulario = FormularioDoConsultorio(
        request.POST or None, instance=request.user)

    if (request.method == 'POST' and formulario.is_valid()
            and servicos.salvar_sem_repetir_crp(formulario)):
        messages.success(request, 'Configurações atualizadas.')
        return redirect('configuracao')

    return render(request, 'contas/configuracoes.html', {
        'menu': 'configuracao',
        # Só o nome, vindo de `settings`: `contas` não pode importar `agenda`
        # (P2), e não precisa — quem sabe criar calendário é o outro lado.
        'nome_calendario': settings.GOOGLE_AGENDA_NOME,
        'formulario': formulario,
        'horarios': HorarioAtendimento.objetos.do(request.user),
        'formulario_horario': FormularioDeHorario(psicologo=request.user),
        # A sequência de perfis, por vigência, é o histórico de troca de regime.
        'perfis_fiscais': PerfilFiscal.objetos.do(request.user),
        'formulario_regime': FormularioDeTrocaDeRegime(),
    })


def _mostrar_erros(request, formulario) -> None:
    for erros in formulario.errors.values():
        for erro in erros:
            messages.error(request, erro)


@login_required
@require_POST
def trocar_regime(request):
    """Encerra o regime vigente na véspera e abre o novo a partir da data."""
    formulario = FormularioDeTrocaDeRegime(request.POST)
    if formulario.is_valid():
        dia = formulario.cleaned_data['a_partir_de']
        try:
            perfil = servicos.definir_regime_fiscal(
                request.user, formulario.cleaned_data['regime'], dia)
        except servicos.MudancaDeRegimeInvalida as erro:
            messages.error(request, str(erro))
        else:
            messages.success(
                request,
                f'A partir de {dia:%d/%m/%Y} você atende como '
                f'{perfil.get_regime_display().lower()}. O que veio antes continua '
                f'como estava.')
    else:
        _mostrar_erros(request, formulario)
    return redirect(reverse('configuracao') + '#regime')


@login_required
def consultorio(request):
    """Rota antiga: 'Meu consultório' foi absorvido por Configurações (CFG-01)."""
    return redirect('configuracao')


@login_required
def adicionar_horario(request):
    if request.method != 'POST':
        return redirect('configuracao')

    formulario = FormularioDeHorario(request.POST, psicologo=request.user)
    if formulario.is_valid():
        formulario.save()
        messages.success(request, 'Horário adicionado.')
    else:
        _mostrar_erros(request, formulario)

    return redirect('configuracao')


@login_required
def remover_horario(request, horario_id):
    if request.method == 'POST':
        horario = get_object_or_404(
            HorarioAtendimento.objetos.do(request.user), pk=horario_id)
        horario.delete()
        messages.success(request, 'Horário removido.')
    return redirect('configuracao')
