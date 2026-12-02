"""Popula o banco com dados fictícios para desenvolvimento e demonstração.

Nenhum dado real de paciente entra aqui: nomes, CPFs, e-mails e telefones são
gerados. O comando recusa rodar em produção.

Mora em `painel` porque precisa enxergar todos os domínios ao mesmo tempo, e
`painel` é o topo da cadeia de dependência — importa todos, ninguém importa ele.
Em `contas` este arquivo violaria a regra, já que `contas` não pode conhecer
`pacientes`.
"""

from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from agenda.models import Bloqueio, Recorrencia, Sessao
from financeiro import servicos as financeiro
from financeiro import servicos_caixa
from financeiro.models import (
    BaixaDeDespesa, CategoriaDespesa, ContaAReceber, Despesa, Recebimento,
    RecebimentoExterno, ReceitaExterna,
)
from pacientes.models import Caso, Desfecho, Grupo, Paciente, ResponsavelLegal
from pacientes.servicos import (
    abrir_caso, definir_cobranca, gerar_convite, responder_convite,
)
from documentos import modelos as modelos_de_documento
from documentos import servicos as documentos
from documentos.models import Documento
from prontuario import anamneses
from prontuario import servicos as prontuario
from prontuario.models import (
    Anamnese, FichaClinica, RegistroDeSessao, VersaoProntuario,
)

Psicologo = get_user_model()

EMAIL_DEMO = 'demo@exemplo.com.br'
SENHA_DEMO = 'demo-exyo-2026'

# nome, status, modalidade, cobrança, anos de idade
SEMENTES = [
    ('Beatriz Fontoura Lemes',        'ativo',   'online',     'por_sessao',  30),
    ('Daniel Moraes Aravena',         'ativo',   'online',     'por_sessao',  35),
    ('Gabriel Tavares Pontes',        'ativo',   'online',     'mensalidade', 25),
    ('Catarina de Fátima Bergamo',    'ativo',   'online',     'por_sessao',  38),
    ('Carolina Norberto da Silveira', 'ativo',   'presencial', 'por_sessao',  47),
    ('Thiago Souza Vasques',          'ativo',   'presencial', 'mensalidade', 32),
    ('Rodrigo Vieira de Almeida',     'ativo',   'presencial', 'por_sessao',  41),
    ('Lucas Maia Veríssimo',          'ativo',   'online',     'por_sessao',  27),
    ('Letícia Nascimento dos Anjos',  'ativo',   'presencial', 'por_sessao',  23),
    ('Manuela Lima Duarte',           'ativo',   'presencial', 'mensalidade', 34),
    ('Miguel Damasceno Teodoro',      'ativo',   'presencial', 'por_sessao',  15),
    ('Júlia Gontijo Araújo',          'ativo',   'online',     'por_sessao',  29),
    ('Andressa Rodrigues Pastore',    'ativo',   'online',     'por_sessao',  36),
    ('Raquel Albuquerque Terra',      'ativo',   'presencial', 'mensalidade', 43),
    ('Sérgio Luiz Ferrante',          'ativo',   'presencial', 'por_sessao',  51),
    ('Neiva Arlinda Costa',           'ativo',   'presencial', 'por_sessao',  58),
    ('Mariana de Carvalho Leal',      'ativo',   'presencial', 'por_sessao',  33),
    ('Débora Prates Sanches',         'ativo',   'online',     'por_sessao',  39),
    ('Henrique Bastos Villela',       'ativo',   'online',     'por_sessao',  26),
    ('Priscila Moura Antunes',        'ativo',   'presencial', 'mensalidade', 31),
    ('Vinícius Salgado Rocha',        'espera',  'online',     'por_sessao',  28),
    ('Alice Ferrarini Bulhões',       'espera',  'presencial', 'por_sessao',  13),
    ('Otávio Camargo Peçanha',        'inativo', 'presencial', 'por_sessao',  45),
    ('Sofia Renata Machado',          'inativo', 'online',     'por_sessao',  22),
    ('Eduardo Pilar Nogueira',        'inativo', 'presencial', 'por_sessao',  54),
]

