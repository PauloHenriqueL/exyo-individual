# Demandas do exyo_individual

Memória do projeto. Leia "Objetivo atual" e "Em andamento" e continue do
**Próximo passo**. Decisões com o motivo ficam em [decisoes.md](decisoes.md);
o esquema de dados, em [docs/modelo-de-dados.md](docs/modelo-de-dados.md).

## Objetivo atual

Criar o `exyo_individual` juntando dois sistemas Django que fazem a mesma
coisa (ERP do psicólogo autônomo). A base é o **B** (`../clinico-individual`);
as funcionalidades do **A** (`../projeto_hamilton/clinico-individual`) entram
nele. Os dois são só leitura. Banco novo e vazio (`exyo_dev`), com dados de
demonstração. Repositório em <https://github.com/PauloHenriqueL/exyo-individual>
(público, push em 02/12/2026); ainda sem deploy.

**Pronto quando:** as 13 entregas abaixo estão marcadas, a suíte inteira está
verde (incluindo o teste de arquitetura), o servidor roda em
<http://localhost:8003/> e há screenshots das telas principais em desktop
(1440px) e mobile (390px).

## Ambiente

- Banco: `exyo_dev` no Postgres local, porta 5432. Nunca usar `hamilton_dev`.
- Servidor: `.venv/bin/python manage.py runserver 8003`
- Testes: `.venv/bin/python manage.py test --noinput --parallel 4`
- `.env` fora do git. WhatsApp com `WHATSAPP_ATIVO=0` até o Paulo pedir envio real.
  O webhook da Meta continua apontando para o A: não mexer.

## As 13 entregas

- [x] 1. Lembretes por WhatsApp (app `lembretes`)
- [x] 2. Documentos clínicos (app `documentos`)
- [x] 3. Assinatura (app `assinaturas`) — pagamento ainda simulado; preço e gateway em "Bloqueado"
- [x] 4. Anamnese por temas e versões do prontuário
- [x] 5. Auditoria LGPD/CFP
- [x] 6. Isolamento por RLS com os papéis owner/web/app
- [x] 7. Atendimento individual, de grupo, de casal ou de família (`Caso` e `Participacao`)
- [x] 8. Encerramento do caso (`Desfecho`) com retomada, contato de emergência e frequência por caso
- [x] 9. Outros ganhos e fluxo de caixa
- [x] 10. Anonimização antes da IA, limite de sínteses por mês e rodapé de IA
- [x] 11. Link para o paciente se cadastrar sozinho
- [x] 12. Cadastro do terapeuta em passos, boas-vindas, tour e histórico de regime PF/PJ
- [x] 13. Demais ganhos de experiência (transição de tela, barra de progresso, "trabalhando", relatório da clínica)

Mais o visual: estrutura do B, cor principal laranja, tema claro, contraste AA.

### Pedidos do Paulo durante o trabalho (01/12/2026)

- [x] No final, rodar os testes **tanto para o celular como para o computador**
      (E2E Playwright nas duas larguras, 390px e 1440px). 🟡 A base existe em
      `testes_e2e/` (cada fluxo roda nas duas classes `NoComputador` e
      `NoCelular`) com 7 fluxos × 2 = 14 testes verdes, cobrindo as etapas 0–3.
      Falta acrescentar um fluxo por entrega das etapas 4–9 depois do merge.
- [x] Mudar a disposição dos elementos para não parecer cópia: navegação na
      **topbar no computador** (no celular pode ser sidebar), outra disposição
      dos botões e outros ícones.
- [x] Corrigir a diagramação do botão "Abrir" no celular.
- [x] Fonte mais estilizada.

## Etapas

