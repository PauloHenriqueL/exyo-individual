# Histórico de decisões

Registro **fechado** do planejamento. Tudo aqui já foi decidido — está preservado
para que ninguém refaça a pesquisa nem reabra discussão sem motivo novo.

**O que ainda está em aberto mora em `perguntas.md`.** Se os dois divergirem,
`perguntas.md` manda.

Para reabrir uma decisão daqui: não edite o registro. Abra uma pergunta nova em
`perguntas.md` dizendo qual decisão está sendo revista e por quê — foi assim que
a P25 caiu.

Marcação original: **[B]** bloqueante para escrever código · **[NB]** pode esperar.

---

# 1. Já decidido

| # | Decisão | Consequência |
|---|---|---|
| P1 | **Mono-usuário.** Um psicólogo, um login, um tenant. Não existe secretária. | Sem papéis nem permissões por papel. G3 (conflito no Google) vira "a mesma pessoa em dois dispositivos". Se um dia entrar secretária, é migration de tenant, não feature. |
| P10 | **`Sessao.pago` sobrevive como *property* derivada** de `conta.quitada`. | A tela muda só a URL do botão. `valor_pago` fica desnormalizado na conta, com um único escritor (serviço). O botão some quando o paciente for mensalista. |
| P11 | **Valor em três camadas:** padrão do consultório → `Paciente.valor_sessao` → `Sessao.valor` congelado na criação. | Reajuste não reescreve histórico. `PlanoFinanceiro` e `PerfilProfissional` deixam de existir como tabelas 1:1 — viram colunas. |
| P17 | **Falta cobra**, com interruptor `cobrar_falta` no consultório (default ligado). `cancelada` não cobra. Perdão caso a caso via `situacao=isenta`. | Sem política por paciente. |
| P18 | **A conta a receber nasce quando a sessão é pontuada**, não no agendamento. | "Previsão de recebimento" vem das sessões futuras; "a receber" vem das contas. Grandezas diferentes, nunca somadas. |
| P19 | **Release 1 cobra `por_sessao` e `mensalidade`.** | Mensalidade exige job mensal (ver P6). `pacote` fica no enum sem tela; `convenio` sai — ver N3. |
| P20 | **`HorarioAtendimento(psicologo, dia_semana, inicio, fim)` entra no release 1.** | Duas linhas no mesmo dia = manhã e tarde, e o almoço é o buraco entre elas. `Bloqueio` continua pontual. Habilita a taxa de ocupação e define os dias da grade. |
| — | **Google depois do núcleo.** | A burocracia de verificação **não** espera o código — ver N2. |
| P16 | **Piloto gratuito.** Os primeiros psicólogos entram sem pagar; Asaas fica para depois de o núcleo estar validado. | O release atual não precisa de assinatura, plano, cobrança nem estado de inadimplência. `Assinatura`, `Plano`, `Funcionalidade` e `EventoAsaas` **não entram no modelo agora**. N1 e N4 deixam de ser bloqueantes. |
| P23 | **App `painel` no topo da cadeia**, só de apresentação. | A view do painel agrega pacientes, agenda e financeiro, e `core` não pode importar nenhum deles. `painel` importa todos e ninguém importa `painel`, então não há ciclo. São 6 apps, não 5 — emenda à P2. Não é scaffolding especulativo: é necessário agora. |
| N5 | **Nós criamos a conta do psicólogo.** Sem auto-cadastro público. | Não existe tela de signup, verificação de e-mail nem defesa contra cadastro falso. O primeiro acesso é por convite ou senha definida por nós. |
| P12 | **Materializar 8 semanas à frente.** Edição manual vence o gerador. | O cron estende a janela; a regeração toca só sessões futuras ainda não editadas. |
| N2 | **Paulo conduz a verificação do app no Google, depois de o sistema ser validado.** | O piloto roda **sem** integração com o Google Agenda, porque a revisão demora. `ContaGoogle` e `VinculoGoogle` não entram no modelo agora. G3 (conflito) deixa de ser bloqueante. |
| P24 | **Duas naturezas de conta: PF e PJ, com upgrade PF→PJ.** O módulo de NFS-e é exclusivo da conta PJ e é o que separa os planos. | Responde N7 e resolve C9. Reabre a P7 ("um plano só") e a P16 ("piloto gratuito") — ver seção 7. `PerfilFiscal` precisa de vigência, não de flag. |
| ~~P25~~ | ~~**Escopo do Google: `calendar.events`**~~ — **SUPERADA pela P31 no mesmo dia.** | Ver seção 7. |
| P31 | **Calendário compartilhado, modelo Psicomanager.** Nós criamos um calendário por psicólogo e compartilhamos com ele; ele nunca nos autoriza nada. | **Remove a verificação do Google do caminho crítico.** Neutraliza G1–G7. Perde a leitura da agenda pessoal dele (GOOG-02 morre). `google-verificacao.md` vira anexo. |
| P29 | **Link `eventedit` + anexo `.ics` é trilha própria, sem OAuth.** Atende a agenda do **paciente**, que OAuth nunca alcança. | Destrava calendário no piloto sem esperar a verificação (N2). Não substitui GOOG-01..05: complementa. Ver G16. |
| P30 | **E-mail de confirmação de consulta, ligado por padrão, para paciente e psicólogo**, com botão de adicionar ao Google Agenda em cada consulta. WhatsApp **fora de escopo** (exigiria número profissional que não temos). | Responde N8. Primeiro envio de e-mail do produto para fora da base de usuários — exige SPF/DKIM/DMARC antes do piloto (G18). `Paciente.email` é opcional: o envio precisa degradar sem erro. |
| P32 | **Conta Google Workspace dedicada** (`agenda@allos.com.br`) é dona dos calendários, não service account. | Custo ~R$30/mês compra previsibilidade e painel humano para depurar. Exige guardar e renovar um `refresh_token` **nosso** — é a G22 em forma concreta. |
| P33 | **Um calendário por psicólogo.** | Segmentação futura (grupo, convênio) vira cor de evento, não calendário novo. |
| P34 | **Compartilhamento como `reader`.** | Nosso sistema é a fonte da verdade; o Google é espelho. Resolve G3 por desenho. Ele não remarca arrastando no Google — tem que entrar no sistema. |
| P35 | **Ao sair, transfere-se a posse do calendário para o psicólogo** (fallback: revogar ACL e apagar após prazo). | O dado de agenda é dele e vai embora com ele. Responde metade do N6 e evita guardar dado de ex-cliente. |
| P36 | **Título do evento discreto por padrão** (`Consulta — 15h`), com campo editável pelo psicólogo. | O calendário mora na conta Google dele e pode ser compartilhado com terceiros sem nos avisar. |
| P37 | **PF/PJ é natureza da conta, não plano.** `PerfilFiscal` entra agora; `Plano` e `Funcionalidade` continuam fora. Gate em `psicologo.pode('nfse')`. | Resolve o conflito entre P24 e P7/P16 sem criar tabela especulativa. A função nasce antes da tabela. |
| P27 | **NFS-e com cota mensal inclusa + excedente cobrado.** | Mesmo mecanismo serve depois para minutos de transcrição. Exige registro de consumo, não só booleano. |
| P28 | **Uma nota por paciente por competência mensal.** | Coerente com o `../hamilton-api/`. Dilui o custo por nota entre várias sessões. |
| N1 | **Carência de 1 mês na inadimplência do assinante.** | Depois da carência, somente-leitura — nunca bloqueio total enquanto houver dado dele dentro. |
| N3 | **Sem convênio. O paciente é sempre o pagador.** | `Recebimento.paciente` continua sendo a resposta para "quem pagou". Fecha a questão: não há fonte pagadora. |
| N4 | **Planos:** conta **PF tem tier gratuito permanente**; o PF pagante ganha **mais cota de transcrição de voz**. Conta **PJ não tem gratuito** — tem **teste de 7 dias**. | **Desenho comercial, não implementação.** Ver ressalva na seção 8. A cota do PF pago é sobre uma feature de **outro time** — ver seção 9. |
| N9 | **Volume real: ~5 pacientes recorrentes por psicólogo; PJ no máximo 10.** Não desenhar para o psicólogo de 40 pacientes. | Refaz a conta de custo do F1: 50 psicólogos PJ emitem ~500 notas/mês, não 1.250. Também descarta "cota por paciente ativo" como alavanca de plano — o teto é baixo demais para diferenciar. |
| N6 | **No cancelamento: transição de dados + exclusão a pedido.** | Combina com a P35 (calendário transferido). Define o que o produto promete no encerramento. |
| P38 | **A monetização do PF fica fora do nosso controle, e isso é aceito.** O PF é gratuito até a transcrição de voz existir; a receita vem do PJ. A transcrição entra como dependência de roadmap, com data acordada com o outro time. | Não existe hoje nada que diferencie o PF gratuito do PF pago dentro do nosso produto — e o PF é a maior parte da base. Descartada a ideia de inventar uma segunda alavanca: com ~5 pacientes por psicólogo (N9), não sobra métrica de uso que dê para cotizar sem ser irrelevante ou hostil. |
| P26 | **Provedor de NFS-e é escolhido por CNPJ ilimitado, não por preço por nota.** NFE.io na largada, Focus NFe na escala, ambos atrás de um adapter. | Cobrança por CNPJ inviabiliza o SaaS: 50 CNPJs custam R$ 1.895/mês na Focus Start contra R$ 548 na Growth. Ver `complicacoes.md` parte 3. |

