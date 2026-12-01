# Decisões do exyo_individual

Cada escolha entre o A e o B, com o motivo. As decisões de modelagem estão
detalhadas na tabela "conceito → decisão" de
[docs/modelo-de-dados.md](docs/modelo-de-dados.md); aqui ficam o resumo e as
decisões que não são de modelagem. As siglas `P..`, `G..`, `F..` nos
comentários do código são do B e estão em `docs/perguntas.md` e
`docs/complicacoes.md`; `ADR-xxx` são do A.

## D-001 — O que foi copiado do B

Copiada a pasta como estava, com as mudanças não commitadas. Ficaram de fora:
`.git` (o projeto novo tem histórico próprio), `.venv` (recriado), `media/`
(arquivos gerados), `.claude/` e `.github/` (não há GitHub aqui) e
`referencia/` (671 MB do protótipo antigo, com banco e uploads; o código do B
não importa nada de lá).

`docs/` passa a ser versionado: o repositório é só local, e é lá que ficam o
esquema de dados e as siglas que os comentários citam.

## D-002 — Chaves da Meta

A missão dizia que as chaves do WhatsApp não estavam em nenhum `.env` local do
A. O MCP do Render não devolve variáveis de ambiente, mas as sete variáveis
estão em `projeto_hamilton/clinico-individual/.env.producao`. Foram copiadas
de lá para o `.env`, só as `WHATSAPP_*`, com `WHATSAPP_ATIVO=0`. Nenhum outro
valor daquele arquivo (banco e `SECRET_KEY` de produção) foi usado.

## D-003 — Esquema de dados (aprovado pelo Paulo em 01/12/2026)

Resumo das escolhas; o motivo de cada uma está em `docs/modelo-de-dados.md`.

| Assunto | Ficou com |
|---|---|
| Base de model e escopo | B (escopo explícito), com a checagem de mesmo dono do A |
| Âncora de agenda e financeiro | `Caso` do A, com sessão materializada e conta gravada do B |
| Cobrança combinada | `CondicaoDeCobranca` por caso, com vigência (A) |
| Regime PF/PJ | `PerfilFiscal` do B; `MudancaDeRegime` não vira tabela |
| Sessão | `Sessao` do B, com as situações de cancelamento e `cobrada` do A |
| Google Agenda | B (conta nossa, sem OAuth por psicólogo) |
| Contas e recebimentos | B |
| Despesa | regra + baixa do A, com categoria e comprovante do B |
| Prontuário | registro do B (5 perguntas, áudio, notas privativas) + versões do A |
| Ficha clínica | campos do B + encerramento e "só acrescenta" do A |
| Documentos e arquivos | A, com o gerador de PDF/DOCX do B |
| Auditoria | A, em app próprio (`core` não pode ter tabela) |
| Isolamento | gerenciador do B + RLS do A |

## D-004 — Visual (etapa 10, parte 1)

- **Paleta.** Laranja `#EB6A0A` como preenchimento. Branco sobre ele dá 3,1:1 e
  reprova no AA, então o texto sobre laranja é escuro (`--on-accent`, 5,5:1).
  Link e texto de marca usam `--primaria-deep` (6,5:1 sobre o fundo). Os pares
  conferidos estão no comentário do topo de `static/css/hamilton.css`.
  `--warn`, `--danger`, `--success` e `--muted` foram escurecidos: os tons do B
  não chegavam a 4,5:1 no tema claro.
- **Cor secundária.** O terracota do B ficava indistinguível do laranja; virou
  um petróleo (`--secundaria`).
- **Tema escuro removido.** No B o escuro era o único tema, fixo no HTML, sem
  alternância. Com o claro como padrão, o bloco escuro ficaria sem uso. Se o
  Paulo quiser a alternância, é uma demanda.
- **Navegação.** Pedido do Paulo: topbar no computador, sidebar só no celular.
  Um único `<nav>` (`componentes/menu.html`) serve aos dois.
- **Ícones.** Lucide → Phosphor duotone, ainda inline em
  `componentes/icone.html` (o B não queria fonte de ícones externa). O arquivo
  é gerado a partir do pacote `@phosphor-icons/core@2.1.1` (MIT).
- **Fontes.** Fraunces nos títulos e Outfit no texto, no lugar de DM Serif
  Display e DM Sans.
- **Marca.** Os templates passaram de "Hamilton individual" para "Exyo
  individual" e o ícone da Allos deu lugar a um próprio. **Suposição minha**, a
  partir do nome da pasta; falta o Paulo confirmar o nome e o logotipo.
- **Celular.** O B não tinha layout para tela estreita. Abaixo de 1024px o
  menu vira gaveta; abaixo de 640px a ação principal da tela flutua no canto.

