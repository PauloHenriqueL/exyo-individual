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

## D-003 — Esquema de dados (proposta, aguardando aprovação)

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
