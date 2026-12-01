# Documentação do projeto

Ponto de partida para quem chega agora — pessoa ou IA. Diz o que o produto é, em
que estado está, como rodar, quais decisões já foram tomadas e onde cada coisa
mora.

**Leia isto antes de propor qualquer coisa.** Boa parte do que parece faltar já
foi decidido, e boa parte do que parece simples já mordeu alguém.

---

## 1. O produto

**Hamilton individual** — ERP para o psicólogo clínico autônomo organizar
**agenda** e **finanças**. Produto da Allos, irmão do `all_os` (plataforma de
simulação clínica), de onde herda a identidade visual.

- **Modelo:** SaaS B2B. Meta inicial de ~30 psicólogos.
- **Piloto: gratuito.** Sem cobrança, sem Asaas, sem Google Agenda (P16 e N2).
- **Cada psicólogo é um tenant isolado.** Não existe secretária, não existe
  equipe, não existe papel (P1).
- **Não intermediamos dinheiro de paciente.** O psicólogo recebe no Pix dele; nós
  apenas registramos o que entrou.

### Fora de escopo agora

- **Prontuário via IA** (áudio → transcrição → prontuário) — outro time.
- **Receita Saúde e Carnê-Leão (conta PF)** — continua fora: não existe API
  oficial, e a Rebots é RPA. Pesquisa em `complicacoes.md` parte 2 e
  `historico.md` seção 9.
- **NFS-e da conta PJ** — **entrou**: `PJ-00` a `PJ-04` implementadas atrás de
  adapter, com emissor falso por padrão (`FISCAL_ATIVO=0`).
- **Asaas** — entra depois do piloto validado.
- **Google Agenda** — **voltou ao escopo** com a P31: virou calendário nosso
  compartilhado com o psicólogo (modelo Psicomanager), sem OAuth e sem
  verificação. Stories `GCAL-01..05` em `entregue.md`.
- **LGPD e conformidade** — o texto jurídico é do jurídico. **Ressalva:** os
  fatos que a Política de Privacidade precisa declarar (que dado, onde fica, por
  quanto tempo, com quem é compartilhado) são nossos e ninguém de fora consegue
  escrever. Inventário em `lgpd-publicacao.md`. Deixou de ser bloqueante do
  Google com a P31, mas continua sendo exigência da LGPD.

---

## 2. Estado atual

### Pronto

**As 55 stories entregues estão em `entregue.md`.** O piloto (37 stories) mais
o que veio depois dele: Google Agenda por calendário compartilhado, e-mail com
`.ics` ao paciente, NFS-e da conta PJ e livro caixa com previsão do carnê-leão.

O que falta é operacional — provisionar Neon e Render, configurar SMTP e criar
as contas dos psicólogos. Ver `demandas.md`.

### Não existe, por decisão

Assinatura via Asaas (P16) volta ao escopo depois do piloto validado — falta
preço e ciclo (N4). O Google Agenda **já voltou** (P31) e está entregue.
Prontuário via IA é de outro time. Do fiscal, a conta PJ e a previsão do
carnê-leão estão prontas; a exportação para o Carnê-Leão Web (PF-04) e o
Receita Saúde continuam fora — não existe API oficial, e a pesquisa está em
`complicacoes.md` parte 2.

### Como rodar

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Postgres local; ajuste DATABASE_URL no .env se precisar
createdb hamilton_dev

