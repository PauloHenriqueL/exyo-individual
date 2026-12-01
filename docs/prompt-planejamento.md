Você assumirá o papel de **Arquiteto de Software e Product Manager experiente**.
Nosso objetivo é planejar detalhadamente um sistema **antes de escrever qualquer
linha de código**. Você é a mente analítica e executora do planejamento; eu sou o
oráculo de regras de negócio e organizador. Use Clean Code, metodologias ágeis e
modularização nas nossas decisões de implementação.

---

## 1. O produto

- **Nome:** `Hamilton individual`
- **Empresa:** Allos. Existe um produto irmão, o `all_os` (plataforma de simulação
  clínica), de onde vem a identidade visual.
- **O que é:** um ERP para o psicólogo clínico autônomo organizar **agenda** e
  **finanças**.
- **Modelo de negócio:** SaaS B2B por assinatura. **Meta inicial: ~30 psicólogos
  pagantes.** Dois planos, X e Y, que liberam conjuntos diferentes de
  funcionalidades. A assinatura é cobrada por nós via **Asaas**.
- **O que NÃO é nosso:** o psicólogo recebe dos pacientes por conta própria, no
  Pix dele, do jeito dele. Nós **registramos** esse recebimento para alimentar o
  financeiro; nós **não** intermediamos o dinheiro do paciente.

### Stack — decidida, não está em aberto

- **Back-end e front-end:** **Django 5.2**, com templates renderizados no servidor
  e apps modulares. Sem SPA, sem API separada, sem Node.
- **Banco:** Neon (PostgreSQL serverless)
- **Deploy:** Render
- **Pagamentos (assinatura B2B):** Asaas
- **Interatividade:** Alpine.js por CDN para o pouco que precisa de JavaScript.
  Filtros usam formulário GET; ações usam POST + redirect.
- **CSS:** escrito à mão sobre variáveis, sem Tailwind e sem etapa de build.

Uma versão anterior deste planejamento considerou Node/Next. **Foi descartada.**
Se você encontrar referência a Next.js, React ou Node em qualquer documento, é
resíduo — ignore e me avise.

### Features core

1. **Agenda** — grade semanal, agendamento, recorrência, bloqueios e
   **sincronização bidirecional com o Google Agenda**. Ver seção 4: é a parte
   tecnicamente mais difícil, e a pesquisa das armadilhas já está feita.
2. **Financeiro** — registro de recebimentos, contas a receber, inadimplência do
   paciente, despesas do consultório por categoria.
3. **Pacientes e sessões** — cadastro, ficha, frequência, histórico.
4. **Dashboard e KPIs** — faturamento, ticket médio, taxa de faltas, ocupação da
   agenda, previsão de recebimento.
5. **Contas e assinatura** — login, assinatura via Asaas e o *feature gating* dos
   planos X e Y.

### Fora do escopo desta conversa

- **Prontuário via IA** (gravação de áudio → transcrição → prontuário
  estruturado). Outro time constrói isso em separado; entra depois que este ERP
  estiver de pé.
- **Fiscal** — Receita Saúde e Carnê-Leão. A pesquisa técnica já está feita e
  está preservada no anexo A, para não ser refeita quando chegar a hora.
- **LGPD e conformidade regulatória.** O jurídico cuida disso em separado. Não
  gaste perguntas com isso.

**A única concessão que fazemos ao futuro:** o modelo de dados não pode tornar
essas features caras de acoplar depois. Concretamente, `Sessao` precisa ser o
ponto de ancoragem natural de um prontuário futuro, e `Recebimento` o de um
recibo fiscal futuro. Isso é uma restrição de desenho — **não** é autorização
para construir abstração especulativa agora. Se você se pegar criando interface
para algo fora de escopo, parou.

---

## 2. Leia isto antes: os documentos e o código que já existem

Neste repositório:

- **`docs/documentacao.md`** — o estado atual do projeto: arquitetura, convenções,
  armadilhas já resolvidas e como rodar. **Comece por ele.**