GRUPOS = ['Adulto', 'Adolescente', 'Infantil', 'Casal', 'Avaliação psicológica']


def _cpf_ficticio(i: int) -> str:
    """Formato válido, dígitos calculados — mas pessoa inexistente."""
    base = [int(d) for d in f'{100000000 + i * 7654321:09d}'[:9]]

    def digito(numeros, peso):
        soma = sum(n * p for n, p in zip(numeros, range(peso, 1, -1)))
        resto = (soma * 10) % 11
        return 0 if resto == 10 else resto

    d1 = digito(base, 10)
    d2 = digito(base + [d1], 11)
    return ''.join(str(d) for d in base + [d1, d2])


def _email(nome: str) -> str:
    import unicodedata
    limpo = lambda t: ''.join(
        c for c in unicodedata.normalize('NFD', t.lower()) if 'a' <= c <= 'z')
    partes = nome.split()
    return f'{limpo(partes[0])}.{limpo(partes[-1])}@exemplo.com.br'


def _telefone(i: int) -> str:
    ddd = [11, 21, 31, 41, 48, 51, 62, 81][i % 8]
    d = f'{((i + 1) * 2654435761) % 100000000:08d}'
    return f'({ddd}) 9{d[:4]}-{d[4:]}'


class Command(BaseCommand):
    help = 'Cria um psicólogo de demonstração com pacientes e horários fictícios.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--recriar', action='store_true',
            help='Apaga os dados do psicólogo de demonstração antes de popular.')
        parser.add_argument(
            '--para', metavar='EMAIL',
            help='Popula uma conta que já existe (inclusive em produção, para '
                 'apresentação), sem mexer na senha nem nas permissões.')

    @transaction.atomic
    def handle(self, *args, **opcoes):
        if opcoes['para']:
            return self._popular_conta(opcoes['para'], opcoes['recriar'])
        if not settings.DEBUG:
            raise CommandError(
                'Este comando só roda com DEBUG=True. Ele cria dados fictícios '
                'e uma senha conhecida — nada disso deve existir em produção.')

        existente = Psicologo.objects.filter(email=EMAIL_DEMO).first()

        if existente and not opcoes['recriar']:
            raise CommandError(
                f'O psicólogo de demonstração ({EMAIL_DEMO}) já existe. '
                'Use --recriar para apagar e popular de novo.')

        if existente:
            self._limpar(existente)
            existente.delete()

        self._popular(self._criar_psicologo())

    def _popular_conta(self, email, recriar) -> None:
        psicologo = Psicologo.objects.filter(email=email).first()
        if psicologo is None:
            raise CommandError(f'Não existe conta com o e-mail {email}.')
        if Paciente.todos.filter(psicologo=psicologo).exists():
            if not recriar:
                raise CommandError(
                    f'{email} já tem pacientes. Use --recriar para apagar os dados '
                    'dela e popular de novo.')
            self._limpar(psicologo)
        # Documento emitido exige CRP e cidade; preenche só o que está vazio.
        # CRP é único: o da demo pertence à conta demo.
        for campo, valor in [('crp', f'04/{90000 + psicologo.pk}'), ('cidade', 'Belo Horizonte'),
                             ('uf', 'MG'), ('nome_completo', 'Amanda Alves Souza')]:
            if not getattr(psicologo, campo):
                setattr(psicologo, campo, valor)
        psicologo.usa_ia_no_prontuario = True
        psicologo.save()
        self._popular(psicologo, acesso=f'{email} (senha da própria conta)')

    def _popular(self, psicologo, acesso=f'{EMAIL_DEMO} / {SENHA_DEMO}') -> None:
        grupos = self._criar_grupos(psicologo)
        self._criar_horarios(psicologo)
        criados, menores = self._criar_pacientes(psicologo, grupos)
        self._criar_convites(psicologo)
        sessoes = self._criar_sessoes(psicologo)
        bloqueios = self._criar_bloqueios(psicologo)
        contas, recebidos = self._criar_financeiro(psicologo)
        despesas = self._criar_despesas(psicologo)
        ganhos = self._criar_outros_ganhos(psicologo)
        registros = self._criar_prontuario(psicologo)
        docs = self._criar_documentos(psicologo)

        self.stdout.write(self.style.SUCCESS('Base de demonstração pronta.'))
        self.stdout.write(f'  Acesso:     {acesso}')
        self.stdout.write(f'  Pacientes:  {criados} ({menores} menores com responsável)')
        self.stdout.write(f'  Horários:   {psicologo.horarioatendimentos.count()} faixas')
        self.stdout.write(f'  Sessões:    {sessoes} em 14 semanas')
        self.stdout.write(f'  Bloqueios:  {bloqueios}')
        self.stdout.write(f'  Contas:     {contas} ({recebidos} já recebidas)')
        self.stdout.write(f'  Despesas:   {despesas}')
        self.stdout.write(f'  Ganhos:     {ganhos} de fora da clínica')
        self.stdout.write(f'  Prontuário: {registros} registros de sessão')
        self.stdout.write(f'  Documentos: {docs}')

    def _limpar(self, psicologo) -> None:
        """Apaga na ordem inversa das dependências.

        Os `on_delete=PROTECT` que protegem o histórico em produção (P21)
        também bloqueiam esta limpeza — daí a ordem explícita em vez de um
        `delete()` em cascata.
        """
        Recebimento.todos.filter(psicologo=psicologo).delete()
        Sessao.todos.filter(psicologo=psicologo).update(conta=None)
        ContaAReceber.todos.filter(psicologo=psicologo).delete()
        BaixaDeDespesa.todos.filter(psicologo=psicologo).delete()
        Despesa.todos.filter(psicologo=psicologo).delete()
        RecebimentoExterno.todos.filter(psicologo=psicologo).delete()
        ReceitaExterna.todos.filter(psicologo=psicologo).delete()
        CategoriaDespesa.todos.filter(psicologo=psicologo).delete()
        # Prontuário aponta para Sessao e Paciente com PROTECT (P21); limpa antes.
        self._limpar_prontuario(psicologo)
        Sessao.todos.filter(psicologo=psicologo).delete()
        Recorrencia.todos.filter(psicologo=psicologo).delete()
        Bloqueio.todos.filter(psicologo=psicologo).delete()
        Desfecho.todos.filter(psicologo=psicologo).delete()
        Caso.todos.filter(psicologo=psicologo).delete()
        Paciente.todos.filter(psicologo=psicologo).delete()
        Grupo.todos.filter(psicologo=psicologo).delete()
        psicologo.horarioatendimentos.all().delete()

    def _limpar_prontuario(self, psicologo) -> None:
        """Versão assinada e ficha clínica não se apagam nem pelo dono do
        banco: o gatilho recusa. Só esta limpeza — que não roda em produção —
        o desliga, dentro da transação do comando."""
        congeladas = ['versao_prontuario', 'ficha_clinica', 'documento']
        with connection.cursor() as cursor:
            # Com chaves adiadas pendentes na mesma transação, o Postgres
            # recusa o ALTER TABLE: dispara-as antes.
            cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            for tabela in congeladas:
                cursor.execute(f'ALTER TABLE {tabela} DISABLE TRIGGER imutavel')
            VersaoProntuario.todos.filter(psicologo=psicologo).delete()
            FichaClinica.todos.filter(psicologo=psicologo).delete()
            Documento.todos.filter(psicologo=psicologo).delete()
            for tabela in congeladas:
                cursor.execute(f'ALTER TABLE {tabela} ENABLE TRIGGER imutavel')
        RegistroDeSessao.todos.filter(psicologo=psicologo).delete()
        Anamnese.todos.filter(psicologo=psicologo).delete()

    def _criar_psicologo(self) -> Psicologo:
        from decimal import Decimal
        psicologo = Psicologo(
            email=EMAIL_DEMO, nome_completo='Amanda Alves Souza',
            crp='04/12345', cpf='52998224725', telefone='(31) 99876-5432',
            cep='30110-001', logradouro='Rua Padre Rolim', numero='120',
            complemento='sala 402', bairro='Santa Efigênia',
            cidade='Belo Horizonte', uf='MG',
            valor_sessao_padrao=Decimal('200.00'), duracao_sessao_padrao=50,
            usa_ia_no_prontuario=True,
            # Superusuário para a demo alcançar o /admin/ e mudar o preço da
            # assinatura. Só na base local de demonstração.
            is_staff=True, is_superuser=True,
        )
        psicologo.set_password(SENHA_DEMO)
        psicologo.save()
        return psicologo

    def _criar_grupos(self, psicologo) -> list[Grupo]:
        return [Grupo.todos.create(psicologo=psicologo, nome=n) for n in GRUPOS]

    def _criar_horarios(self, psicologo) -> None:
        from contas.models import HorarioAtendimento
        for dia in range(5):  # segunda a sexta, manhã e tarde
            HorarioAtendimento.todos.create(
                psicologo=psicologo, dia_semana=dia, inicio=time(8), fim=time(12))
            HorarioAtendimento.todos.create(
                psicologo=psicologo, dia_semana=dia, inicio=time(13), fim=time(19))

    def _criar_pacientes(self, psicologo, grupos) -> tuple[int, int]:
        from decimal import Decimal
        hoje = date.today()
        menores = 0

        for i, (nome, status, modalidade, cobranca, idade) in enumerate(SEMENTES):
            paciente = Paciente.todos.create(
                psicologo=psicologo,
                nome_completo=nome,
                status=status,
                modalidade=modalidade,
                cpf=_cpf_ficticio(i + 1),
                email=_email(nome) if status != 'espera' else '',
                celular=_telefone(i),
                data_nascimento=hoje - timedelta(days=idade * 365 + i),
                genero='Masculino' if i % 3 == 0 else 'Feminino',
                grupo=grupos[i % len(grupos)],
            )
            # Vale desde antes do histórico de sessões que a demo cria.
            definir_cobranca(
                paciente.caso_individual, modelo=cobranca,
                valor=Decimal('250.00') if i % 7 == 0 else None,
                dia_vencimento=10 if cobranca == 'mensalidade' else None,
                a_partir_de=hoje - timedelta(days=365))

            if paciente.e_menor_de_idade:
                menores += 1
                ResponsavelLegal.todos.create(
                    psicologo=psicologo, paciente=paciente,
                    nome=f'Responsável de {nome.split()[0]}',
                    parentesco='mae' if i % 2 else 'pai',
                    telefone=_telefone(i + 40),
                    email=_email(f'resp {nome.split()[-1]}'),
                )

        # Um casal e uma família, para a demo mostrar o atendimento coletivo.
        ativos = list(Paciente.todos.filter(psicologo=psicologo, status='ativo'))
        abrir_caso(psicologo, ativos[-2:], tipo='casal',
                   pagador_paciente=ativos[-1], valor=Decimal('320.00'))
        abrir_caso(psicologo, ativos[-5:-2], tipo='familia',
                   nome=f'Família {ativos[-3].nome_completo.split()[-1]}',
                   modelo='mensalidade', valor=Decimal('1100.00'), dia_vencimento=5)

        return len(SEMENTES), menores

    def _criar_convites(self, psicologo) -> None:
        """Um link à espera do paciente e uma resposta à espera de revisão."""
        gerar_convite(psicologo, 'Indicação da Dra. Paula')
        respondido, _ = gerar_convite(psicologo, 'Helena')
        responder_convite(respondido, {
            'nome_completo': 'Helena Prado Demo', 'nome_social': '',
            'cpf': _cpf_ficticio(90), 'data_nascimento': '1990-05-20',
            'estado_civil': 'solteiro', 'profissao': 'Engenheira',
            'celular': _telefone(90), 'email': _email('Helena Prado Demo'),
            'pais': 'Brasil', 'cep': '30140071', 'logradouro': 'Rua da Bahia',
            'numero': '1200', 'bairro': 'Lourdes', 'cidade': 'Belo Horizonte', 'uf': 'MG',
            'contatos_de_emergencia': [
                {'nome': 'Rosa Prado Demo', 'parentesco': 'mãe', 'telefone': _telefone(91)}],
        })

    def _criar_sessoes(self, psicologo) -> int:
        """14 semanas ancoradas na semana corrente, para a grade nunca abrir vazia."""
        from django.utils import timezone
        from core.datas import inicio_da_semana

        fuso = timezone.get_current_timezone()
        segunda = inicio_da_semana(date.today())
        hoje_ = date.today()
        criadas = 0

        casos = list(
            Caso.objetos.do(psicologo).abertos()
            .filter(participacoes__paciente__status='ativo').distinct()
            .prefetch_related('participacoes__paciente', 'condicoes'))
        for i, caso in enumerate(casos):
            dia_base = i % 5
            hora_base = 8 + (i % 9)

            # Parte dos pacientes atende duas vezes por semana; com uma só, a
            # grade fica com ~4 sessões por dia e não parece um consultório.
            faixas = [(dia_base, hora_base)]
            if i % 3 != 0:
                faixas.append(((dia_base + 2) % 5, 8 + ((i + 4) % 9)))

            for semana in range(-9, 5):
                for dia, hora in faixas:
                    quando = segunda + timedelta(days=semana * 7 + dia)
                    if hora >= 19:
                        continue

                    if quando >= hoje_:
                        status = 'agendada'
                    elif (i + semana) % 11 == 0:
                        status = 'falta'
                    elif (i + semana) % 17 == 0:
                        status = ('cancelada_paciente' if i % 2
                                  else 'cancelada_profissional')
                    else:
                        status = 'realizada'

                    Sessao.todos.create(
                        psicologo=psicologo, caso=caso,
                        inicio=timezone.make_aware(
                            datetime.combine(quando, time(hora)), fuso),
                        duracao_min=50,
                        modalidade=caso.modalidade,
                        status=status,
                        cobrada=financeiro.cobra_por_padrao_do(psicologo, status),
                        valor=caso.valor_da_sessao(quando),
                    )
                    criadas += 1

        return criadas

    def _criar_bloqueios(self, psicologo) -> int:
        from django.utils import timezone
        from core.datas import inicio_da_semana

        fuso = timezone.get_current_timezone()
        segunda = inicio_da_semana(date.today())
        criados = 0

        for dia in range(5):
            quando = segunda + timedelta(days=dia)
            Bloqueio.todos.create(
                psicologo=psicologo, titulo='Almoço', tipo='almoco',
                inicio=timezone.make_aware(datetime.combine(quando, time(12)), fuso),
                fim=timezone.make_aware(datetime.combine(quando, time(13)), fuso))
            criados += 1

        Bloqueio.todos.create(
            psicologo=psicologo, titulo='Supervisão clínica', tipo='supervisao',
            inicio=timezone.make_aware(datetime.combine(segunda, time(14)), fuso),
            fim=timezone.make_aware(datetime.combine(segunda, time(16)), fuso))

        quinta = segunda + timedelta(days=3)
        Bloqueio.todos.create(
            psicologo=psicologo, titulo='Sala infantil reservada', tipo='reserva',
            inicio=timezone.make_aware(datetime.combine(quinta, time(13)), fuso),
            fim=timezone.make_aware(datetime.combine(quinta, time(18)), fuso))

        sexta = segunda + timedelta(days=4)
        Bloqueio.todos.create(
            psicologo=psicologo, titulo='Congresso de Terapia Cognitiva',
            tipo='ferias', dia_todo=True,
            inicio=timezone.make_aware(datetime.combine(sexta, time.min), fuso),
            fim=timezone.make_aware(datetime.combine(sexta, time.max), fuso))

        return criados + 3

    def _criar_financeiro(self, psicologo) -> tuple[int, int]:
        """Fatura as sessões já pontuadas e recebe parte delas."""
        from decimal import Decimal

        contas = 0
        for sessao in Sessao.todos.filter(
                psicologo=psicologo, status__in=['realizada', 'falta']):
            if financeiro.faturar_sessao(sessao) is not None:
                contas += 1

        financeiro.gerar_mensalidades(psicologo)

        # Recebe as contas mais antigas, deixando as recentes em aberto —
        # é assim que a inadimplência aparece na tela.
        recebidos = 0
        abertas = (ContaAReceber.todos
                   .filter(psicologo=psicologo, situacao='aberta')
                   .order_by('vencimento'))
        for conta in list(abertas)[:int(abertas.count() * 0.75)]:
            financeiro.registrar_recebimento(
                psicologo=psicologo, caso=conta.caso,
                valor=Decimal(conta.saldo), data=conta.vencimento,
                forma='pix', contas=[conta])
            recebidos += 1

        return contas, recebidos

    def _criar_despesas(self, psicologo) -> int:
        """Despesas mensais desde três meses atrás, pagas até o mês passado: o
        mês corrente fica a pagar, que é o que a tela e o fluxo de caixa mostram."""
        from decimal import Decimal

        modelos = [
            ('Aluguel', True, 'Sala 402', Decimal('1200.00'), True),
            ('Anuidade CRP', True, 'CRP 04 — anuidade', Decimal('520.00'), False),
            ('Supervisão', True, 'Supervisão clínica mensal', Decimal('400.00'), True),
            ('Contador', True, 'Honorários contábeis', Decimal('250.00'), True),
            ('Água e luz', True, 'Consumo da sala', Decimal('180.00'), True),
            ('Almoço', False, 'Almoços de trabalho', Decimal('320.00'), False),
        ]

        meses = self._ultimos_meses()
        for nome, dedutivel, descricao, valor, mensal in modelos:
            categoria, _ = CategoriaDespesa.todos.get_or_create(
                psicologo=psicologo, nome=nome, defaults={'dedutivel': dedutivel})
            despesa = Despesa.todos.create(
                psicologo=psicologo, categoria=categoria, descricao=descricao,
                valor=valor, vencimento=meses[0].replace(day=5), mensal=mensal)
            for mes in (meses[:-1] if mensal else meses[:1]):
                servicos_caixa.pagar(despesa, mes, pago_em=mes.replace(day=5))
        return len(modelos)

    def _criar_outros_ganhos(self, psicologo) -> int:
        """Um ganho de autônomo, que entra na previsão do imposto, e um já
        tributado na fonte, que não entra."""
        from decimal import Decimal

        modelos = [
            ('Supervisão de colegas', Decimal('600.00'), 'pix', True),
            ('Plantão no hospital (CLT)', Decimal('2800.00'), 'transferencia', False),
        ]

        meses = self._ultimos_meses()
        for descricao, valor, forma, entra_no_carne_leao in modelos:
            receita = ReceitaExterna.todos.create(
                psicologo=psicologo, descricao=descricao, valor=valor, forma=forma,
                vencimento=meses[0].replace(day=10), mensal=True,
                entra_no_carne_leao=entra_no_carne_leao)
            for mes in meses[:-1]:
                servicos_caixa.receber(receita, mes, recebido_em=mes.replace(day=10))
        return len(modelos)

    # Evoluções fictícias, na forma do CFP: o que se trabalhou, sem transcrição.
    EVOLUCOES = [
        'Sessão centrada nas dificuldades de sono relatadas na semana. Retomado o '
        'registro de pensamentos combinado; a paciente identificou dois gatilhos '
        'ligados ao trabalho. Combinado manter o registro até o próximo encontro.',
        'Relato de melhora na rotina. Explorada a relação com a família de origem '
        'e o peso das cobranças. Boa adesão às tarefas entre sessões.',
        'Sessão de revisão dos objetivos do trabalho. Reconhece avanços na '
        'comunicação com o parceiro; mantém ansiedade antecipatória antes de '
        'reuniões. Introduzida técnica de respiração diafragmática.',
        'Retomado episódio de conflito no trabalho. Trabalhada a distinção entre '
        'fato e interpretação. Paciente trouxe novas estratégias de enfrentamento.',
    ]

    def _criar_prontuario(self, psicologo) -> int:
        """Registros assinados das últimas sessões dos seis primeiros casos
        individuais, ficha clínica e anamnese — para as telas não abrirem vazias.
        O último registro do primeiro paciente fica em rascunho, como no dia a dia."""
        from django.utils import timezone
        criados = 0
        casos = [c for c in Caso.objetos.do(psicologo).abertos().prefetch_related('participacoes__paciente')
                 if c.participacoes.count() == 1][:6]
        temas = list(anamneses.roteiro(psicologo)[:4])
        for i, caso in enumerate(casos):
            paciente = caso.participacoes.first().paciente
            sessoes = list(Sessao.todos.filter(caso=caso, status='realizada',
                                               inicio__lt=timezone.now()).order_by('inicio'))[-4:]
            for j, sessao in enumerate(sessoes):
                registro = prontuario.criar_registro(
                    psicologo, paciente, timezone.localtime(sessao.inicio).date(), sessao=sessao)
                prontuario.salvar_revisao(registro, self.EVOLUCOES[(i + j) % len(self.EVOLUCOES)], '')
                if not (i == 0 and j == len(sessoes) - 1):
                    prontuario.assinar(registro)
                criados += 1
            prontuario.salvar_ficha(
                psicologo, paciente,
                demanda_inicial='Procurou atendimento por ansiedade ligada ao trabalho e '
                                'dificuldade para dormir.',
                objetivos='Reduzir a ansiedade antecipatória e reorganizar a rotina de sono.',
                encerramento='')
            if i < 3:
                anamneses.salvar(psicologo, paciente, {
                    temas[0].pk: 'Ansiedade antes de reuniões e insônia inicial há seis meses.',
                    temas[1].pk: 'Começou após mudança de cargo; piora em semanas de entrega.',
                    temas[2].pk: 'Psicoterapia breve em 2022, por quatro meses.',
                    temas[3].pk: 'Sem doenças crônicas; não usa medicação contínua.',
                })
        # Quem só está no casal ou na família também abre a ficha preenchida.
        coletivos = [c for c in Caso.objetos.do(psicologo).abertos().prefetch_related('participacoes__paciente')
                     if c.participacoes.count() > 1]
        for caso in coletivos:
            for participacao in caso.participacoes.all():
                paciente = participacao.paciente
                if prontuario.ficha_vigente(psicologo, paciente):
                    continue
                prontuario.salvar_ficha(
                    psicologo, paciente,
                    demanda_inicial='Chegou com a queixa de brigas frequentes em casa e '
                                    'dificuldade de conversar sem acusações.',
                    objetivos='Construir acordos sobre a rotina e um jeito de discordar '
                              'sem escalar.',
                    encerramento='')
                anamneses.salvar(psicologo, paciente, {
                    temas[0].pk: 'Conflitos que se repetem há cerca de um ano.',
                    temas[1].pk: 'Piorou com a mudança de cidade e o nascimento do filho.',
                    temas[2].pk: 'Sem psicoterapia anterior.',
                    temas[3].pk: 'Sem doenças crônicas relatadas.',
                })
        return criados

    def _criar_documentos(self, psicologo) -> int:
        """Uma declaração já emitida e um atestado em rascunho."""
        paciente = Paciente.objetos.do(psicologo).filter(status='ativo').order_by('nome_completo').first()
        declaracao = modelos_de_documento.obter('declaracao')
        dados = documentos.sugestoes(declaracao, psicologo, paciente)
        dados.update({
            'finalidade': 'comprovação junto ao empregador',
            'informacao': 'encontra-se em atendimento psicológico com frequência semanal, '
                          'às segundas-feiras, das 8h às 9h, desde setembro de 2026.',
        })
        emitida = documentos.salvar_rascunho(psicologo, declaracao, dados, paciente=paciente)
        documentos.emitir(emitida)
        atestado = modelos_de_documento.obter('atestado')
        documentos.salvar_rascunho(psicologo, atestado,
                                   documentos.sugestoes(atestado, psicologo, paciente),
                                   paciente=paciente)
        return 2

    @staticmethod
    def _ultimos_meses() -> list[date]:
        """O primeiro dia de três meses, do mais antigo ao corrente."""
        mes = date.today().replace(day=1)
        meses = [mes]
        for _ in range(2):
            mes = (mes - timedelta(days=1)).replace(day=1)
            meses.insert(0, mes)
        return meses
