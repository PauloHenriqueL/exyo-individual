"""Os temas sugeridos de anamnese: o roteiro com que cada conta começa.

É só a sugestão inicial. Depois de criado o roteiro, quem manda é o psicólogo:
acrescenta, renomeia, reordena e arquiva (`anamneses.py`).
"""

# (título, o que anotar)
TEMAS_SUGERIDOS: tuple[tuple[str, str], ...] = (
    ('Queixa principal',
     'O que trouxe a pessoa, nas palavras dela.'),
    ('História da queixa',
     'Quando começou, como evoluiu, o que piora e o que alivia, o que já tentou.'),
    ('Tratamentos anteriores',
     'Psicoterapia, acompanhamento psiquiátrico, internações — quando, com quem, como foi.'),
    ('Saúde geral',
     'Doenças, cirurgias, condições crônicas e medicamentos em uso, conforme o relato.'),
    ('Sono, alimentação e uso de substâncias',
     'Padrão de sono e de alimentação; álcool, tabaco e outras substâncias.'),
    ('História familiar',
     'Com quem mora, composição da família, clima das relações, histórico de saúde mental.'),
    ('Desenvolvimento e infância',
     'Para criança e adolescente: gestação, parto, marcos do desenvolvimento, escola. '
     'Para adulto: o que for relevante da infância e da adolescência.'),
    ('Escolaridade e trabalho',
     'Formação, ocupação atual, satisfação e dificuldades no trabalho ou nos estudos.'),
    ('Relacionamentos e rede de apoio',
     'Vida afetiva, amizades, com quem conta quando precisa.'),
    ('Rotina e lazer',
     'Como é um dia comum; o que faz por prazer; atividade física.'),
    ('Expectativas com a terapia',
     'O que espera da terapia, e o que seria melhorar.'),
    ('Observações do psicólogo',
     'Impressões suas da entrevista. É registro seu.'),
)