## D-005 — Etapa 2: o que ficou diferente do que cada sistema fazia

- **Caso individual nasce no `Paciente.save()`.** No A quem criava era o
  serviço de cadastro. Aqui o B cria paciente por formulário, admin, comando
  de demonstração e teste; pôr no `save()` garante "todo paciente tem caso
  individual" por qualquer caminho.
- **A primeira condição de cobrança vale desde sempre.** Sessão lançada com
  data anterior ao cadastro usa a primeira condição, em vez de ficar sem preço.
- **Inativar/reativar paciente (B) virou encerrar/retomar atendimento.** O
  encerramento pede o desfecho (do A). O status ativo/inativo do paciente
  continua existindo e é atualizado pelo serviço: quem não segue em outro
  atendimento com horário fixo ou sessão marcada passa a inativo.
- **Encerrar desmarca as sessões futuras, não as cancela.** Sessão que ainda
  não aconteceu sai da agenda e não entra na conta de cancelamentos. Se ela já
  tem evento no Google, o evento é apagado antes; se o Google falhar, a sessão
  fica como cancelada e pendente para o cron. O mesmo passou a valer ao
  encerrar um horário fixo — no B as sessões eram apagadas e o evento ficava
  órfão no Google.
- **Cobrar o cancelamento do paciente** é uma opção própria na lista de
  frequência ("Paciente cancelou (cobrar)"), para caber num gesto só.
- **Quem cancelou** é perguntado no formulário da sessão com dois botões;
  sem resposta, vale "paciente cancelou".
- **Onde moram as views.** Criar e editar atendimento coletivo: `pacientes`.
  Encerrar e retomar: `agenda` (mexe nas sessões). Ficha do atendimento:
  `painel` (junta agenda e financeiro), como a ficha do paciente do B.
- **`tblib`** entrou no `requirements.txt` para o `test --parallel` conseguir
  mostrar o traceback de um teste que falha.

## D-006 — Etapa 3: isolamento por linha e auditoria

- **Escopo explícito do B + RLS do A, sem `ContextVar`.** O A guardava "quem é
  o psicólogo da requisição" numa variável de contexto que os managers liam. O
  B passa o psicólogo à mão (`objetos.do(psicologo)`), e isso ficou. O
  middleware só fala com o banco: abre a transação, desce de papel e declara o
  dono na variável `exyo.psicologo_id`.
- **O papel é devolvido no fim da requisição.** `SET LOCAL` sobrevive a um
  savepoint liberado, e os testes do B são `TestCase` (uma transação por
  teste). Sem o `RESET ROLE` explícito, a primeira requisição prenderia o
  resto do teste ao papel dela. O A resolvia usando `TransactionTestCase` nas
  telas, o que deixava a suíte dele em 11 minutos em série.
- **Requisição que responde 500 desfaz a transação.** Efeito de ter uma
  transação por requisição; no B cada gravação valia sozinha.
- **Comandos agendados usam o papel dono.** `migrate`, a suíte e os crons do B
  percorrem todos os psicólogos de uma vez (`Model.todos`), e são operação,
  não requisição. O `settings.py` escolhe a `DATABASE_URL_MIGRACAO` para tudo
  que roda por `manage.py`, menos o `runserver`. O que precisar percorrer
  psicólogos **dentro** de uma requisição (o cron dos lembretes, que chega por
  HTTP) usa `core.db.no_escopo_de`.
- **A tabela de sessão saiu do alcance da requisição autenticada** (do A). As
  telas de login, logout e senha correm sob o papel da web
  (`core.escopo.dispensa_escopo`).
- **`/admin/` só enxerga os dados do próprio usuário.** Consequência do RLS. A
  "administradora que atravessa o isolamento" do A não foi trazida.
- **Auditoria em app próprio**, porque o teste de arquitetura do B proíbe
  tabela em `core`. O autor da linha é o dono do registro: só há um usuário
  por conta. Cobre os models financeiros além dos clínicos, como pedido.
- **A trilha é protegida por `REVOKE`, não por gatilho.** A requisição só tem
  `SELECT` e `INSERT` na tabela. Gatilho impediria o descarte da conta, que
  apaga em cascata como dono.
- **Checagem de mesmo dono estrutural.** No A cada `clean()` chamava
  `exigir_mesmo_dono`, e a validação rodava em todo `save()`. O B não valida no
  `save()`. Aqui `ModeloDoPsicologo.save()` confere toda chave estrangeira para
  outro model com dono, sem depender de cada model lembrar.
- **`RespostaPosSessao` ganhou dono**, para entrar no RLS como todo dado
  clínico, e passou a ser gravada uma a uma (é o `save()` que alimenta a trilha).

## D-007 — Testes de tela e etapa 10, parte 2 (transição e progresso)

