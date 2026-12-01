"""Catálogo fechado de abordagens e de outras áreas de atuação (ADR-107).

Lista fechada, e não texto livre, por causa da **contagem**: escrito à mão,
"Psicanálise", "psicanálise" e "Psicanalise" são três respostas, e não dá para
saber quantas pessoas de cada abordagem usam o sistema. O que se guarda é o
**código**, não o rótulo: se o texto da tela mudar, a contagem continua inteira.

Duas fronteiras que o catálogo mantém de propósito:

- **Abordagem é como a pessoa trabalha; área é o que ela faz além da clínica.**
  Avaliação neuropsicológica é área, não abordagem — nas duas listas, a mesma
  pessoa seria contada duas vezes. ABA ficou nas abordagens porque quem é ABA
  se apresenta assim.
- **Quem não está na lista marca OUTRA e escreve.** Sem essa saída, quem tem
  uma abordagem não prevista trava no cadastro ou marca algo errado. O que vem
  por OUTRA fica separado, para ser lido e promovido quando repetir.
"""

OUTRA = 'OUTRA'

# Em ordem alfabética pelo rótulo, com OUTRA por último: a lista é lida
# procurando um nome conhecido. "Humanista-existencial", "abordagem centrada na
# pessoa", "fenomenologia existencial" e "daseinsanálise" são da mesma família
# e estão separadas de propósito — quem se identifica com uma não se identifica
# com as outras.
ABORDAGENS = (
    ('ABA', 'ABA (análise do comportamento aplicada)'),
    ('CENTRADA_NA_PESSOA', 'Abordagem centrada na pessoa'),
    ('ACT', 'ACT (terapia de aceitação e compromisso)'),
    ('ANALISE_DO_COMPORTAMENTO', 'Análise do comportamento'),
    ('DASEINSANALISE', 'Daseinsanálise'),
    ('FENOMENOLOGIA_EXISTENCIAL', 'Fenomenologia existencial'),
    ('GESTALT', 'Gestalt-terapia'),
    ('HUMANISTA_EXISTENCIAL', 'Humanista-existencial'),
    ('LOGOTERAPIA', 'Logoterapia'),
    ('PSICANALISE', 'Psicanálise'),
    ('PSICODRAMA', 'Psicodrama'),
    ('PSICOLOGIA_ANALITICA', 'Psicologia analítica'),
    ('PSICOLOGIA_COGNITIVA', 'Psicologia cognitiva'),
    ('PSICOLOGIA_SOCIAL_CRITICA', 'Psicologia social crítica'),
    ('SISTEMICA', 'Sistêmica'),
    ('TCC', 'Terapia cognitivo-comportamental (TCC)'),
    ('DBT', 'Terapia comportamental dialética (DBT)'),
    ('TERAPIA_DO_ESQUEMA', 'Terapia do esquema'),
    (OUTRA, 'Outra'),
)

AREAS = (
    ('AVALIACAO_NEUROPSICOLOGICA', 'Avaliação neuropsicológica'),
    ('AVALIACAO_PSICOLOGICA', 'Avaliação psicológica e laudos'),
    ('DOCENCIA', 'Docência e formação'),
    ('ORIENTACAO_PROFISSIONAL', 'Orientação profissional e de carreira'),
    ('PSICOLOGIA_DO_ESPORTE', 'Psicologia do esporte'),
    ('PSICOLOGIA_HOSPITALAR', 'Psicologia hospitalar'),
    ('PSICOLOGIA_JURIDICA', 'Psicologia jurídica e perícia'),
    ('PSICOLOGIA_ORGANIZACIONAL', 'Psicologia organizacional'),
    ('SUPERVISAO', 'Supervisão clínica'),
    (OUTRA, 'Outra'),
)


def descrever(codigos, catalogo, escrito: str = '') -> str:
    """Os rótulos, na ordem do catálogo, com o que veio por OUTRA no fim.

    Para mostrar, nunca para contar.
    """
    nomes = [rotulo for codigo, rotulo in catalogo if codigo in codigos and codigo != OUTRA]
    if OUTRA in codigos and escrito:
        nomes.append(escrito)
    return ', '.join(nomes)