| # | Etapa | Entregas | Situação |
|---|---|---|---|
| 0 | Copiar o B, rodar e passar nos testes na pasta nova | — | ✅ 422 testes verdes |
| 1 | Esquema de dados unificado | — | ✅ aprovado pelo Paulo em 01/12/2026, com as cinco recomendações |
| 2 | `Caso`/`Participacao` + `Desfecho` | 7, 8 | ✅ 484 testes verdes |
| 3 | Isolamento por RLS + auditoria | 5, 6 | ✅ 527 testes verdes |
| 4 | Cadastro em passos + convite do paciente | 11, 12 | ✅ no main, suíte verde |
| 5 | Anamnese, versões do prontuário e anonimização | 4, 10 | ✅ no main, suíte verde |
| 6 | Documentos | 2 | ✅ no main, suíte verde |
| 7 | Outros ganhos e fluxo de caixa | 9 | ✅ no main, suíte verde |
| 8 | WhatsApp | 1 | ✅ no main, suíte verde |
| 9 | Assinatura | 3 | ✅ no main, suíte verde |
| 10 | Visual laranja e ganhos de experiência | 13 | ✅ telas conferidas em 1440/390 (54 sem erro), CSS do merge corrigido, relatório da clínica em PDF/DOCX, suíte + E2E verdes |

## Em andamento

### Sessão de 07/12/2026 — produção no Render, foco no fluxo do terapeuta

**Produção:** <https://exyo-individual.onrender.com> (serviço Render
`exyo-individual`, id `srv-dc85gnqjnfac73fh6a7g`, workspace
`tea-cvsp9g24d50c73d5gt6g`, branch `main`). O deploy automático por commit
**não dispara**: depois do merge, acionar pelo MCP do Render (`trigger_deploy`)
e conferir `get_deploy` até `live`. `OPENAI_API_KEY` já está no serviço;
`OPENAI_MODEL=gpt-4o` foi setado direto no serviço (ele não é gerido por
blueprint, o `render.yaml` não altera as variáveis).

**Regra do Paulo:** não pedir autorização — suíte verde, commit, PR, merge,
deploy e só avisar no fim. Foco do produto: **limitar funções e facilitar o
trabalho do terapeuta** (menos telas, menos campos).

**Já no ar (mergeado e deployado):**
- PR #1 — IA do prontuário nasce ligada (`usa_ia_no_prontuario` default True +
  migration `contas/0004`); a home logada redireciona para a lista de
  pacientes (o painel/KPIs/sessões do dia saíram, item "Painel" fora do menu,
  tour de boas-vindas foi para a lista); botões **Prontuários / Agendar /
  Ficha** por paciente; tela `prontuario/paciente/<id>/registros/`
  (`prontuarios_do_paciente`) com registros datados e "Sessões a registrar";
  valor da sessão pré-preenchido ao agendar (`valor_do_caso`).
- PR #2 — "Escrever prontuário" não respondia ao clique (camada
  `.lista.clicavel .nome::after` engolia o botão): virou POST que abre o
  registro direto no editor; ícone de microfone (`microfone` em
  `componentes/icone.html`) no lugar do joinha; `testes_e2e/test_hub_do_paciente.py`.
- PR #3 — síntese fiel ao relato: o prompt (`prontuario/ia.py`) proíbe
  inventar e escreve "Não registrado pelo(a) profissional." onde faltou
  (validado com chamada real ao gpt-4o).