.venv/bin/python manage.py migrate
.venv/bin/python manage.py criar_psicologo voce@exemplo.com "Seu Nome" --crp 04/12345
.venv/bin/python manage.py runserver
```

Abra <http://localhost:8000/entrar/>. Não precisa de Node nem de build: o CSS é
escrito à mão em `static/css/hamilton.css`.

```bash
.venv/bin/python manage.py test --noinput          # a suíte inteira (356 testes)
.venv/bin/python manage.py popular_demo            # base de demonstração
.venv/bin/python manage.py estender_recorrencias   # o que o cron diário faz
.venv/bin/python manage.py gerar_mensalidades      # o que o cron mensal faz
.venv/bin/python manage.py sincronizar_google      # espelha sessões pendentes (de hora em hora)
.venv/bin/python manage.py enviar_agenda_mensal    # e-mail mensal ao paciente (dia 1)
.venv/bin/python manage.py provisionar_calendarios # cria calendário de quem não tem
.venv/bin/python manage.py verificar_google        # vigia a credencial (G22)
.venv/bin/python manage.py sincronizar_fiscal      # reconcilia NFS-e com o fornecedor
```

O `popular_demo` cria `demo@exemplo.com.br` / `demo-hamilton-2026` com 25
pacientes fictícios, grupos e horários. Recusa rodar com `DEBUG=False` e recusa
sobrescrever base já populada — use `--recriar` para isso.

O `--noinput` evita a pergunta interativa quando sobra um banco de teste órfão.

---

## 3. Arquitetura

### Apps e direção de dependência

```
contas  ←  pacientes  ←  agenda  ←  financeiro  ←  painel
       core (sem models: utilidades, bases abstratas, verificações)
```

A seta é a direção **permitida** do import: `financeiro` pode importar `agenda`;
`agenda` **nunca** importa `financeiro`.

| App | Responsabilidade |
|---|---|
| `core` | Bases abstratas, mixins, verificações, formatação de data, filtros de template. **Nenhum model concreto.** |
| `contas` | `Psicologo` — usuário e tenant ao mesmo tempo. Login, criação de conta, padrões do consultório. |
| `pacientes` | Cadastro, ficha, grupo, responsável legal |
| `agenda` | Sessão, recorrência, bloqueio, geometria da grade |
| `financeiro` | Conta a receber, recebimento, despesa e a regra de faturamento |
| `painel` | Apresentação e composição: a tela de abertura e tudo que precisa enxergar todos os domínios, como o comando de seed (P23) |

**Como o ciclo é evitado:** `ContaAReceber` não aponta para `Sessao`. É
`Sessao.conta` que aponta para a conta, por **referência textual**
(`ForeignKey('financeiro.ContaAReceber')`), sem `import`. A regra de faturamento
mora em `financeiro/servicos.py`, que é quem pode importar `agenda`.

Isso não é convenção de papel: `core/tests/test_arquitetura.py` lê o AST de todo
arquivo `.py` e falha se alguém cruzar a fronteira.

### Isolamento entre psicólogos

Todo model de domínio herda de `core.models.ModeloDoPsicologo`, que traz a FK
`psicologo` e dois managers:

```python
Paciente.objetos.do(psicologo)   # o caminho normal
Paciente.objetos.all()           # levanta EscopoNaoDefinido
Paciente.todos.all()             # o escape, para admin e commands
```

O manager padrão **se recusa** a devolver dado sem escopo. Não é ergonomia: é
para que esquecer o filtro seja um erro imediato e barulhento, e não um
vazamento silencioso. O escape se chama `todos` — nome deliberadamente visível em
revisão de código.

Views de domínio herdam `core.mixins.DoPsicologoMixin`, que dá `self.psicologo` e
`self.escopo(Model)`.

### A agenda em três camadas

Vale conhecer antes de mexer nela:

| Arquivo | Papel |
|---|---|
| `agenda/grade.py` | Só geometria: recebe objetos com `inicio`/`fim`/`data` e devolve posição. **Não conhece model nenhum**, então serve para sessão e bloqueio igualmente |
| `agenda/servicos.py` | As regras: janela de atendimento, montagem da semana, detecção de conflito |
| `agenda/views.py` | Só orquestra |

A recorrência é **materializada** (P12): cada ocorrência é uma `Sessao` de
verdade, criada 8 semanas à frente por `servicos.materializar`, e o cron de
`estender_recorrencias` empurra a janela. Editar uma ocorrência marca
`editada_manualmente`, e o gerador nunca mais toca nela — é o que permite
remarcar só a semana que vem.

Sessões e bloqueios chegam à grade como `EventoDaGrade`, um dataclass com as
horas locais já resolvidas. É o que permite `grade.py` continuar ignorando o
domínio.

### Onde a regra de negócio mora

- **Leitura:** manager e queryset — `Paciente.objetos.ativos().buscar(termo)`
- **Escrita com regra:** serviço por app — `financeiro/servicos.py`
- **View:** orquestra, nunca decide

O motivo não é estética. `ContaAReceber.valor_pago` é desnormalizado e precisa de
**um escritor só**, dentro de `transaction.atomic()`. Se a view puder escrever,
um dia ela escreve.

---

## 4. Convenções

| Item | Regra |
|---|---|
| Idioma | Código, nomes, rotas e comentários **em português** |
| Comentários | Explicam o **porquê**, não o quê |
| Dinheiro | `DecimalField(max_digits=10, decimal_places=2)`. Nunca `float`, nunca `int` |
| PK | `BigAutoField` |
| `db_table` | Explícito, em português |
| `verbose_name` | Em português, em todo campo |
| Exclusão | Ninguém apaga. `PROTECT` onde há dinheiro; `CASCADE` só em acessório |
| Fuso | `USE_TZ = True`, UTC no banco, `America/Sao_Paulo` na apresentação |
| Migrations | Versionadas no git, **sem exceção** |
| Testes | Django test runner, sem pytest |
| Filtros de tela | Formulário GET |
| Ações | POST + redirect |
| JavaScript | Alpine por CDN, só onde é inevitável |
| Assíncrono | Render Cron Job chamando management command. Sem fila |

**A cor nunca identifica sozinha.** Todo indicador traz ícone e rótulo por
extenso; todo evento da agenda traz título. Vale para daltonismo e impressão.

---

## 5. Armadilhas já resolvidas — não reintroduza

Cada uma destas custou tempo. Todas têm defesa automatizada.

### 5.1 Localização de número dentro do CSS

Com `LANGUAGE_CODE = 'pt-br'`, o Django escreve `top:290,0px` no template —
vírgula decimal é CSS inválido e o navegador **descarta a regra inteira, em
silêncio**. A agenda renderizou completamente vazia por causa disso: os 40
eventos estavam no HTML e invisíveis.

Por isso `agenda/grade.py` devolve as medidas **já formatadas como texto**.
Qualquer número que entre num atributo `style` tem esse problema.

### 5.2 Colisão de nome de classe CSS

O seletor `.marca` do bloco da topbar vazava `width: 240px` para o selo
`.distintivo.marca`. O bloco virou `.bloco-marca`. Nomes genéricos de classe
colidem sem avisar.

### 5.3 `base_manager_name` perdido na herança de Meta

Se um model de tenant declara `class Meta` sem herdar de
`ModeloDoPsicologo.Meta` — e todos declaram, nem que seja para `db_table` —, ele
perde `base_manager_name`. O Django passa a usar o manager com escopo
internamente e admin, migrations e relacionamentos quebram com um erro sem nexo.

O certo:

```python
class Meta(ModeloDoPsicologo.Meta):
    db_table = 'paciente'
