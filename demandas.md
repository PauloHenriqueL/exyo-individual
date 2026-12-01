# Demandas do exyo_individual

Memória do projeto. Leia "Objetivo atual" e "Em andamento" e continue do
**Próximo passo**. Decisões com o motivo ficam em [decisoes.md](decisoes.md);
o esquema de dados, em [docs/modelo-de-dados.md](docs/modelo-de-dados.md).

## Objetivo atual

Criar o `exyo_individual` juntando dois sistemas Django que fazem a mesma
coisa (ERP do psicólogo autônomo). A base é o **B** (`../clinico-individual`);
as funcionalidades do **A** (`../projeto_hamilton/clinico-individual`) entram
nele. Os dois são só leitura. Banco novo e vazio (`exyo_dev`), com dados de
demonstração. Projeto só local: sem remote, sem push, commits direto na `main`.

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

- [ ] 1. Lembretes por WhatsApp (app `lembretes`)
- [ ] 2. Documentos clínicos (app `documentos`)
- [ ] 3. Assinatura (app `assinaturas`)
- [ ] 4. Anamnese por temas e versões do prontuário
- [x] 5. Auditoria LGPD/CFP
- [x] 6. Isolamento por RLS com os papéis owner/web/app
- [x] 7. Atendimento individual, de grupo, de casal ou de família (`Caso` e `Participacao`)
- [x] 8. Encerramento do caso (`Desfecho`) com retomada, contato de emergência e frequência por caso
- [ ] 9. Outros ganhos e fluxo de caixa
- [ ] 10. Anonimização antes da IA, limite de sínteses por mês e rodapé de IA
- [ ] 11. Link para o paciente se cadastrar sozinho
- [ ] 12. Cadastro do terapeuta em passos, boas-vindas, tour e histórico de regime PF/PJ
- [ ] 13. Demais ganhos de experiência (transição de tela, barra de progresso, "trabalhando", relatório da clínica)

Mais o visual: estrutura do B, cor principal laranja, tema claro, contraste AA.

### Pedidos do Paulo durante o trabalho (01/12/2026)

- [ ] No final, rodar os testes **tanto para o celular como para o computador**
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
| 4 | Cadastro em passos + convite do paciente | 11, 12 | |
| 5 | Anamnese, versões do prontuário e anonimização | 4, 10 | |
| 6 | Documentos | 2 | |
| 7 | Outros ganhos e fluxo de caixa | 9 | |
| 8 | WhatsApp | 1 | |
| 9 | Assinatura | 3 | |
| 10 | Visual laranja e ganhos de experiência | 13 | 🟡 parte 1 feita (paleta, topbar, ícones, fonte, celular) e transição de tela + barra de progresso; faltam as telas vindas do A (conferir depois do merge) e o relatório da clínica para exportar |

## Em andamento

> **Instrução do Paulo (01/12/2026): parar com os testes para economizar
> tokens.** Primeiro terminar e entregar o produto; só depois criar e rodar
> testes. Até lá: nada de rodar suíte; só `check` e `makemigrations --check`.

**Etapas 4 a 9 em paralelo** (iniciadas em 01/12/2026), cada uma num worktree
git próprio, a partir do commit "Campos compartilhados". O brief comum está em
`docs/brief-das-etapas.md`. Nenhuma está no `main` ainda.

| Etapa | O que é | Situação |
|---|---|---|
| 4a | Cadastro do terapeuta: criar conta, quiz em passos, `CadastroCompletoMiddleware`, boas-vindas e tour, histórico de regime | ✅ branch worktree-agent-a6e2e9ad842a97a67 (0817db2), falta merge |
| 4b | Convite de cadastro do paciente (`/cadastro/<token>/`) e campos novos do paciente | ✅ branch worktree-agent-a1ad6b2b3b3f55b51 (45c11ad), falta merge |
| 5 | Anamnese, versões do prontuário, ficha clínica que só acrescenta, anonimização, teto e rodapé de IA | ✅ branch worktree-agent-a5914be9566ec795e (1b238c8), falta merge |
| 6 | Documentos clínicos, prontuário geral CFP e arquivos do paciente | ✅ branch worktree-agent-ab3d2494be54edb02 (0347b5e), falta merge; depois: _ficha_do → ficha_vigente; incluir lembretes/assinaturas no bloco de documentos do test_arquitetura |
| 7 | Despesa com baixa, outros ganhos e fluxo de caixa | ✅ branch worktree-agent-a17298d276192d99e (8266b2c), falta merge; 5 testes falhando a ver depois |
| 8 | Lembretes por WhatsApp | ✅ pronto no branch worktree-agent-aa70dface13ebaa62 (4929028), falta merge |
| 9 | Assinatura | 🔄 em worktree |

**Próximo passo (quando os worktrees terminarem):** para cada branch, nesta
ordem — 4a, 4b, 5, 6, 7, 8, 9 —: `git merge`, resolver conflitos nos arquivos
compartilhados (`settings.py`, `urls.py`, `test_arquitetura.py`,
`test_isolamento.py`, `test_auditoria.py`, `hamilton.css`, `popular_demo.py`),
rodar a suíte, marcar a etapa aqui e anotar as decisões em `decisoes.md`.
Depois: regenerar as migrations do zero, recriar o banco, conferir as telas no
navegador (1440px e 390px), etapa 10 parte 2 (visual das telas novas,
transição de tela, barra de progresso, relatório da clínica) e os testes E2E
em celular e computador.

Se a sessão cair no meio: `git worktree list` e `git branch -a` mostram os
branches das etapas; o que já estiver commitado neles pode ser aproveitado.
Os sete agentes pararam uma vez no limite de uso e foram retomados nos mesmos
worktrees (`.claude/worktrees/agent-*`); trabalho não commitado fica lá.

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