**PR #4 (branch `claude/registro-rapido`) — mergeado e deployado em 07/12/2026:**
1. **Prontuário em uma caixa só** (pedido: "o terapeuta não gosta de 4
   caixas"). O relato vive na resposta nº 1 (`NUMERO_DO_RELATO`);
   `servicos.relato_de` junta registros antigos das cinco perguntas;
   `servicos.salvar_relato`; `criar_registro(..., relato='')`. Tela:
   `prontuario/_relato.html` + `static/js/gravador.js` (o áudio transcrito
   **soma** ao texto da caixa). Transcrição virou `prontuario/transcrever/`
   (`transcrever_audio`, não grava nada); botão "Gerar prontuário com IA".
   Prompt da IA recebe um "RELATO" único.
2. **Registrar consultas realizadas de uma vez** (fim do mês):
   `/consultas-realizadas/` (`registrar_consultas`, view em `painel/views.py`,
   regra em `painel/consultas.py`, tela `painel/registrar_consultas.html`).
   Paciente + "quantas consultas foram" → N blocos com data, hora (opcional),
   valor já preenchido com o combinado (editável) e uma caixa de prontuário com
   "Gravar áudio". Salvar cria sessão **realizada** + conta a receber +
   registro com o relato. Depois a tela do paciente gera os prontuários com IA
   em fila (`?gerar=ids` → `prontuario/<id>/sintetizar/`, `sintetizar_registro`).
   Há abas "Agendar próxima sessão | Registrar consultas realizadas" na tela
   de agendar e o botão principal da tela de prontuários do paciente leva lá.
3. **Lembretes de WhatsApp ligados por padrão e na ficha do paciente**:
   defaults True em `Psicologo.whatsapp_*` e em
   `Paciente.whatsapp_lembrete_sessao/aviso_pagamento` (migrations
   `contas/0005` e `pacientes/0005`, que ligam também nos existentes); cartão
   "Lembretes por WhatsApp" em `pacientes/ficha.html` postando para
   `whatsapp_do_paciente` (`voltar=ficha`). **Decisão:** o consentimento do
   paciente (LGPD) **não** é marcado sozinho pelo sistema — sem ele nada é
   enviado; o terapeuta marca uma caixa na ficha. `FormularioDeAdesao.save`
   deixou de desligar as mensagens quando falta consentimento.

**Testes no fechamento do PR #4:** unidade 1106 OK (`--parallel 4`),
`testes_e2e` em série OK (inclui `test_hub_do_paciente`: hub, escrever
prontuário, caixa única com áudio, 3 consultas de uma vez, lembretes na ficha).

**PR #5 (branch `claude/google-na-agenda`) — mergeado e deployado em 07/12/2026 (unidade 1111 OK, E2E 56 OK):**
- Botão **Conectar ao Google Agenda** no topo direito da agenda
  (`conectar_google`, POST): cria o calendário da conta e manda o convite
  (`servicos.provisionar_calendario`); com calendário, vira "Google Agenda
  conectado" (reenviar convite). **Em produção a integração está desligada**
  (`GOOGLE_AGENDA_ATIVO=0`, sem `GOOGLE_CLIENT_ID/SECRET/REFRESH_TOKEN` no
  Render): o botão avisa que ainda não está ligada. Para funcionar, o Paulo
  precisa criar as credenciais OAuth da conta Google que será dona dos
  calendários e pôr as 3 variáveis + `GOOGLE_AGENDA_ATIVO=1` no Render.
- **Configurações** saiu da barra e foi para o menu do nome (canto superior
  direito), com ícone de engrenagem (`engrenagem` em `componentes/icone.html`);
  `itens_menu_rodape` deixou de existir.

**Próximo passo:** pedir ao Paulo o teste em produção (gravar áudio real,
"Gerar prontuário com IA", registrar consultas realizadas). Ideias em aberto,
ainda não pedidas: pré-marcar a autorização de WhatsApp (decidi não fazer por
LGPD — perguntar), botão "Registrar consultas" direto na lista de pacientes.

**Como rodar localmente (worktree):** `.env` copiado da raiz;
`/home/paulo/Documentos/projetos/allos/exyo_individual/.venv/bin/python manage.py …`;
servidor pela configuração `exyo` do `.claude/launch.json` (porta 8003); conta
demo `demo@exemplo.com.br`.

**Pendências conhecidas:** teste da IA com chamada real em produção depende
do login do Paulo; na conta de teste o valor aparece `0,00` porque o valor
combinado do paciente e o padrão do consultório estão zerados (não é bug).

---


> Instrução anterior de pausar os testes já foi cumprida: o produto foi
> terminado e a suíte voltou a rodar (verde em 01/12/2026).

**Etapas 4 a 9 mergeadas no `main`** (01/12/2026), na ordem 4a, 4b, 5, 6, 7,
8, 9. A suíte **não** foi rodada (instrução acima); só `check` e
`makemigrations --check`, ambos limpos. Pendências herdadas dos branches:
5 testes da etapa 7 falhando (ver quando voltar aos testes). Os worktrees em
`.claude/worktrees/agent-*` já podem ser removidos.

Banco `exyo_dev` recriado a partir das migrations atuais e `popular_demo`
rodado; servidor em <http://localhost:8003/> funcionando (painel e assinatura
conferidos a 1440px, sem erro no console).

