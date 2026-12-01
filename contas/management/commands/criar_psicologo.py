"""Cria a conta de um psicólogo, já com o cadastro concluído.

Quem chega sozinho usa a tela de criar conta e passa pelo quiz; este comando é
para a conta que nós abrimos, informando tudo de uma vez.
"""

import secrets

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

from contas.servicos import garantir_perfil_fiscal

Psicologo = get_user_model()


class Command(BaseCommand):
    help = 'Cria a conta de um psicólogo para o piloto.'

    def add_arguments(self, parser):
        parser.add_argument('email')
        parser.add_argument('nome_completo')
        parser.add_argument('--crp', default='', help='Formato região/número, ex.: 04/12345')
        parser.add_argument('--telefone', default='')
        parser.add_argument(
            '--senha', default=None,
            help='Se omitida, uma senha temporária é gerada e exibida uma única vez.',
        )
        parser.add_argument('--admin', action='store_true', help='Dá acesso ao admin do Django.')

    def handle(self, *args, **opcoes):
        email = opcoes['email'].strip().lower()

        try:
            validate_email(email)
        except ValidationError:
            raise CommandError(f'E-mail inválido: {email}')

        if Psicologo.objects.filter(email__iexact=email).exists():
            raise CommandError(f'Já existe uma conta com o e-mail {email}.')

        senha = opcoes['senha'] or secrets.token_urlsafe(12)

        psicologo = Psicologo(
            email=email,
            nome_completo=opcoes['nome_completo'].strip(),
            crp=opcoes['crp'].strip(),
            telefone=opcoes['telefone'].strip(),
            is_staff=opcoes['admin'],
            is_superuser=opcoes['admin'],
        )
        # `full_clean` roda o validador do CRP; sem ele, formato errado passaria.
        try:
            psicologo.full_clean(exclude=['password'])
        except ValidationError as erro:
            raise CommandError('; '.join(
                f'{campo}: {" ".join(msgs)}' for campo, msgs in erro.message_dict.items()
            ))

        psicologo.set_password(senha)
        psicologo.save()

        # Toda conta nasce PF (P37). Sem isto o painel fiscal não saberia o que
        # mostrar, e `pode('nfse')` negaria por falta de perfil em vez de por
        # regime — mesma resposta, motivo errado.
        perfil = garantir_perfil_fiscal(psicologo)

        self.stdout.write(self.style.SUCCESS(f'Conta criada para {psicologo.nome_completo}.'))
        self.stdout.write(f'  E-mail: {email}')
        self.stdout.write(f'  Regime fiscal: {perfil.get_regime_display()}')
        # O calendário do Google NÃO é criado aqui: `contas` está acima de
        # `agenda` na cadeia da P2 e não pode importar de lá. Quem provisiona é
        # `manage.py provisionar_calendarios`, que roda para toda a base e é
        # idempotente — melhor assim, porque também serve de backfill.
        self.stdout.write(
            '  Calendário Google: rode `manage.py provisionar_calendarios`.')
        if not opcoes['senha']:
            self.stdout.write(self.style.WARNING(f'  Senha temporária: {senha}'))
            self.stdout.write('  Anote agora: ela não será exibida de novo.')