---

# 2. Fila do grill — arquitetura

Ordem da seção 5 do briefing. Cada uma depende da anterior.

## P2 [B] — Divisão em apps do Django (D1)

O protótipo tem só `core`. O risco é dependência circular entre apps, que só dói
na terceira migration.

O nó real: `financeiro` precisa conhecer `Sessao` para faturá-la, e a sessão
precisa apontar para a conta dela. Se as duas se importarem, o grafo fecha ciclo.

**Opções**
- **(a)** Manter `core` único com todos os models.
- **(b)** 5 apps: `core` (sem models — utilidades, templatetags, context processor), `contas`, `pacientes`, `financeiro`, `agenda`. `assinaturas` nasce no release 2.
- **(c)** 6 apps, com `assinaturas` criado vazio desde já.

**Recomendo (b)**, com a dependência correndo numa direção só:
`contas ← pacientes ← agenda ← financeiro`. O ciclo se evita assim: `ContaAReceber`
**não** aponta para `Sessao`; é `Sessao.conta` que aponta para a conta, por
referência textual (`'financeiro.ContaAReceber'`), sem `import`. A regra de
faturamento mora em `financeiro/servicos.py`, que é quem pode importar `agenda`.
`assinaturas` não nasce vazio porque scaffolding especulativo é o que o briefing
proíbe.