**Feito em 01/12/2026 (sessão com o Claude, depois do merge):**

- Merge da etapa 9 concluído (`bbfbc68`); banco recriado; `popular_demo` ok.
- Varredura de telas (script Playwright que segue os links a partir do painel,
  um exemplo por padrão de URL, em 1440 e 390px; checa status HTTP, erro no
  console e rolagem horizontal). Encontrou e foi corrigido (`c2da470`):
  - **CSS quebrado pelo merge:** 5 blocos do `hamilton.css` sem `}` (sobrou
    `;,`), o que anulava tudo depois deles: tour, despesas/ganhos, documentos,
    anamnese, impressão. Saldo de chaves agora é 0.
  - **500 em recebimentos, fluxo de caixa e livro caixa:** `_abas.html` usava
    `ano|default:mes.year` (argumento de filtro inexistente derruba a tela);
    trocado por `{% firstof ano mes.year as a %}`.
  - **Topbar cortando "Configurações" a 1440px:** o item do rodapé do menu fica
    só com ícone no computador (com `title` e `aria-label`).
  - **Convites no celular espremidos:** `<li class="ocorrencia">`.
- `popular_demo` agora cria prontuário (24 registros assinados, o último do
  1º paciente em rascunho), ficha clínica, anamnese de 3 pacientes e 2
  documentos (declaração emitida + atestado em rascunho). A limpeza do
  `--recriar` desliga também o gatilho `imutavel` da tabela `documento`
  (commit `324eaa3`).
- Última varredura: **54 telas, nenhuma com 500, erro de console ou rolagem
  horizontal** em 1440 e 390px.

**Próximo passo:**
1. ✅ Telas de prontuário/ficha/anamnese/documento conferidas com o demo.
   Ajustes menores para depois: a lista do Prontuário no celular mostra só a
   coluna Paciente (falta data/estado); o demo só preenche ficha/anamnese dos
   6 primeiros casos individuais (Sérgio, de casal, aparece vazio).
2. ✅ Screenshots das 17 telas principais em `docs/screenshots/telas/`
   (`<tela>-1440.png` e `<tela>-390.png`). O script de varredura ficou em
   `docs/varrer_telas.py` (`python docs/varrer_telas.py <pasta>` com o
   servidor em 8003; imprime só as telas com 500, erro de console ou rolagem).
3. ✅ Relatório da clínica para exportar: botões PDF e DOCX em Relatórios
   (`/relatorios/exportar/<pdf|docx>/`, `painel.views.exportar_relatorio`),
   com os mesmos números da tela (ocupação, ticket médio, faltas, 12 meses),
   usando `core.exportacao`. Conferido: os dois baixam e o texto sai certo.
   Falta teste automatizado (entra no item 4).