- **Testes de tela em Python, dentro da suíte do Django** (`testes_e2e/`, com
  `StaticLiveServerTestCase` e Playwright para Python), e não um projeto
  Node à parte: rodam com `manage.py test`, usam as mesmas fábricas de dados
  e a mesma suíte verde vale para tudo. Cada fluxo é uma classe-mãe herdada
  por `NoComputador` (1440×900) e `NoCelular` (390×844, toque), como o Paulo
  pediu. Todo teste reprova erro no console e página que rola na horizontal.
- **Playwright 1.63.0**, porque usa o Chromium 1243 que já está no cache da
  máquina (as versões mais novas pediriam outro download).
- **`requirements-dev.txt`** para o que só a suíte usa (Playwright, `tblib`):
  produção instala só o `requirements.txt`.
- **Transição de tela e barra de progresso** vieram do A (épico E1) com o
  mínimo: CSS de View Transitions e um script de 30 linhas em
  `static/js/navegacao.js`. A "estrela da marca" na abertura não veio: era
  identidade do Polaris.
- **Relatório da clínica para exportar** fica para depois do merge da etapa 6,
  porque o export usa o gerador de PDF/DOCX que ela vai escolher.

## D-008 — Merge das etapas 4 a 9

- **Merges sem rodar a suíte**, por instrução do Paulo (economizar tokens até
  o produto estar pronto). Conferido só com `check` e `makemigrations --check`.
- **`AssinaturaMiddleware` antes do `CadastroCompletoMiddleware`**: quem ainda
  não escolheu entre testar e assinar vai primeiro para a assinatura; por isso
  `assinatura` e `pagar_assinatura` estão nas rotas liberadas do quiz.
- **`assinaturas` é quase folha**: só conhece `core`, `auditoria` e `contas`;
  nenhum app de domínio o importa. Fica fora da auditoria (é o estado da conta
  na plataforma, não dado de paciente nem dinheiro do consultório).
- **Migrations não foram regeneradas do zero** depois dos merges: as
  incrementais estão coerentes e várias são escritas à mão (RLS, imutável,
  baixa de despesa). Regenerar seria só higiene com risco de perder RLS. O
  banco foi recriado aplicando-as do início.

## D-009 — Assinatura pelo Asaas e preço no admin (respostas do Paulo, 01/12/2026)

- **Preço mensal editável pelo administrador.** Saiu o `ASSINATURA_VALOR_MENSAL`
  do `.env`; entrou a tabela `preco_da_assinatura` (uma linha, `id = 1`,
  criada vazia pela migration), editada em `/admin/` › Preço da assinatura.
  Todo psicólogo lê; a policy do banco só deixa **superusuário** alterar,
  inclusive por SQL cru. Mudar o preço vale para quem assinar dali em diante.
  A conta demo nasce superusuário para isso poder ser testado localmente.
- **Asaas por assinatura + fatura hospedada**, não pelo checkout: `POST
  /customers`, `POST /subscriptions` (mensal) e redirecionamento para o
  `invoiceUrl` da primeira cobrança. É a parte mais estável da API, e o cartão
  nunca passa pelo Exyo. Cliente exige CPF (a tela avisa se faltar).
- **PIX é a cobrança PIX mensal**, enviada pelo Asaas por e-mail. O valor
  interno continua `pix_automatico` (sem migração de dado), mas o rótulo virou
  "PIX". PIX Automático de verdade (autorização no banco) fica para depois.
- **Webhook** em `/assinatura/webhook/asaas/`, autenticado pelo cabeçalho
  `asaas-access-token` (`ASAAS_WEBHOOK_TOKEN`; vazio recusa tudo). O corpo não
  é levado ao pé da letra: a assinatura é relida na API, e a
  `externalReference` que nós gravamos diz o dono; só então a requisição
  anônima assume o escopo dele (`core.db.no_escopo_de`). Não foi preciso
  afrouxar o RLS nem criar policy para o papel da web.
- **Ativa em `PAYMENT_CONFIRMED` ou `PAYMENT_RECEIVED`** (cartão confirma
  ~30 dias antes de "receber"). Mensalidades seguintes não mudam a data.
  `SUBSCRIPTION_DELETED`/`INACTIVATED` levam ao novo estado **cancelada**,
  que tranca como o fim do teste; o psicólogo também cancela pela tela.
  Atraso de pagamento (`PAYMENT_OVERDUE`) ainda não tranca: tolerância é
  decisão de negócio em aberto.
- **Simulação** só com `DEBUG` **e** sem `ASAAS_API_KEY`.
- **Migrations ficam como estão** (resposta à pergunta da D-008).
- **A demo recriada passa pelo tour** (resposta do Paulo); há teste.