Vamos com b
## P3 [B] — O `repositorio.py` sobrevive? (D2)

Ele existe para esconder os dados fictícios. Com ORM, repassar chamada para o
manager é cerimônia.

**Opções**
- **(a)** Manter `core/repositorio.py` como fachada única.
- **(b)** Views falam direto com os managers.
- **(c)** Dissolver em `servicos.py` por app + managers customizados.

**Recomendo (c)**, com a fronteira definida por uma regra e não por gosto:
**leitura vai para manager/queryset** (`Paciente.objetos.ativos().buscar(termo)`),
**escrita com regra de negócio vai para serviço** (`registrar_recebimento`,
`pontuar_frequencia`, `gerar_conta_da_sessao`). O motivo não é estética: o
`valor_pago` desnormalizado de P10 precisa de **um escritor só**, dentro de
`transaction.atomic()`. Se a view puder escrever, um dia ela escreve.
Ele é apenas um prototupo pode dissolver e começar do zero. A ideia é começar um projeto django do zero, esse era apenas um projeto.
## P4 [B] — Model de usuário e login (D3)

Trocar o model de usuário depois da primeira migration é doloroso. E "login com
Google" é coisa diferente de "conectar o Google".

**Opções**
- **(a)** `Psicologo(AbstractUser)` — o usuário **é** o tenant.
- **(b)** `User` do Django + `Psicologo` OneToOne.
- **(c)** `User` padrão + perfil.

**Recomendo (a)**, com `email` como `USERNAME_FIELD`. Como P1 fechou mono-usuário,
manter duas tabelas é um join em toda query e uma ambiguidade permanente sobre
quem é o tenant. **E recomendo login próprio (e-mail + senha), não login com
Google** — por três motivos: o login não pode depender da verificação do Google
(G1), que ainda nem começou; quem revoga o acesso do app em `myaccount.google.com`
(G7) perderia o login junto; e o produto precisa funcionar para quem não quer
conectar calendário nenhum. O Google entra como **integração**, com `ContaGoogle`
separada.