4. ✅ Suíte: com `--parallel` os E2E derrubam a execução (erro de pickle do
   Playwright) — rodar os E2E à parte, sem `--parallel`. **Causa das falhas
   E2E:** o tour de boas-vindas (etapa 4a) abre sobre o painel e intercepta
   os cliques; o usuário das fábricas de teste precisa nascer com
   `boas_vindas_vistas_em` preenchido (ou o teste fecha o tour).
   Suíte sem E2E (`manage.py test --parallel 4 agenda assinaturas auditoria
   contas core documentos financeiro lembretes pacientes painel prontuario
   testes_integrados`): falhas em 4 grupos — (a) `contas.tests.test_quiz` +
   `assinaturas.tests.test_fluxo` (ordem/interação dos middlewares de
   assinatura e cadastro); (b) `financeiro.tests.test_caixa` (os 5 da etapa 7
   e outros); (c) `documentos.tests.test_telas` e `test_prontuario_geral`
   (erro no setUpClass); (d) `testes_integrados.test_demo`.
   - ✅ (a) resolvido: `CadastroCompletoMiddleware` passou a decidir em
     `process_view` (o `__call__` rodava antes do `process_view` da
     assinatura, e o quiz passava na frente da escolha do plano); o helper
     `criar_conta` do test_quiz começa o teste grátis; os testes de
     assinatura checam "não manda para a assinatura" em vez de painel 200.
     `contas` + `assinaturas`: 156 OK.
   - ✅ (c) resolvido: testes de documentos usavam `abordagem=` (virou
     `abordagens`/`abordagem_outra` na 4a) e `_ficha_do` (virou
     `prontuario.servicos.ficha_vigente`). `documentos`: 110 OK.
   - ✅ (b) resolvido — **era bug real**: `que_ocorrem_entre` comparava o
     vencimento com o dia 1º do mês, então despesa/ganho avulso que vence
     depois do dia 1 sumia do próprio mês. Agora compara com o último dia.
     `financeiro`: 180 OK.
   - ✅ (d) `popular_demo --recriar` dava "pending trigger events" no ALTER
     TABLE: `SET CONSTRAINTS ALL IMMEDIATE` antes. `testes_integrados`: 105 OK.
   - ✅ E2E: a Ana de `testes_e2e/base.py` nasce com `boas_vindas_vistas_em`.
     `testes_e2e`: 14 OK (rodar sem `--parallel`).
   - ✅ **Suíte verde em 01/12/2026:** 1079 testes OK (`--parallel 4`, sem
     E2E) + 14 E2E OK. Inclui `test_arquitetura`, `test_isolamento`,
     `test_auditoria`.
   Voltar aos testes: rodar a suíte inteira, corrigir (inclui os 5 da etapa 7
   e o que o merge tiver quebrado), depois E2E `testes_e2e` em celular e
   computador.
5. ✅ Worktrees e branches `worktree-agent-*` removidos (todos limpos e já
   no `main`).

**Feito depois das respostas do Paulo (01/12/2026):**
- ✅ Preço mensal editável no `/admin/` (tabela `preco_da_assinatura`, só
  superusuário altera, garantido por policy).
- ✅ Integração com o Asaas: assinar leva à fatura do Asaas; webhook ativa e
  cancela; cancelar pela tela; testes com a API dublada
  (`assinaturas/tests/test_asaas.py`). Sem chave, segue a simulação (DEBUG).
- ✅ Migrations mantidas como estão.
- ✅ Demo recriada passa pelo tour (teste em `test_demo`); conta demo é
  superusuário para alcançar o admin.
- ✅ Prontuário no celular virou lista (paciente, sessão, data e estado).
- ✅ Demo preenche ficha e anamnese também de quem está em casal/família.
- ✅ Suíte verde: 1102 testes (`--parallel 4`) + 14 E2E.
**Feito em 02/12/2026:**
- ✅ E2E das etapas 4–9 (`testes_e2e/test_fluxos_novos.py`): criar conta →
  teste grátis → quiz → assinatura; link de cadastro preenchido pelo paciente;
  emitir declaração e baixar PDF; assinar registro de sessão; anamnese;
  despesa no fluxo de caixa; lembretes por WhatsApp. 28 E2E OK.
- ✅ Teste do export do relatório (`painel/tests/test_exportar_relatorio.py`).
- ✅ Nome antigo removido: `static/css/exyo.css`, `{% load exyo %}`, UID/PRODID
  da agenda, `GOOGLE_AGENDA_NOME` padrão "Exyo"; senha demo `demo-exyo-2026`.
- ✅ Suíte: 1106 OK (`--parallel 4`) + 28 E2E OK.

**Feito em 02/12/2026 (visual interno + landing):**
- ✅ Landing pública em "/" para visitante anônimo (`painel.views.inicio`,
  `painel/templates/painel/landing.html`, `static/css/site.css`,
  `static/js/site.js`); logado continua no painel. Preço lido sob o papel
  da web (migration `assinaturas/0005`). Contato no rodapé só com
  `CONTATO_EMAIL` definido. E2E em `testes_e2e/test_landing.py`.
- ✅ Visual interno: escala de texto (mínimo 12px), transições de 180ms,
  modal/menus com fade + escala; painel com resumo do dia e próxima sessão
  (`static/js/painel.js`); financeiro com indicadores principais e
  secundários, zero sem cor; agenda com presencial (cheio) × online (vazado),
  coluna de hoje e linha da hora (`static/js/agenda.js`); pacientes com
  ações rotuladas e status só quando difere do filtro; prontuário com linha
  clicável e rascunho em destaque. Antes/depois em `docs/screenshots/visual/`.
