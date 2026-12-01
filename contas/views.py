from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import (
    LoginView, LogoutView, PasswordResetCompleteView, PasswordResetConfirmView,
    PasswordResetDoneView, PasswordResetView,
)
from django.urls import reverse_lazy
from django.shortcuts import get_object_or_404, redirect, render

from .forms import FormularioDeHorario, FormularioDeLogin, FormularioDoConsultorio
from .models import HorarioAtendimento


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


@login_required
def configuracoes(request):
    """CFG-01 — hub com abas: absorve o antigo 'Meu consultório'.

    Perfil e Atendimento vêm do mesmo formulário; horários têm formulário
    próprio (CONT-04/CONT-05). A aba de IA/prontuário não guarda chave: a
    credencial da OpenAI é só de ambiente (P41).
    """
    formulario = FormularioDoConsultorio(
        request.POST or None, instance=request.user)

    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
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
    })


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
        for erros in formulario.errors.values():
            for erro in erros:
                messages.error(request, erro)

    return redirect('configuracao')


@login_required
def remover_horario(request, horario_id):
    if request.method == 'POST':
        horario = get_object_or_404(
            HorarioAtendimento.objetos.do(request.user), pk=horario_id)
        horario.delete()
        messages.success(request, 'Horário removido.')
    return redirect('configuracao')
