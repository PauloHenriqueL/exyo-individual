# Brief comum — etapas do exyo_individual

Você implementa UMA etapa da fusão de dois sistemas Django que fazem a mesma
coisa: um ERP para o psicólogo clínico autônomo.

## Os três projetos

- **Projeto novo (onde você trabalha):** o seu diretório atual, um worktree git
  de `/home/paulo/Documentos/projetos/allos/exyo_individual`. Só mexa no seu
  worktree. Não toque no diretório principal.
- **Projeto A — doador, SÓ LEITURA:**
  `/home/paulo/Documentos/projetos/allos/projeto_hamilton/clinico-individual`
  (Django + Bootstrap "Polaris", escopo por ContextVar). Ignore
  `.claude/worktrees/`. As decisões dele são citadas como ADR-xxx em
  `demandas.md`, `documentacao.md`, `complicacoes.md`.
- **Projeto B — a base original, só leitura:**
  `/home/paulo/Documentos/projetos/allos/clinico-individual`. O projeto novo
  nasceu como cópia dele.

A regra da fusão: **a base é o B**. A funcionalidade do A entra no jeito de
fazer do B (nomes, estrutura, escopo explícito, CSS próprio). Não cole o código
do A ao lado: reescreva-o nas convenções abaixo. Traga os **testes do A** da
funcionalidade e adapte-os.

## Leia antes de escrever código

No seu worktree: `demandas.md` (seção "Receita para um model novo com dono"),
`decisoes.md`, `docs/modelo-de-dados.md` (o esquema aprovado — siga-o),
`core/models.py`, `core/rls.py`, `core/db.py`, `core/middleware.py`,
`core/escopo.py`, `auditoria/api.py`, `core/tests/test_arquitetura.py`,
`testes_integrados/test_isolamento.py`, `testes_integrados/test_rls.py`,
`testes_integrados/test_auditoria.py`. Como exemplo de estilo, o app
`pacientes/` inteiro (models, servicos, forms, views, urls, templates, tests) e
`agenda/views.py`. Para o visual: `templates/base.html`,
`templates/componentes/*.html` e `static/css/hamilton.css`.

## Convenções obrigatórias

- **pt-BR** em nomes, comentários e textos de tela. Aspas simples em Python.
- **Model com dono:** `class X(Auditado, ModeloDoPsicologo)` com
  `class Meta(ModeloDoPsicologo.Meta)` e `db_table` em snake_case no singular.
  Declare `objetos = GerenciadorComEscopo()` (ou um gerenciador próprio) e
  `todos = models.Manager()`. Se o titular do dado for outro registro (o
  paciente, o caso), defina `auditoria_titular`.
- **Escopo explícito:** em view e serviço, leia com `Model.objetos.do(psicologo)`.
  `Model.todos` só em serviço que grava (`todos.create(psicologo=...)`),
  comando e teste. Não existe ContextVar de "psicólogo atual": passe o
  psicólogo como argumento.
- **Views** são funções com `@login_required`, magras; regra de escrita mora em
  `servicos.py`. Registro de outro psicólogo responde **404**, nunca 403.
- **RLS:** toda tabela nova com dono entra numa migration escrita à mão
  `NNNN_rls.py` do app, com `rls.operacoes('tabela', ...)`. Registro que não
  pode mudar ganha gatilho com `rls.imutavel(...)` numa migration
  `NNNN_imutavel.py`. O teste `test_rls` reprova tabela com dono sem policy.
- **Auditoria:** model clínico ou financeiro é `Auditado`. Ver e exportar são
  registrados na view com `registrar(Acao.VER, obj)` / `Acao.EXPORTAR`. Model
  com dono que não é clínico nem financeiro entra em `FORA_DA_AUDITORIA`
  (`testes_integrados/test_auditoria.py`) — com motivo.
- **Rotas com `<int:...>`** precisam entrar em `cobertas` e ter teste de 404
  para dado alheio em `testes_integrados/test_isolamento.py`.
- **Arquitetura:** `core/tests/test_arquitetura.py` proíbe import na direção
  errada. Se criar app, acrescente-o a `PROIBIDO` e a `INSTALLED_APPS`. Para
  apontar contra a corrente use referência textual (`ForeignKey('app.Model')`).
  `core` não tem model concreto.
- **Migrations:** NÃO apague nem regenere as existentes. Acrescente migrations
  novas numeradas (`makemigrations`), e as de RLS/gatilho à mão.