**Testes de tela:** `pip install -r requirements-dev.txt` e
`playwright install chromium` (a versão 1.63.0 usa o Chromium 1243, que já
está no cache da máquina). Rodam junto com a suíte; para guardar as telas,
`E2E_FOTOS=docs/screenshots/e2e manage.py test testes_e2e`.

**Receita para um model novo com dono** (o teste `test_rls` e o
`test_auditoria` reprovam quem esquecer):

1. herdar de `Auditado, ModeloDoPsicologo` e declarar `class Meta(ModeloDoPsicologo.Meta)`;
2. `makemigrations`;
3. acrescentar a tabela à migration `*_rls.py` do app (`rls.operacoes(...)`);
4. se o titular do dado for outro registro, definir `auditoria_titular`.

As migrations são recriadas do zero a cada etapa enquanto não há dado real,
preservando as escritas à mão (`core/0002_papeis.py`, `*_rls.py`,
`*_imutavel*.py`, `financeiro/0002_tabela_irpf_2026.py`); depois, recriar o
banco com `createdb -O exyo_owner exyo_dev`, `migrate`, devolver o login a
`exyo_web` e rodar `popular_demo`.

Pendências do visual para a parte 2: tabelas ainda rolam na horizontal dentro
do cartão no celular (falta virar lista de cartões); telas internas
(formulários, ficha, configurações) herdaram os tokens mas não foram
conferidas uma a uma; telas que vierem do A; transição de tela, barra de
progresso e estado "trabalhando".

## Bloqueado (precisa do Paulo)
Nada bloqueia. As 4 perguntas de 01/12 foram respondidas e implementadas
(ver D-009). Para a cobrança de verdade falta só configuração:
- `ASAAS_API_KEY` (sandbox) e `ASAAS_WEBHOOK_TOKEN` no `.env`, e o webhook
  cadastrado no painel do Asaas apontando para
  `https://<domínio>/assinatura/webhook/asaas/` (precisa de URL pública).
- Preço em `/admin/` › Preço da assinatura (a demo usa R$ 99,90 de exemplo
  só no banco local).

## Feito

- **Etapa 3** — papéis `exyo_owner`/`exyo_web`/`exyo_app`, policy em todas as
  26 tabelas de domínio, `PapelDoBancoMiddleware` (`SET LOCAL ROLE` + dono por
  transação), `DATABASE_URL_MIGRACAO`, check de deploy. App `auditoria` com
  `RegistroAuditoria` imutável e mixin `Auditado` em todo model clínico e
  financeiro; aba "Acessos" na ficha do paciente. Checagem de mesmo dono em
  toda gravação. Suíte: 527 testes, OK.

- **Etapa 2** — `Caso`, `Participacao`, `CondicaoDeCobranca`, `Desfecho` e
  `ContatoDeEmergencia` em `pacientes`. Agenda e financeiro apontam para o
  caso. Sessão ganhou "paciente cancelou" / "profissional cancelou" e o campo
  `cobrada`. Telas: casais, famílias e grupos (lista, criar, editar, ficha com
  frequência do caso), encerrar e retomar atendimento, contato de emergência
  no cadastro. Inativar/reativar paciente do B virou encerrar/retomar.
  Suíte: 484 testes (422 do B adaptados + 62 novos), OK.

- **Etapa 10, parte 1** — paleta laranja com contraste AA documentado no CSS,
  tema claro, navegação na topbar (gaveta lateral no celular), ícones
  Phosphor, fontes Fraunces + Outfit, cabeçalho de página com período e ação
  principal, layout a 390px, marca "Exyo individual". Suíte: 422, OK.

- **Etapa 0** — cópia do B como está (com as mudanças locais em `financeiro/`
  e na topbar), banco `exyo_dev`, `.env` com as chaves da OpenAI do B e as da
  Meta do A, git local. Suíte: 422 testes, OK.