```

`core/checks.py` transforma o esquecimento em **erro de inicialização** com a
correção no texto (`core.E001`).

### 5.4 Manifesto de estáticos nos testes

`CompressedManifestStaticFilesStorage` exige `collectstatic`, e o runner do
Django força `DEBUG=False` — então checar `DEBUG` sozinho não bastava. O
`settings.py` detecta a execução de teste e usa o storage simples.

### 5.5 Dinheiro digitado do jeito brasileiro

O `DecimalField` do Django recusa `180,00` e exige `180.00` — o contrário do que
uma pessoa no Brasil digita. Ligar `USE_THOUSAND_SEPARATOR` resolveria a entrada
mas passaria a formatar **todo** número localizado na saída, inclusive chaves
primárias em templates, que virariam `1.234` e quebrariam URLs.

Use `core.formularios.CampoDinheiro` em todo campo de valor. Ele aceita
`1.234,56`, `1234,56` e `1234.56`, e devolve no formato brasileiro ao editar.

### 5.6 Busca que não acha nome com acento

`icontains` sozinho não encontra "José" quando se digita "Jose", e é exatamente
assim que a pessoa digita com pressa entre uma sessão e outra. A extensão
`unaccent` do Postgres é criada em `core/migrations/0001_extensoes.py`, e
`django.contrib.postgres` precisa estar em `INSTALLED_APPS` para o lookup
`__unaccent` existir.

Criar extensão exige privilégio elevado no banco — no Neon, o dono tem.

### 5.7 Formulário de tenant ignora restrição composta

O `psicologo` não é campo do formulário — quem edita não escolhe de quem é o
dado. Só que, por não ser campo, o Django o **exclui da validação**, e toda
`UniqueConstraint` que dependa dele é silenciosamente ignorada. O erro então
vaza como `IntegrityError` do banco, virando erro 500 em vez de mensagem no
campo. Foi assim que "CPF duplicado" escapou.

Herde de `core.formularios.FormularioDoPsicologo`: ele preenche o psicólogo
antes da validação e remove `psicologo` das exclusões.

Junto disso: dê `violation_error_message` a toda `UniqueConstraint`. Sem isso o
usuário lê `Restrição "cpf_unico_por_psicologo" foi violada.`

### 5.8 Input numérico recusa vírgula

`forms.DecimalField` usa `NumberInput`, que vira `<input type="number">` — e
input numérico **bloqueia a vírgula no próprio navegador**. O campo aceitava
`1.234,56` no servidor e o usuário nunca conseguiria digitar.

`CampoDinheiro` força `TextInput` com `inputmode="decimal"`: aceita vírgula e
ainda abre teclado numérico no celular.

### 5.9 Onde mora código que cruza apps

A regra de dependência vale para **todo** arquivo do app, incluindo teste e
management command. Tropecei nisso três vezes:

- um teste em `core` importando `contas`
- o teste de isolamento precisando de `contas` **e** `pacientes`
- o comando de seed, em `contas`, importando `pacientes`

A saída não é abrir exceção para teste ou comando, e sim reconhecer que **código
cross-cutting não pertence a app nenhum**:

| O que é | Onde mora |
|---|---|
| Teste de um app só | Dentro do app, em `tests/` |
| Teste que cruza apps | `testes_integrados/` — pacote, não app |
| Management command cross-app | `painel/management/commands/` — topo da cadeia |
| Utilidade sem domínio | `core/` |

### 5.10 Formset extra vazio que se acha preenchida

Um formulário extra de formset é ignorado quando `has_changed()` é `False`. Se o
model tem `default` num campo (como `parentesco='mae'`), enviar `''` naquele
campo torna o formulário "alterado" e o Django passa a exigir todos os
obrigatórios — mesmo estando visualmente vazio.

No navegador não acontece, porque o select já vem com o valor padrão. Em teste,
o payload precisa refletir os valores iniciais.

### 5.11 Filtrar intervalo pelo início esconde metade

Uma sessão das 11h30 às 12h20 pertence tanto à faixa das 11 quanto à das 12.
Filtrar por `inicio__range` a esconderia de uma delas — e o bug aparece como
"sumiu uma sessão da agenda", sem erro nenhum.

O queryset `entre(comeco, fim)` filtra por **cruzamento** de intervalo. Em
`Sessao` o fim é derivado da duração, então o cálculo acontece no banco com
`ExpressionWrapper`.

### 5.12 A grade precisa cobrir os dados, não a configuração

Três bugs saíram da mesma raiz: a janela da grade era montada só a partir do
`HorarioAtendimento`.

- Sessão de sábado num consultório que atende de segunda a sexta **não era
  desenhada** — some da tela sem erro nenhum.
- Encaixe às 7h com expediente às 10h ganhava `top` negativo e era desenhado
  por cima do cabeçalho.
- Bloqueio em dia sem expediente idem.

`servicos._ampliar_para_caber` estica a janela até caber tudo que existe na
semana. A configuração define o **padrão** da grade, não o limite do que ela
pode mostrar. Configuração restringe apresentação; nunca esconde dado.

### 5.13 `.date()` num datetime aware devolve a data em UTC

`sessao.inicio.date()` em uma sessão de domingo às 22h em São Paulo devolve
**segunda-feira**, porque em UTC já é 01h do dia seguinte. O redirecionamento
levava para a semana errada.

Sempre `timezone.localtime(momento).date()` quando a data for para a tela ou
para uma URL.

### 5.14 Objeto em memória com valor desatualizado

`sessao.conta` guarda o estado de quando foi lido. Depois de um recebimento
gravar `valor_pago` no banco, o objeto em memória continua mostrando zero — e
uma conta paga estava sendo cancelada por isso.

Em serviço que decide com base em campo desnormalizado, **releia do banco**.

### 5.15 Onde mora uma view que agrega vários domínios

A ficha do paciente lê `pacientes`, `agenda` e `financeiro`. Colocá-la em
`pacientes` fecha o ciclo `pacientes → financeiro → agenda → pacientes`.

- View que agrega domínios → `painel`
- View cujo efeito é de um domínio específico → o app desse domínio

Por isso `pontuar` mora em `financeiro`, e não em `agenda`: pontuar frequência
gera conta a receber, e quem pode importar `agenda` é o `financeiro`.

### 5.16 `PROTECT` protege também contra o seu script

Os `on_delete=PROTECT` que preservam o histórico em produção bloqueiam a limpeza
do `popular_demo --recriar`. Apagar exige ordem explícita, das folhas para a
raiz. Isso é sinal de que a proteção funciona, não defeito.

### 5.17 Banco de teste órfão trava a suíte

Uma execução interrompida deixa `test_hamilton_dev` para trás, e a próxima trava
perguntando se pode apagá-lo. Rode sempre com `--noinput`.

---

## 6. Estrutura de arquivos

```
config/          settings, urls, wsgi
core/            bases abstratas, mixins, checks, validadores, formulários
                 (CampoDinheiro, FormularioDoPsicologo),
                 datas, templatetags, contexto, migration das extensões