- **Visual:** HTML na estrutura do projeto novo, **sem Bootstrap e sem
  Polaris**. Use as classes que já existem (`container`, `pagina-topo`,
  `cartao`, `cartao-cabecalho`, `cartao-corpo`, `lista`, `quem`, `botao`,
  `botao primario`, `botao-icone`, `abas`, `campo` via
  `componentes/campo.html`, `grade-2`, `grupo-secao`, `distintivo`,
  `indicadores`, `nota`, `aviso`, `estado_vazio.html`, `icone.html`). Cores só
  por variável CSS (`--primaria`, `--primaria-deep`, `--on-accent`,
  `--secundaria`, `--warn`, `--danger`, `--success`, `--muted`, `--papel`,
  `--cream-2`…): a cor principal é laranja, e texto sobre laranja é
  `--on-accent`, nunca branco. Tem de funcionar a 390px de largura (o CSS já
  tem os `@media`). Se precisar de CSS novo, acrescente um bloco pequeno e
  comentado no fim de `hamilton.css`. Ícone novo: use um dos que já existem em
  `componentes/icone.html`.
- **Código enxuto.** Proibido: reescrever o que framework/stdlib fazem; função
  que só repassa; comentário que repete o código; código comentado ou morto;
  checagem para caso impossível; `try/except` que só relança; print/log de
  depuração; lógica duplicada; funcionalidade não pedida. Comentário explica o
  **porquê** de uma decisão não óbvia, como nos arquivos existentes.
- **Dados sensíveis (LGPD):** nada de dado real em teste, seed ou log. Nomes
  fictícios. Nunca fale com serviço externo (OpenAI, Meta, Google): nos testes
  isso é sempre falso/mocado.

## Ambiente

```bash
PY=/home/paulo/Documentos/projetos/allos/exyo_individual/.venv/bin/python
# o seu .env: copie o do diretório principal e troque o NOME do banco nas duas
# URLs para um só seu (substitua SIGLA pela sigla da sua etapa)
cp /home/paulo/Documentos/projetos/allos/exyo_individual/.env .env
sed -i -E 's#^(DATABASE_URL(_MIGRACAO)?=.*/)exyo_dev$#\1exyo_dev_SIGLA#' .env
$PY manage.py check
$PY manage.py makemigrations --check --dry-run
$PY manage.py test --noinput --parallel 4        # ~4 min; cria test_exyo_dev_SIGLA
```

- Não imprima o conteúdo do `.env` (tem chaves). Ele não vai para o git.
- O banco `exyo_dev_SIGLA` não precisa existir: você só roda a suíte, que cria
  o banco de teste. Não rode `migrate` nem `runserver`, e não use `exyo_dev`.
- Outras etapas rodam em paralelo no mesmo Postgres. Se a criação do banco de
  teste falhar com "tuple concurrently updated", rode de novo.
- Não use o navegador nem o Playwright: a conferência de tela é feita depois.

## Arquivos compartilhados — mexa o mínimo

Outras etapas editam estes arquivos ao mesmo tempo; faça edições pequenas e
localizadas para o merge ser simples: `config/settings.py`, `config/urls.py`,
`core/tests/test_arquitetura.py`, `core/contexto.py`,
`testes_integrados/test_isolamento.py` (conjunto `cobertas`),
`testes_integrados/test_auditoria.py` (`FORA_DA_AUDITORIA`),
`static/css/hamilton.css` (só acrescente no fim),
`painel/management/commands/popular_demo.py`, `.env.exemplo`.

**Não edite** `demandas.md`, `decisoes.md` nem `docs/modelo-de-dados.md`.

## Entrega

1. A suíte inteira verde no seu worktree (`test --noinput --parallel 4`),
   incluindo o teste de arquitetura, e `makemigrations --check` sem pendência.
2. **Um commit** no seu worktree, com a mensagem `Etapa N: <resumo>` e a linha
   final `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`. Não faça
   push nem merge.
3. A sua resposta final, em português, com: (a) o nome do branch e o hash do
   commit; (b) o que foi entregue; (c) cada escolha entre A e B com o motivo;
   (d) o que mudou em arquivos compartilhados; (e) o comando da suíte e a
   linha `Ran N tests … OK`; (f) o que ficou de fora ou incerto, sem maquiar.
