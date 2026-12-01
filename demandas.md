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
- [ ] 5. Auditoria LGPD/CFP
- [ ] 6. Isolamento por RLS com os papéis owner/web/app
- [ ] 7. Atendimento individual, de grupo, de casal ou de família (`Caso` e `Participacao`)
- [ ] 8. Encerramento do caso (`Desfecho`) com retomada, contato de emergência e frequência por caso
- [ ] 9. Outros ganhos e fluxo de caixa
- [ ] 10. Anonimização antes da IA, limite de sínteses por mês e rodapé de IA
- [ ] 11. Link para o paciente se cadastrar sozinho
- [ ] 12. Cadastro do terapeuta em passos, boas-vindas, tour e histórico de regime PF/PJ
- [ ] 13. Demais ganhos de experiência (transição de tela, barra de progresso, "trabalhando", relatório da clínica)

Mais o visual: estrutura do B, cor principal laranja, tema claro, contraste AA.

### Pedidos do Paulo durante o trabalho (01/12/2026)

- [ ] No final, rodar os testes **tanto para o celular como para o computador**
      (E2E Playwright nas duas larguras, 390px e 1440px).
- [x] Mudar a disposição dos elementos para não parecer cópia: navegação na
      **topbar no computador** (no celular pode ser sidebar), outra disposição
      dos botões e outros ícones.
- [x] Corrigir a diagramação do botão "Abrir" no celular.
- [x] Fonte mais estilizada.

## Etapas

| # | Etapa | Entregas | Situação |
|---|---|---|---|
| 0 | Copiar o B, rodar e passar nos testes na pasta nova | — | ✅ 422 testes verdes |
| 1 | Esquema de dados unificado | — | ⏸️ aguardando aprovação do Paulo |
| 2 | `Caso`/`Participacao` + `Desfecho` | 7, 8 | |
| 3 | Isolamento por RLS + auditoria | 5, 6 | |
| 4 | Cadastro em passos + convite do paciente | 11, 12 | |
| 5 | Anamnese, versões do prontuário e anonimização | 4, 10 | |
| 6 | Documentos | 2 | |
| 7 | Outros ganhos e fluxo de caixa | 9 | |
| 8 | WhatsApp | 1 | |
| 9 | Assinatura | 3 | |
| 10 | Visual laranja e ganhos de experiência | 13 | 🟡 parte 1 feita (paleta, topbar, ícones, fonte, celular); faltam as telas do A e os ganhos de experiência |

## Em andamento

**Etapa 1 — esquema de dados.** `docs/modelo-de-dados.md` está escrito como
proposta. Falta o Paulo aprovar e responder os cinco pontos da seção 7 do
documento (grupo, situações da sessão, despesa com baixa, correção de
prontuário, quinzenal).

**Próximo passo:** com a aprovação, começar a etapa 2 — criar `Caso`,
`Participacao`, `CondicaoDeCobranca` e `Desfecho` em `pacientes`, trocar o FK
`paciente` por `caso` em `Recorrencia`, `Sessao`, `ContaAReceber`,
`Recebimento` e `DocumentoFiscal`, recriar as migrations do zero e adaptar os
testes do B.

**Enquanto a aprovação não vem**, foi adiantada a parte do visual que não
depende do esquema (etapa 10, parte 1). Screenshots em `docs/screenshots/`.

Pendências do visual para a parte 2: tabelas ainda rolam na horizontal dentro
do cartão no celular (falta virar lista de cartões); telas internas
(formulários, ficha, configurações) herdaram os tokens mas não foram
conferidas uma a uma; telas que vierem do A; transição de tela, barra de
progresso e estado "trabalhando".

## Feito

- **Etapa 10, parte 1** — paleta laranja com contraste AA documentado no CSS,
  tema claro, navegação na topbar (gaveta lateral no celular), ícones
  Phosphor, fontes Fraunces + Outfit, cabeçalho de página com período e ação
  principal, layout a 390px, marca "Exyo individual". Suíte: 422, OK.

- **Etapa 0** — cópia do B como está (com as mudanças locais em `financeiro/`
  e na topbar), banco `exyo_dev`, `.env` com as chaves da OpenAI do B e as da
  Meta do A, git local. Suíte: 422 testes, OK.
