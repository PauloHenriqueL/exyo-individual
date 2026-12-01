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