contas/          Psicologo, HorarioAtendimento, login, Meu consultório,
                 comando criar_psicologo
pacientes/       Paciente, Grupo, ResponsavelLegal, listagem, cadastro,
                 edição, inativação
painel/          tela de abertura e management commands cross-app
testes_integrados/  testes que cruzam a fronteira de mais de um app
agenda/          Sessao, Bloqueio, grade.py (geometria), servicos.py (regras)
financeiro/      ContaAReceber, Recebimento, Despesa + servicos.py (o dono do
                 `valor_pago`) + a view de pontuar frequência
painel/          tela de abertura
templates/
  base.html                 layout: topbar + sidebar + conteúdo
  componentes/              topbar, sidebar, ícones, estado vazio
  em_construcao.html        tela de item de menu não implementado
  _prototipo/               telas aprovadas, ainda não portadas — ver abaixo
static/css/hamilton.css     folha única, tokens no topo
docs/                       os documentos deste projeto
```

### `templates/_prototipo/`

Guarda as telas do protótipo aprovado que ainda não foram implementadas. **Nenhuma
view as renderiza** — elas apontam para rotas que não existem. Servem como
desenho de referência das stories que vão portá-las.

Ao portar uma, mova para o app correspondente e apague de lá. **Quando a pasta
esvaziar, o front-end está completo.**

### Identidade visual

Tokens no topo de `static/css/hamilton.css`, herdados do `all_os`:

- **Marrs Green `#008f8f`** é a primária **obrigatória**
- Acento terra `#B85A40` / `#E07A5F`
- **DM Sans** no corpo, **DM Serif Display** nos títulos
- Raio 4px / 8px; modo escuro é o padrão