Vamos com A

## P5 [B] — Isolamento multi-tenant (D4)

Vazamento entre tenants é a falha mais provável e a mais grave. Precisa ser
garantido por construção, não por disciplina de quem escreve a view.

**Opções**
- **(a)** Filtrar por FK na view, na mão.
- **(b)** Base abstrata + manager que **exige** escopo + mixin de view + teste de guarda.
- **(c)** (b) + RLS no Postgres.
- **(d)** Manager implícito por *contextvar* preenchido em middleware (estilo django-multitenant).

**Recomendo (b)**: todo model de domínio herda de uma base com FK `psicologo`; o
manager padrão não devolve queryset sem escopo (`.do(psicologo)`); as views herdam
um mixin que resolve o psicólogo do `request.user`; e um **teste que varre todas as
views e falha se alguma consultar sem escopo**. Descarto (d) porque estado global
implícito quebra em job e em teste — e nós vamos ter jobs. Descarto RLS **agora**
por causa do pooler (P8): com pooling em modo transação, RLS exige `SET LOCAL` a
cada transação e vira armadilha. Mas todo model nasce com `psicologo_id`, então
RLS pode ser ligado depois sem migration de dados.

Vamos com B
## P6 [B] — Onde rodam os trabalhos assíncronos (D5)

No release 1 a necessidade recorrente é: gerar as contas de mensalidade no dia do
vencimento e materializar sessões recorrentes (P12). No release 2 entram
renovação de canal do Google, resync e webhook.

**Fato levantado:** o `../hamilton-api/` roda no Render **sem worker nenhum** —
sem Celery, sem RQ, sem django-q. Introduzir fila é terreno novo para a casa.

**Opções**
- **(a)** Render Cron Job chamando *management command*.
- **(b)** `django-q2` (broker no próprio Postgres).
- **(c)** Celery + Redis.
- **(d)** RQ + Redis.

**Recomendo (a) no release 1** — zero infra nova, zero conta de Redis, e o trabalho
é literalmente "uma vez por dia". Quando o Google entrar, reavaliar com **(b)**
como primeiro degrau: o webhook do Google só avisa que algo mudou, então ele pode
gravar uma marca e deixar o cron sincronizar. Celery a 30 assinantes é operar um
foguete para atravessar a rua.
Vamos para o A. A ideal é que esse projeto seja melhor que o hamilton-api, ele foi o primeiro projeto que construi e deve ter vários erros.

## P7 [B] — Feature gating dos planos X e Y (D6)

Duas perguntas dentro de uma: **o que cada plano libera** (sua decisão de negócio)
e **onde mora a checagem** (minha).

**Onde mora — recomendo:** uma função só, `psicologo.pode('chave')`, lendo
`Plano → Funcionalidade`, exposta em três lugares e em nenhum outro: um decorator
`@exige_funcionalidade('relatorios')` na view, uma template tag para esconder o
item de menu, e o serviço para o caminho de escrita. Middleware **só** para status
de assinatura (inadimplente/suspensa), nunca para feature. `if plano == 'Y'`
espalhado é o que transforma mudança de embalagem comercial em refactor.

**O que cada plano libera — minha proposta, precisa da sua decisão:**
- **X:** pacientes, agenda, sessões e frequência, recebimentos, contas a receber.
- **Y:** tudo de X + Google Agenda + despesas + dashboard/relatórios + exportações.

Pergunta embutida: o Google Agenda é o diferencial que justifica o plano caro, ou
é o gancho que precisa estar nos dois?

No primeiro momento vamos ter apenas um plano que libera acesso a tudo, que libera tudo.

## P8 [NB] — Neon e pooling (D7)

Neon derruba conexão ociosa; `CONN_MAX_AGE` alto produz falha intermitente que só
aparece em produção.

**Recomendo:** endpoint **`-pooler`** (PgBouncer em modo transação),
`CONN_MAX_AGE = 0` no release 1, `CONN_HEALTH_CHECKS = True` e
`DISABLE_SERVER_SIDE_CURSORS = True` — obrigatório com pooling em modo transação.
A 30 assinantes, o custo de abrir conexão é irrelevante perto do custo de depurar
falha intermitente. Reavaliar só se aparecer latência medida. Confirmo os nomes
exatos dos parâmetros na doc do Neon antes de escrever o `settings.py`.
concordo com você
## P9 [NB] — Estáticos no Render (D8)