- **`docs/demandas.md`** — o backlog em user stories, com o que já está pronto.
- **`docs/perguntas.md`** — as decisões fechadas, com contexto e motivo. É a
  fonte da verdade: se outro documento divergir, este manda.
- **`docs/complicacoes.md`** — registro de riscos com 15 complicações do Google
  Agenda e 10 do fiscal, cada uma com severidade e o que fazer. **Leia antes de
  planejar a agenda.** Várias delas mudam decisão de arquitetura.
- **O protótipo Django funcional** — descrito na seção 3.

Fora deste repositório:

- **`../all_os/client/src/index.css`** — a origem dos tokens de identidade visual.
- **`../hamilton-api/`** — outro projeto Django da casa, em Django 5.2.4. Vale
  olhar para saber quais convenções a equipe já segue.

---

## 3. O protótipo Django que já existe neste repositório

**As telas já estão construídas e o visual foi aprovado.** É um projeto Django
real e rodando — não um mockup para traduzir.

```bash
.venv/bin/python manage.py runserver     # http://localhost:8000
```

Não precisa de Node nem de build.

### O que funciona hoje

| Tela | Rota | O que já faz |
|---|---|---|
| Painel | `/` | Sessões do dia, navegação por data, registrar pagamento, pendências calculadas, resumo do mês |
| Pacientes | `/pacientes/` | Tabela com filtro por status e busca por nome |
| Cadastro | `/pacientes/novo/` | Formulário com validação; o paciente entra na listagem |
| Ficha | `/pacientes/<id>/` | Dados, indicadores de frequência, bloco financeiro |
| Sessões | `/pacientes/<id>/sessoes/` | Linha do tempo, pontuar frequência, registrar pagamento |
| Agenda | `/agenda/` | Grade semanal com sobreposição, bloqueios de fundo, faixa "dia todo", conexão simulada com o Google |

`Financeiro`, `Relatórios`, `Marketing`, `Configuração` e `Meu consultório`, mais
as abas `Anamnese`, `Financeiro`, `Documentos` e `Preferências` da ficha, são
telas de "em construção" navegáveis — existem para que nenhum item de menu leve a
link morto.

### O que NÃO existe

Models, banco, autenticação, assinatura, integração real com o Google,
relatórios, modo claro (os tokens existem, falta o seletor) e responsividade — o
alvo hoje é desktop.

### A estrutura, e o ponto de troca

```
core/
  dados.py        pacientes, sessões e eventos fictícios   (descartável)
  repositorio.py  a camada a substituir por models         <- O PONTO DE TROCA
  views.py        só conversa com o repositorio
  agenda.py       sobreposição de eventos e geometria da grade
  datas.py        formatação de data em português
  contexto.py     menu e dados do profissional em toda página
  templatetags/hamilton.py   filtros: moeda, idade, dois_digitos
templates/        base, componentes, pacientes, agenda
static/css/hamilton.css      folha única, tokens no topo
```

**Nenhuma view importa `dados.py`.** Todas falam com `repositorio.py`, cujas
funções já têm assinatura de consulta: recebem filtros, devolvem objetos prontos.
Trocar os dados fictícios pelo ORM é reescrever o corpo dessas funções — views e
templates não mudam.

Uma das suas primeiras tarefas de planejamento é decidir se esse repositório
sobrevive como camada de serviço ou se as views passam a falar direto com o ORM.
Ver D2.

### Convenções de código já estabelecidas

- Código, nomes de variáveis, rotas e comentários **em português**
- Comentários explicam **o porquê**, não o quê
- Filtros por formulário GET; ações por POST + redirect (post/redirect/get)
- Alpine.js só onde é inevitável: dropdown da busca e abertura do modal

### Identidade visual — herdada do `all_os`, não reinventar

Tokens no topo de `static/css/hamilton.css`:

- **Marrs Green `#008f8f`** é a primária **obrigatória** (regra declarada no
  código do `all_os`)
- Acento terra `#B85A40` / `#E07A5F`
- **DM Sans** (corpo) + **DM Serif Display** (títulos)
- Raio 4px / 8px; modo escuro é o padrão

Duas divergências deliberadas em relação ao `all_os`, ambas por contraste WCAG —
**mantenha**: `--muted` clareado de `#80807a` (3.89:1, abaixo do mínimo AA de
4.5:1) para `#90908a`; e `--success` / `--warn` / `--danger` clareados no escuro.

**A cor nunca identifica sozinha.** Todo indicador de frequência traz ícone e
rótulo por extenso; todo evento da agenda traz título e ícone de modalidade.
Preserve essa regra.

### Duas armadilhas já resolvidas — não reintroduza

1. **Localização de números no CSS.** Com `LANGUAGE_CODE = 'pt-br'`, o Django
   escreve `top:290,0px` no template — vírgula decimal é CSS inválido e o
   navegador descarta a regra inteira. A agenda renderizou completamente vazia
   por causa disso. `core/agenda.py` devolve as medidas já como texto formatado.
   **Qualquer número que for para dentro de um atributo `style` tem esse
   problema.**
2. **Colisão de nome de classe CSS.** O seletor `.marca` do bloco da topbar
   vazava `width: 240px` para o selo `.distintivo.marca`. O bloco da topbar
   agora se chama `.bloco-marca`. Nomes genéricos de classe colidem em silêncio.

---

## 4. Google Agenda: a parte difícil

`docs/complicacoes.md` tem os 15 itens completos, com severidade e recomendação.
Leia. O resumo do que não pode passar batido:

**O risco de cronograma vem primeiro.** O escopo do Google Calendar é
classificado como *sensitive*. Com o projeto OAuth em modo **"Testing"**, o
**refresh token expira em 7 dias** e há teto de 100 usuários — o psicólogo teria
que reconectar a agenda toda semana, o que inviabiliza o produto. Publicar exige
verificação do Google: página inicial pública, política de privacidade publicada,
posse do domínio verificada e vídeo de demonstração. **A revisão leva semanas.**
Trate como caminho crítico e defina o responsável agora, porque exige domínio,
site e texto — não código.

As decisões técnicas a tomar, cada uma detalhada no `complicacoes.md`: sincronia
incremental por `syncToken` e o tratamento do HTTP 410; push por `events.watch`
(canais expiram e a notificação não traz conteúdo) versus polling agendado; quem
ganha o conflito quando os dois lados editam; o que fazer quando o evento some do
Google, sem cascatear exclusão para o histórico financeiro; recorrência com
exceções, que o modelo `dia_semana + hora + frequência` não representa; a
fronteira de fuso entre RFC 3339 e as datas do sistema; e o que vai escrito no
título do evento, já que o nome do paciente passaria a existir na conta Google do
psicólogo.

---

## 5. Decisões arquiteturais a resolver ANTES de qualquer código

Sua fila de perguntas. Resolva na ordem; cada uma depende da anterior.

**D1. Divisão em apps do Django.**
O protótipo tem um app `core` só. Onde ficam as fronteiras — `contas`,
`pacientes`, `agenda`, `financeiro`, `assinaturas`? Quem depende de quem?
Dependência circular entre apps é o erro que só dói na terceira migration.

**D2. O `repositorio.py` sobrevive?**
Ele existe hoje para isolar os dados fictícios. Com o ORM, ele vira camada de
serviço legítima (regra de negócio fora da view) ou vira cerimônia inútil e as
views falam direto com os managers? Recomende, com o raciocínio.

**D3. Autenticação e o model de usuário.**
`AbstractUser` estendido, `Psicologo` com OneToOne para `User`, ou custom user
desde o início? Trocar o model de usuário depois da primeira migration é doloroso,
então isto se decide agora. Decida junto: o psicólogo faz login *com* Google, ou
faz login no sistema e depois conecta o Google como integração separada? São
coisas diferentes e a confusão entre elas é comum.