Duas divergências deliberadas em relação ao `all_os`, ambas por contraste WCAG —
**mantenha**: `--muted` clareado de `#80807a` (3.89:1, abaixo do mínimo AA) para
`#90908a`; e `--success` / `--warn` / `--danger` clareados no escuro.

---

## 7. Os documentos, e o que cada um responde

| Arquivo | Responde |
|---|---|
| `docs/documentacao.md` | **Este.** O que é, como rodar, como está montado |
| `docs/demandas.md` | **O que falta fazer.** Só stories pendentes, mais a arquitetura e o modelo de dados |
| `docs/entregue.md` | As 55 stories concluídas, com critérios e o motivo de cada decisão |
| `docs/perguntas.md` | **O que ainda está em aberto.** Hoje: nenhuma decisão pendente, só fatos a confirmar |
| `docs/historico.md` | As decisões fechadas (P1 a P38, N1 a N9) e por quê — **fonte da verdade** |
| `docs/complicacoes.md` | Riscos conhecidos: Google Agenda, Carnê-Leão, NFS-e |
| `docs/google-verificacao.md` | Anexo: verificação de app no Google, fora do caminho crítico desde a P31 |
| `docs/lgpd-publicacao.md` | Documentos públicos que a LGPD exige, e o que cada um precisa dizer |
| `docs/prompt-planejamento.md` | O briefing que originou o planejamento |
| `README.md` | Resumo curto para quem clona o repositório — **o único versionado** |