**Recomendo WhiteNoise** com `CompressedManifestStaticFilesStorage`. É o que o
`../hamilton-api/` já usa em produção no Render, o CSS é um arquivo só e não há
etapa de build. Storage externo aqui seria custo sem contrapartida.
Vamos usar whitenoise 
---

# 3. Fila do grill — domínio e regras

## P12 [B] — Recorrência de sessão: materializada ou calculada? (G9)

"O paciente remarcou só a sessão da semana que vem" é caso corriqueiro, e
`dia_semana + hora + frequência` não representa isso.

**Opções**
- **(a)** Materializar: uma `Sessao` por ocorrência, `Recorrencia` só como gerador.
- **(b)** Calcular sob demanda, com tabela de exceções.

**Recomendo (a)**, como o `complicacoes.md` já indicava. Sub-decisões que preciso
de você: **até onde materializar** (recomendo 8 semanas à frente, esticadas pelo
mesmo cron de P6) e **o que acontece quando a recorrência é editada ou encerrada**
(recomendo: sessões futuras ainda não tocadas são regeradas; sessões passadas e
sessões editadas à mão são preservadas — a edição manual vence o gerador).
Vamos com A
## P21 [B] — O que acontece quando se apaga

Paciente com histórico financeiro não pode sumir; sessão com recebimento também
não.

**Recomendo:** ninguém apaga de verdade. Paciente vira `inativo` (a tela já tem
esse status). `on_delete=PROTECT` em tudo que tem dinheiro pendurado,
`on_delete=CASCADE` só para o que é acessório do próprio dono (endereço, contato
de emergência). Sessão cancelada é `status=cancelada`, nunca `DELETE` — e isso já
é a defesa contra o G11, quando o Google entrar.
Concordo
## P22 [B] — Timezone

O briefing tem `Psicologo.timezone`, o protótipo trata data como string civil, e
o Google usa RFC 3339 com fuso (G10).

**Recomendo:** `USE_TZ = True`, tudo em UTC no banco,
`TIME_ZONE = 'America/Sao_Paulo'` como padrão do projeto, e o campo `timezone` no
psicólogo **existindo mas fixo em São Paulo no release 1**. A conversão acontece
numa camada só. Pergunta para você: existe hipótese real de assinante fora do
horário de Brasília (psicólogo brasileiro morando fora, atendendo online)? Se sim,
o campo precisa de tela; se não, ele é só preparação barata.
Concordo
---

# 4. Decisões de baixo custo — carimbe em bloco ou vete uma a uma

| Item | Recomendação | Por quê |
|---|---|---|
| Dinheiro | `DecimalField(max_digits=10, decimal_places=2)` | O protótipo usa `int`. Centavo existe em Pix e em pacote dividido; `float` em dinheiro é bug garantido. |
| Chave primária | `BigAutoField` | UUID só se a URL não puder revelar contagem. Não é o caso: as telas são privadas. |
| `db_table` | Português, explícito | Convenção da casa (`../hamilton-api/`), e facilita consulta manual no Neon. |
| `verbose_name` | Em português, em todo campo | O admin do Django vira ferramenta de suporte de graça. |
| Duração da sessão | Campo em `Sessao` com default do consultório (50 min) | Varia por paciente (casal, infantil) e o valor precisa acompanhar. |
| Cadastro de paciente | Manter os campos do protótipo, com `ResponsavelLegal` obrigatório para menor de 18 | Já está desenhado e aprovado. |
| Migrations | Versionadas no git, sem exceção | No `../hamilton-api/` elas são git-ignored e exigem `git add -f`. Não repetir. |
| Testes | Django test runner, sem pytest | Convenção da casa; menos dependência. |

---

# 5. Backlog de negócio

### N1 [adiada — sem assinatura no piloto] — Inadimplência do **assinante**
Quando a assinatura fica inadimplente: bloqueia, vira somente-leitura ou tem
carência? Quantos dias? A agenda de amanhã é dado operacional dele — cortar acesso
a isso gera cancelamento e reclamação. *Minha inclinação:* 7 dias de carência com
aviso, depois somente-leitura, nunca bloqueio total enquanto houver dado dele lá
dentro.