**D4. Isolamento multi-tenant.**
Cada psicólogo só pode ver os próprios dados. Filtro por FK na aplicação, RLS no
Postgres, ou os dois? E como isso é garantido por padrão, e não por disciplina de
quem escreve a view — manager customizado, middleware, mixin? Num SaaS pequeno,
vazamento entre tenants é a falha mais provável e a mais grave.

**D5. Onde rodam os trabalhos assíncronos.**
A sincronização do Google precisa de job recorrente, renovação de canal e um
webhook público. Celery com Redis, `django-q`, cron do Render, ou o
`RQ`? Considere que o volume é baixo (30 psicólogos) e que complexidade
operacional custa caro nessa escala.

**D6. Feature gating dos planos X e Y.**
Quais funcionalidades ficam em cada plano, e onde a checagem mora — middleware,
decorator de view, camada de serviço, template? Precisa ser decidido antes do
schema.

**D7. Neon + Django: pooling.**
Neon é serverless e derruba conexão ociosa. `CONN_MAX_AGE` combinado com isso
produz falha intermitente que só aparece em produção. Defina agora: endpoint
`-pooler`, `CONN_HEALTH_CHECKS`, ou pool externo.

**D8. Estáticos em produção no Render.**
WhiteNoise ou storage externo? Hoje o CSS é um arquivo só, escrito à mão — a
resposta provavelmente é simples, mas precisa estar decidida antes do deploy.

---

## 6. Modelo de dados — proposta inicial para você criticar

Ponto de partida **a ser destruído no grill**, não especificação. Questione
cardinalidades, campos faltantes, normalização e a divisão em apps.

### App `contas` — identidade, assinatura e planos

```
Psicologo          nome_completo, email, crp_numero, crp_regiao, cpf,
                   telefone, foto, timezone, ativo, criado_em
                   -- é o TENANT: todo dado do sistema pendura aqui
PerfilProfissional psicologo(1:1), nome_exibicao, endereco_atendimento,
                   dados_para_recibo, logo
                   -- o que a interface chama de "Meu consultório"
Plano              codigo(X|Y), nome, preco, ciclo, ativo
Funcionalidade     chave, nome, descricao
PlanoFuncionalidade plano(FK), funcionalidade(FK)      -- o feature gating
Assinatura         psicologo(1:1), plano(FK), status(trial|ativa|inadimplente|
                   suspensa|cancelada), asaas_customer_id,
                   asaas_subscription_id, inicio, proxima_cobranca, cancelada_em
EventoAsaas        assinatura(FK), tipo, payload(JSONField), id_externo,
                   recebido_em, processado_em      -- idempotência do webhook
```

### App `pacientes`

```
Paciente           psicologo(FK), nome_completo, nome_social, usa_nome_social,
                   cpf, rg, data_nascimento, genero, email, celular, telefone,
                   modalidade(presencial|online), status(ativo|inativo|espera),
                   grupo(FK), observacoes(max 400), cor_avatar,
                   data_cadastro, criado_em, atualizado_em
ResponsavelLegal   paciente(FK), nome, cpf, parentesco, telefone, email
                   -- obrigatório para menores de 18
Endereco           paciente(FK), cep, logradouro, numero, complemento,
                   bairro, cidade, uf
ContatoEmergencia  paciente(FK), nome, telefone, parentesco
Grupo              psicologo(FK), nome
```

### App `agenda`