**Se `demandas.md` e `historico.md` divergirem, `historico.md` manda** — e o
outro precisa ser corrigido.

**`docs/` não é versionado** (está no `.gitignore` por decisão do time). Ele
existe só na máquina de quem o tem: não há backup nem histórico de alteração.

### Nomenclatura das decisões

- **Pn** — decisão de arquitetura ou domínio (P1 a P38), em `historico.md`
- **Nn** — decisão de negócio (N1 a N9), em `historico.md`
- **Gn** — riscos do Google Agenda, em `complicacoes.md` parte 1
- **Cn** — riscos do Carnê-Leão e Receita Saúde, parte 2
- **Fn** — riscos da NFS-e da conta PJ, parte 3
- **F-x** — fatos a confirmar, em `perguntas.md`. Não confundir com **Fn**

Stories citam esses códigos. `AGD-03` dizer "P12" significa que a regra de
recorrência está justificada lá.

---

## 8. Como o projeto chegou aqui

Contexto útil para entender escolhas que parecem arbitrárias.

1. **Protótipo em Next.js.** O front-end foi desenhado e validado primeiro, em
   React, a partir de capturas de tela de um concorrente. Serviu para aprovar o
   visual antes de decidir o back-end.
2. **A stack oscilou.** Django → Node/Next → Django. A decisão final é **Django
   com templates**, e qualquer menção a React, Node ou Next em documento antigo é
   resíduo.
3. **O protótipo foi reescrito em Django** e rodou com dados fictícios em memória.
4. **Recomeço do zero.** Com o visual aprovado e as decisões fechadas no grill, o
   projeto foi refeito com models, apps e testes de verdade. Do protótipo
   sobreviveram os templates, o CSS e dois auxiliares puros: `core/datas.py` e
   `agenda/grade.py`.

Por isso existiu `templates/_prototipo/`: era o resto do desenho aprovado,
esperando ser portado story a story. A FUND-04 esvaziou a pasta.

---

## 9. Como continuar

1. Abra `docs/demandas.md` e pegue uma story **a fazer** — hoje, NOT-02 ou
   NOT-03. As marcadas *fora do escopo* estão travadas por terceiro ou por
   decisão de negócio, não por falta de tempo: leia o motivo antes de puxar.
2. Confira em `docs/historico.md` se a regra dela já foi decidida.
3. Implemente, com teste da regra de negócio.
4. Rode a suíte com **`DEBUG=False`**, que é como o CI roda:
   `DEBUG=False SECRET_KEY=<50+ caracteres> manage.py test --noinput`.
   Rodar só com o `.env` de desenvolvimento esconde defeito de configuração —
   foi assim que 89 falhas passaram para o primeiro push.
5. **Mova** a story para `docs/entregue.md` em vez de marcá-la pronta no lugar.
   `demandas.md` guarda só o que falta.

**Máximo três stories por vez**, para dar espaço à revisão.

### Duas bases a reutilizar sempre

- **`core.formularios.FormularioDoPsicologo`** — todo formulário de model de
  tenant herda dele. Ver armadilha 5.7.
- **`core.formularios.CampoDinheiro`** — todo campo de valor. Ver armadilha 5.8.

### O invariante mais importante do sistema

`ContaAReceber.valor_pago` é desnormalizado, e **`financeiro/servicos.py` é o
único escritor**. `_recalcular` refaz o valor somando as aplicações, em vez de
incrementar: soma sempre bate com o que está registrado, incremento acumula erro
quando algo falha no meio.

Há teste garantindo que `valor_pago` sempre iguala a soma das aplicações. Se
precisar mexer nessa área, comece por ele.

### Ainda não decidido

Nada bloqueia o piloto. As pendências restantes só voltam quando Asaas e Google
entrarem: preço e ciclo dos planos (N4), inadimplência do assinante (N1) e
política de conflito com o Google (G3).