### N2 [RESPONDIDA] — Verificação do app no Google: quem e quando
Exige domínio próprio, homepage pública, política de privacidade publicada, posse
de domínio verificada no Search Console e vídeo do fluxo de consentimento. **A
revisão leva semanas e nada disso depende do código existir.**

**Resposta:** o Paulo conduz, **depois** de o sistema estar validado. O piloto
roda sem Google Agenda justamente porque a revisão demora. Consequência aceita:
no piloto o psicólogo mantém a agenda dele em paralelo — ver a ressalva no
`demandas.md`.

### N3 [NB] — Convênio: existe pagador que não é o paciente?
Cortei do release 1. Se convênio entrar, `Recebimento.paciente` deixa de ser a
resposta para "quem pagou" e aparece uma fonte pagadora. É mudança de modelo, não
de tela.

### N4 [adiada — sem cobrança no piloto] — Preço, ciclo e trial dos planos X e Y
Quanto custa cada um, mensal ou anual, e existe período de teste? Sem isso não dá
para criar a assinatura no Asaas nem definir os estados de `Assinatura`.

### N5 [RESPONDIDA] — Como o psicólogo entra no sistema
Auto-cadastro público na home, ou nós criamos a conta e mandamos o convite? Com
meta de 30 clientes, convite é defensável e economiza tela de signup, verificação
de e-mail e defesa contra cadastro falso.

**Resposta:** nós criamos a conta.

### N6 [NB] — Cancelamento: o que acontece com os dados
Retenção, exportação, exclusão a pedido. Não é a conversa de LGPD (que é do
jurídico) — é a regra de produto: por quanto tempo guardamos, e ele consegue levar
os dados dele embora?

### N7 [RESPONDIDA] — PF ou PJ no cadastro
`complicacoes.md` C9: o módulo fiscal futuro só serve para PF. Capturar isso no
cadastro custa um campo agora e evita descobrir tarde que parte da base é PJ.

**Resposta (P24):** o produto atende **os dois**, com upgrade PF→PJ. Não é um
campo — é `PerfilFiscal` com vigência, porque quem vira PJ no meio do ano precisa
de Carnê-Leão no primeiro semestre e DAS no segundo. Flag booleano reescreveria o
passado.

### N8 [RESPONDIDA] — Lembrete de sessão para o paciente
A ficha tem aba "Preferências" prometendo lembrete automático. Isso é WhatsApp ou
e-mail? Tem custo por mensagem, provedor e opt-in.

**Resposta (P30):** **e-mail**, usando o SMTP que já existe. WhatsApp sai do
escopo — exigiria número profissional e provedor de API que não temos. **Ligado
por padrão**, sem campo de opt-in por paciente: a decisão foi explícita de que o
custo de confidencialidade é aceitável nesta fase. Registrado em G20 o que isso
implica operacionalmente.

---

# 6. Escopo

## P16 [B] — O corte dos releases

**Minha proposta, para você atacar:**

- **Release 1 — o protótipo com dados reais.** Models e migrations, login por
  convite, cadastro de pacientes, horário de atendimento, agenda própria com
  bloqueios, sessões com frequência, recorrência materializada, contas a receber e
  recebimentos, painel. Sem Google, sem assinatura, sem despesas.
- **Release 1.5 — o que faz virar produto vendável.** Assinatura via Asaas,
  feature gating, despesas e dashboard.
- **Release 2 — Google Agenda.** Só depois da verificação aprovada.
- **Depois:** relatórios, marketing, portal do paciente, mobile, fiscal.

**A contradição que precisei apontar:** o Release 1 não é vendável — não cobra
ninguém.

**Resposta: piloto gratuito.** Os primeiros entram sem pagar e sem Asaas.
Cobrança e Google Agenda ficam para depois de o núcleo estar validado.

---

# 7. Google — decisões de 05/09/2026

## P25 [SUPERADA pela P31] — Escopo do Google: agenda inteira ou calendário dedicado?

Decidida como `calendar.events` e revertida no mesmo dia, quando apareceu uma
terceira opção que não estava na mesa.

**O que se perguntou:** pedir `calendar.events` (ler e escrever na agenda
existente do psicólogo) ou `calendar.app.created` (calendário secundário que só
enxerga o que criamos)?

