"""O tour de boas-vindas (ADR-138): aparece uma vez, no primeiro painel.

Os passos moram aqui, e não no template, para serem fáceis de reordenar e
testar. São só título e texto, um por recurso do sistema; o ícone é o mesmo do
menu (`componentes/icone.html`), para a pessoa reconhecer o lugar depois.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Passo:
    icone: str
    titulo: str
    texto: str


PASSOS = (
    Passo('usuario', 'Boas-vindas ao Exyo',
          'Este é um tour rápido pelo que você pode fazer aqui. São poucos '
          'passos e ele aparece só desta vez.'),
    Passo('pacientes', 'Seus pacientes são o ponto de partida',
          'Ao entrar, você vê a lista dos seus pacientes. De cada um você vai '
          'direto aos prontuários, agenda uma sessão ou abre a ficha — '
          'cadastro, frequência e situação financeira. Casal, família e grupo '
          'são um atendimento só, com vários pacientes e uma cobrança '
          'combinada.'),
    Passo('agenda', 'Agenda',
          'A semana com as suas sessões. O horário fixo de cada paciente se '
          'repete sozinho, e em cada sessão você registra presença, falta ou '
          'cancelamento. Bloqueie os horários em que não atende.'),
    Passo('prontuario', 'Prontuário',
          'O registro de cada sessão, numerado por paciente, com a evolução e '
          'as suas notas privativas. Depois de assinado, sai em PDF ou Word '
          'com os seus dados.'),
    Passo('financeiro', 'Financeiro',
          'A sessão registrada vira conta a receber, com o valor combinado com '
          'o paciente. Você lança os recebimentos e as despesas, e o sistema '
          'mostra o que foi pago, o que falta e o que venceu.'),
    Passo('relatorios', 'Relatórios',
          'A ocupação da sua semana, o faturado e o recebido mês a mês e o '
          'valor médio da sessão.'),
    Passo('configuracao', 'Configurações',
          'Seus dados, como e em que horários você atende, os padrões do '
          'consultório e o regime fiscal, com o histórico de cada troca.'),
    Passo('confirmar', 'Pronto!',
          'É isso. Você volta a qualquer parte pelo menu. Bom trabalho.'),
)
