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
| 1 | Esquema de dados unificado | — | ✅ aprovado pelo Paulo em 01/12/2026, com as cinco recomendações |
| 2 | `Caso`/`Participacao` + `Desfecho` | 7, 8 | ✅ 484 testes verdes |
| 3 | Isolamento por RLS + auditoria | 5, 6 | |
| 4 | Cadastro em passos + convite do paciente | 11, 12 | |
| 5 | Anamnese, versões do prontuário e anonimização | 4, 10 | |
| 6 | Documentos | 2 | |
| 7 | Outros ganhos e fluxo de caixa | 9 | |
| 8 | WhatsApp | 1 | |
| 9 | Assinatura | 3 | |
| 10 | Visual laranja e ganhos de experiência | 13 | 🟡 parte 1 feita (paleta, topbar, ícones, fonte, celular); faltam as telas do A e os ganhos de experiência |

## Em andamento

**Etapa 3 — isolamento por RLS + auditoria.**

**Próximo passo:** criar os papéis `exyo_owner`/`exyo_web`/`exyo_app`, o
middleware de papel do banco (`SET LOCAL ROLE` + `exyo.psicologo_id`),
`DATABASE_URL_MIGRACAO`, as policies de cada tabela e o teste que reprova
tabela sem policy; depois o app `auditoria` (`RegistroAuditoria` imutável +
mixin `Auditado`) e a checagem de mesmo dono em toda gravação.

As migrations são recriadas do zero a cada etapa enquanto não há dado real:
apagar `*/migrations/0*.py` (menos `core/0001_extensoes.py` e a migration de
dados `financeiro/0002_tabela_irpf_2026.py`), `makemigrations`, recriar o
banco `exyo_dev` e rodar `popular_demo`.

Pendências do visual para a parte 2: tabelas ainda rolam na horizontal dentro
do cartão no celular (falta virar lista de cartões); telas internas
(formulários, ficha, configurações) herdaram os tokens mas não foram
conferidas uma a uma; telas que vierem do A; transição de tela, barra de
progresso e estado "trabalhando".

## Feito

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