**O que se decidiu primeiro:** `calendar.events`, para preservar a GOOG-02
(importar os compromissos que ele já tem).

**Por que caiu:** a pergunta tinha só duas opções porque as duas pressupunham que
*o psicólogo nos autoriza*. A terceira — **nós compartilharmos um calendário
nosso com ele** — inverte a direção da autorização e elimina a verificação
inteira. Ver P31.

**Lição que vale registrar:** quando duas opções parecem igualmente caras,
verificar se a premissa comum às duas é obrigatória. Aqui era "precisamos de
OAuth", e não era.

## P29 — Link `eventedit` + `.ics` para o paciente

**Decidido.** Trilha sem OAuth, independente do épico do Google. O paciente não
tem conta no sistema, então nenhuma integração OAuth jamais alcança a agenda
dele: `.ics` é o único caminho. Sobrevive à P31 sem alteração.

## P30 — E-mail de confirmação, ligado por padrão

**Decidido.** Vai para paciente e psicólogo, ligado por padrão, sem opt-in por
paciente. WhatsApp fora de escopo por não termos número profissional.

Ressalva registrada e aceita: e-mail sobre consulta pode chegar a caixa
compartilhada. A decisão foi explícita de que o custo é aceitável nesta fase.
Consequências operacionais em `complicacoes.md` G20.

## P31 — Calendário compartilhado, como o Psicomanager

**Decidido.** Substitui a P25 e reescreve o épico do Google. Detalhes e
consequências em `perguntas.md`, seção 1, e em `complicacoes.md` parte 1.



---

# 8. Ressalva sobre a N4 — três planos não reabrem a P16