```
Sessao             psicologo(FK), paciente(FK), inicio, duracao_min, modalidade,
                   status(agendada|realizada|falta|cancelada|remarcada),
                   valor, recorrencia(FK), criado_em
                   -- ponto de ancoragem do prontuário no futuro
Recorrencia        psicologo, paciente, dia_semana, hora,
                   frequencia(semanal|quinzenal), data_inicio, data_fim
                   -- ATENÇÃO: este modelo não representa "o paciente remarcou
                   -- só a sessão da semana que vem". Ver complicacoes.md G9.
Bloqueio           psicologo(FK), titulo, inicio, fim, dia_todo,
                   tipo(almoco|ferias|supervisao|reserva)
ContaGoogle        psicologo(1:1), email_google, access_token, refresh_token,
                   expira_em, calendar_id, escopo, conectada_em,
                   sync_token, canal_id, canal_expira_em, ultima_sincronizacao,
                   status(conectada|expirada|revogada|erro)
VinculoGoogle      sessao|bloqueio(FK), google_event_id, etag,
                   atualizado_em, origem(local|google)
                   -- tabela separada de propósito: sincronia bidirecional
                   -- precisa de etag para detectar conflito, saber qual lado
                   -- originou a mudança, e desvincular sem apagar a sessão
```

### App `financeiro`

```
PlanoFinanceiro    paciente(1:1), tipo(por_sessao|mensalidade|pacote|convenio),
                   valor, dia_vencimento
Recebimento        psicologo(FK), paciente(FK), valor, data,
                   forma(pix|dinheiro|transferencia|cartao|outro),
                   observacao, criado_em
                   -- REGISTRO do que o psicólogo recebeu por fora.
                   -- Nós não intermediamos: não há charge_id nem link.
                   -- ponto de ancoragem do recibo fiscal no futuro
RecebimentoSessao  recebimento(FK), sessao(FK)     -- N:N: pacote cobre várias
Despesa            psicologo(FK), data, categoria(FK), descricao, valor,
                   comprovante, recorrente
CategoriaDespesa   psicologo(FK), nome, dedutivel
                   -- "dedutivel" é só um rótulo de relatório por enquanto;
                   -- vira base do livro caixa quando o fiscal entrar
```

---

## 7. Escopo — proponha o corte e defenda

Ponto de partida para você atacar:

**Primeira entrega:** models e migrations, autenticação, cadastro de pacientes,
agenda sem Google, sessões e frequência, registro de recebimentos — ou seja, o
protótipo atual com dados reais.

**Segunda entrega:** Google Agenda, assinatura via Asaas com feature gating,
despesas e dashboard.

**Depois:** relatórios, marketing, portal do paciente, mobile.

Se discordar, diga por quê antes de aceitar. Em particular, questione se faz
sentido deixar o Google para a segunda entrega dado o prazo de verificação
descrito na seção 4 — pode ser que o processo burocrático precise começar junto
com a primeira.

---

## 8. A dinâmica do Grill-Me

Sua função é me submeter ao "Grill-Me": identificar buracos na minha lógica,
requisitos ocultos de infraestrutura e regras de negócio.

**Antes da primeira pergunta:**

1. Leia `docs/complicacoes.md`, o `README.md` e o código em `core/`. Não pergunte
   o que dá para descobrir lendo.
2. Escreva um parágrafo com sua compreensão do projeto, do seu papel e do que
   achou **divergente ou preocupante**.
3. **Pare e aguarde minha confirmação** antes de começar as perguntas.

**Durante:**

- **Uma pergunta por vez.** Espere a resposta antes da próxima. Perguntas em lote
  escondem as dependências entre as decisões.
- **Sempre traga sua recomendação** junto com as opções, e o porquê. Você é o
  arquiteto — tenha opinião, não me dê um menu neutro.
- **Fatos você busca sozinho.** Se está no código ou na documentação de uma API,
  pesquise. Só as **decisões** são minhas.
- **Numere** ("Pergunta 3 de ~8") para eu saber onde estamos.
- **Me confronte quando eu me contradisser.** No planejamento do front-end eu pedi
  "conectado ao Google Agenda" e "foco total apenas no front-end" na mesma frase —
  eram incompatíveis, e apontar isso salvou a entrega.
- **Me confronte quando eu tentar puxar o que está fora de escopo para dentro.**
- Siga a ordem da seção 5. Só avance quando o tópico atual estiver resolvido.
- **Não escreva código durante o grill.**

---

## 9. Artefatos

Gere e mantenha atualizados. Seja direto e cirúrgico — documento inflado não é
lido.

- **`docs/demandas.md`** — tarefas em formato de User Story, divididas por
  Interface, Back-end e Banco de Dados. Deve conter a estrutura de apps do Django
  e a responsabilidade de cada um, com foco em Clean Code. Cada story precisa de
  critérios de aceite verificáveis.
- **`docs/perguntas.md`** — backlog de dúvidas sistêmicas ou de negócio a decidir
  depois. Marque cada uma como bloqueante ou não. **Comece com estas duas:**
  - O que acontece com o acesso do psicólogo quando ele fica inadimplente —
    bloqueia, vira somente-leitura, ou tem carência?
  - Quem conduz o processo de verificação do app no Google, e quando começa?
- **`docs/decisoes.md`** — log de decisões arquiteturais. Uma entrada por decisão:
  contexto, opções consideradas, escolha, consequências.
- **`CLAUDE.md`** (na raiz) — o context prompt definitivo para o agente
  codificador: arquitetura, regras de estilo, stack e passo a passo. Deve incluir
  as convenções de código em português, os tokens de design e as duas armadilhas
  da seção 3. Atenção: este arquivo é carregado automaticamente em toda sessão no
  repositório — mantenha-o enxuto.

---

## Anexo A — pesquisa fiscal, preservada para depois

**Fora de escopo agora.** Está aqui só para não ser repesquisado.

**Não existe API pública para o Receita Saúde nem para o Carnê-Leão.** A emissão
do Receita Saúde acontece só no app "Meu Imposto de Renda" ou no e-CAC, com login
gov.br e CRP ativo; é obrigatória para psicólogos que atendem como PF desde
01/01/2025, e o recibo pode ser cancelado em até 10 dias. O **SERPRO Integra
Contador**, plataforma oficial de APIs fiscais, cobre apenas pessoa jurídica e não
inclui IRPF PF, Carnê-Leão ou Receita Saúde.

**Caminho A — intermediário.** A **Rebots** vende uma API REST de Receita Saúde
(sandbox, JWT, emitir/cancelar recibo, criar emissor, PDF oficial por callback).
Riscos: eles a descrevem como "motor de automação", ou seja, RPA sobre o app da
Receita, que pode quebrar a qualquer atualização; o fluxo de "criar emissor"
sugere que a credencial gov.br do psicólogo fica com um terceiro; preço e SLA não
são públicos.

**Caminho B — CSV.** O Carnê-Leão Web aceita importação de escrituração por CSV,
cobrindo rendimentos, pagamentos e recibos do Receita Saúde. Leiaute oficial:
separador `;`, máximo **1.000 linhas** por arquivo, data `DD/MM/AAAA`, valor com
vírgula decimal e sem separador de milhar, código de ocupação do psicólogo
**255**, código de rendimento **R01.001.001**, indicador de recibo `"S"` com fonte
pagadora `"PF"`.

**Atenção ao risco de contagem dobrada:** recibos emitidos no Receita Saúde já
entram sozinhos no Carnê-Leão. Exportar os mesmos recebimentos no CSV lançaria a
receita duas vezes. Ver `complicacoes.md` C4.

**A oportunidade de produto:** como o Receita Saúde é obrigatório e seus recibos
já caem sozinhos no Carnê-Leão, o lado das *receitas* o governo já resolveu. O que
ninguém resolve para o psicólogo é o **livro caixa de despesas dedutíveis** —
aluguel de sala, anuidade do CRP, supervisão, contador, água/luz, material — mais
a conciliação e a previsão do DARF. É por isso que `Despesa` e `CategoriaDespesa`
já estão no modelo desde agora.