A resposta da N4 define **três planos com cota** (Gratuito, Pro, Premium). Lida
isolada, ela contradiz a P7 ("um plano só"), a P16 ("`Plano` e `Funcionalidade`
não entram no modelo") e a P37, respondida no mesmo dia.

**Não há contradição real, e a distinção importa:**

- A N4 responde **o que os planos serão** — decisão comercial, agora conhecida e
  registrada para não se perder.
- A P16 e a P37 respondem **o que entra no modelo agora** — e continuam valendo:
  o piloto não cobra, então `Plano`, `Funcionalidade` e `Assinatura` seguem fora.

**Consequência de desenho que a N4 acrescenta:** com plano por cota, o gate
`psicologo.pode('chave')` deixa de bastar. É preciso também `consumir(chave, n)`
e um registro de consumo, porque cota é número, não booleano. Isso não muda o que
se constrói agora — muda a **forma** da função que a ASS-04 já mandava criar.
Ela nasce com os dois métodos; no piloto, `consumir` sempre autoriza.

**Dependência externa registrada:** a cota de "transcrição de sessão" pertence ao
prontuário por áudio, que é de **outro time** e está fora do escopo deste
produto. A chave de cota existe no desenho; a feature que a consome, não.


---

# 9. Receita Saúde — reverificado em 05/09/2026

O C1 dizia "não existe API oficial". O PsicoManager anuncia "Receita Saúde
ilimitado" no plano Individual Plus, o que parecia contradizer. **Reverificado: o
C1 continua correto.**

- **Não há API oficial da Receita Federal** para emitir Receita Saúde. A emissão
  acontece no app "Meu Imposto de Renda" / e-CAC, com login gov.br nível prata ou
  ouro e CRP ativo.
- O **Integra Contador** do SERPRO cresceu (84 serviços em 2025, mais recursos em
  junho/2026) e vai inspirar a plataforma da Reforma Tributária — mas segue
  centrado em **pessoa jurídica**. Nada de IRPF-PF, Carnê-Leão ou Receita Saúde.
- A **Rebots** continua sendo a única "API" do mercado, e continua sendo **RPA**:
  ela própria se descreve como "motor de automação" que processa a solicitação
  com a Receita e devolve o PDF assinado por callback. REST, JWT, sandbox — e
  **preço, SLA e exigência de credencial não são públicos**.

**O que não foi possível determinar:** o que exatamente o PsicoManager entrega
com "Receita Saúde ilimitado". A página de planos afirma isso, mas o blog deles
descreve o próprio papel como "suporte técnico e orientação", e a página de
funcionalidades não menciona API, gov.br nem certificado. As hipóteses são
**(a)** usam Rebots ou equivalente, ou **(b)** "ilimitado" significa registrar e
controlar recibos dentro do sistema, não emiti-los. Só uma conversa com o
comercial deles resolve — está registrado como F-h em `perguntas.md`.

**Consequência para nós:** nada muda. O caminho continua sendo o do C10 —
o lado da receita o governo já resolveu (o recibo cai sozinho no Carnê-Leão), e o
que ninguém resolve é o **livro caixa de despesas dedutíveis** e a previsão do
DARF. Baixo risco, alto valor. Prometer "integração com o Receita Saúde" continua
sendo o que o C1 proíbe.

---

# 10. Prontuário por áudio — 27/09/2026

## P40 — O prontuário por áudio vem para dentro, reescrito em Django

O código do Exyo Clínico (Arthur Pinho) foi trazido para `referencia/` em
21/09/2026. **Não é portar, é reescrever:** stack incompatível (FastAPI+SQLite+JWT
+React contra Django+Postgres+sessão+template), e o pior — ele duplica dois
models que já existem aqui (`psychologists` = nosso `Psicologo`; `cases` = nosso
`Paciente`). Dos ~4.757 do repositório, o que carrega valor são ~700: o
`SYSTEM_PROMPT` do CFP, a separação prontuário oficial × notas privativas, e o
layout do documento. O resto é encanamento que já temos, e melhor. Nenhuma linha
de `referencia/` é instalada ou importada.

## P41 — As escolhas que a PRO-01 travava

Entrevista com o dono (grilling) fechou:

| Decisão | Escolha | Consequência |
|---|---|---|
| Transcrição | API da OpenAI (Whisper), **não** faster-whisper local | Cabe no `starter`, não reabre a P6. Inverte o sigilo do autor; mitigado por **descartar o áudio após transcrever**. Continua travado por F-q (base legal) para paciente real |
| Síntese | OpenAI `gpt-4o` | Preserva o `SYSTEM_PROMPT` calibrado |
| Chave OpenAI | **Só no `.env`**, sem campo por profissional | Plataforma paga e controla custo; sem chave, cai no modo demonstrativo |
| Modelo de dados | App `prontuario` reusando `Paciente` (+ `FichaClinica`), **não** a `Sessao` da agenda | Não duplica paciente; registro numerado por paciente |
| Exportação | PDF e DOCX | Notas privativas baixam separadas, sem assinatura |
| Navegação | Sai Marketing e "Meu consultório"; entra Prontuário; Configurações vira hub com abas | NAV-01 e CFG-01 |

**Gate mantido:** PRO-06 (retenção CFP 5 anos, auditoria, backup) e PRO-07
(criptografia em repouso) seguem abertas, além de F-q. Enquanto não fecharem, a
feature roda **só com dados fictícios** — a faixa de aviso do autor permanece.

---

## P42 [21/10/2026] — Gates do prontuário resolvidos: liga com dado real

Jurídico aprovou e produziu os documentos. As decisões:

- **F-q (base legal):** resolvida. O **consentimento é assinado por fora**, não
  pelo sistema — não se constrói fluxo de consentimento no app. A função de
  áudio→OpenAI é liberada como está.
- **F-t (backup):** resolvida — plano do Neon contratado e política de backup
  escrita.
- **F-u (guarda de 5 anos):** guardar **no banco e no backup**. Nada de purga: o
  app já não apaga registro (sem view de exclusão, FKs `PROTECT`, assinado
  congela). Retenção é o comportamento padrão.
- **F-v (modelo):** trocável pelo `.env` (`OPENAI_MODEL`); a princípio
  `gpt-5.6-high-luna`. Sem fallback cruzado: a síntese nunca cai para outro
  modelo em silêncio.
- **PRO-07 (criptografia em repouso): descartada.** Decisão explícita de não
  cifrar `evolucao`/`notas_privativas`. O áudio já não persiste (continua valendo
  da P41).

**Consequência:** com `OPENAI_API_KEY` no `.env`, o pipeline (transcrição +
síntese) roda com dado real. O que sobra de PRO-06 — trilha de auditoria (quem
leu, quando) e "correção vira registro novo" — não entrou neste corte e segue
em `demandas.md`.
