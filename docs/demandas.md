# Demandas — Hamilton individual

Backlog vivo em formato de User Story. Cada story tem critérios de aceite
verificáveis: se não dá para provar que passou, não é critério.

**Só entra aqui o que ainda não foi feito.** As 55 stories concluídas, com
seus critérios e o motivo de cada decisão, estão em `entregue.md`.

Este documento **consome** as decisões registradas em `historico.md` (o que já
foi fechado) e as perguntas de `perguntas.md` (o que ainda está aberto). Se
houver divergência, esses dois mandam — e este arquivo precisa ser corrigido.

> **Aviso:** a seção 6 do `prompt-planejamento.md` (modelo de dados) está
> desatualizada. As decisões P10, P11, P18 e P20 mudaram o desenho. O modelo
> válido é o desta página.

## Como ler

- **Estado:** `a fazer` (nada impede começar) · `fora do escopo atual`
  (travada por decisão de negócio ou por terceiro — o motivo está na story).
- Story travada **não entra em sprint**, e a diferença importa: ela não está
  esperando tempo, está esperando alguém. Leia o motivo antes de puxar.
- Story concluída **sai daqui** e vai para `entregue.md`. Este arquivo guarda
  só o que falta.

## Definição de pronto

1. Os critérios de aceite passam, verificados na aplicação rodando.
2. Há teste automatizado da regra de negócio (Django test runner, **não**
   pytest — convenção da casa).
3. Nenhuma query dentro de laço no template (`assertNumQueries`).
4. O dado só é acessível pelo psicólogo dono, coberto pelo teste de guarda
   (`FUND-05`).
5. Escrita com regra de negócio passou por serviço, nunca pela view.
6. Textos visíveis em português; código segue as convenções abaixo.

---

## Arquitetura — já decidida

Vem do `historico.md`. Não reabrir sem abrir uma pergunta nova em
`perguntas.md` dizendo qual decisão está sendo revista e por quê.

### Apps e direção de dependência (P2)

```
contas  ←  pacientes  ←  agenda  ←  financeiro  ←  relacionamento  ←  painel
                    core (sem models: utilidades, templatetags, context processor)
```

| App | Responsabilidade |
|---|---|
| `core` | Utilidades, filtros de template, context processor, base abstrata de model e mixins. **Sem models de domínio.** |
| `contas` | `Psicologo` (é o tenant e o usuário), horário de atendimento, preferências do consultório |
| `pacientes` | Cadastro, ficha, grupo, responsável legal, endereço, contato de emergência |
| `financeiro` | `ContaAReceber`, `Recebimento`, `Despesa`, `CategoriaDespesa` e a regra de faturamento |
| `agenda` | `Sessao`, `Recorrencia`, `Bloqueio` |
| `painel` | Apresentação e composição: a tela de abertura e o que precisa enxergar todos os domínios, como o comando de seed (P23). Importa todos; ninguém importa ele |

**Como o ciclo é evitado:** `ContaAReceber` **não** aponta para `Sessao`. É
`Sessao.conta` que aponta para a conta, por referência textual
(`'financeiro.ContaAReceber'`), **sem `import`**. A regra de faturamento mora em
`financeiro/servicos.py`, que é quem pode importar `agenda`.

Em uma linha: **`financeiro` importa `agenda`; `agenda` nunca importa
`financeiro`.** É isso que `core/tests/test_arquitetura.py` verifica, lendo o AST
de todo arquivo `.py`.

Não existe app `assinaturas` nem `integracoes`. App vazio criado "para depois" é
o scaffolding especulativo que o briefing proíbe — eles nascem quando a feature
nascer. O `painel` é exceção justificada: ele é necessário **agora**, porque
alguém precisa compor a tela de abertura sem que `core` importe domínio.

> **Acrescentado em 21/09/2026 (P39):** entra o app **`relacionamento`**, entre
> `financeiro` e `painel` — captação e régua de mensagens. Ele nasce com a
> feature, como a P2 exige, e não viola a regra acima: o cliente de WhatsApp é
> `relacionamento/whatsapp.py`, no padrão do `agenda/google.py`, e **não** um
> app `integracoes`. Ver a seção "Relacionamento — captação e régua de
> mensagens".

### Convenções

| Item | Regra | Origem |
|---|---|---|
| Projeto | **Django novo, do zero.** O protótipo deste repositório é referência visual, não base de código | P3 |
| Leitura | Manager e queryset: `Paciente.objetos.ativos().buscar(termo)` | P3 |
| Escrita com regra | Serviço por app: `registrar_recebimento`, `pontuar_frequencia` | P3 |
| Usuário | `Psicologo(AbstractUser)`, `email` como `USERNAME_FIELD` | P4 |
| Login | Próprio, e-mail e senha. Google é integração, nunca autenticação | P4 |
| Tenant | Base abstrata com FK `psicologo`; manager exige escopo `.do(psicologo)` | P5 |
| Assíncrono | Render Cron Job chamando *management command*. Sem fila no release 1 | P6 |
| Banco | Neon `-pooler`, `CONN_MAX_AGE = 0`, `CONN_HEALTH_CHECKS = True`, `DISABLE_SERVER_SIDE_CURSORS = True` | P8 |
| Estáticos | WhiteNoise com `CompressedManifestStaticFilesStorage` | P9 |
| Dinheiro | `DecimalField(max_digits=10, decimal_places=2)`. Nunca `float`, nunca `int` | §4 |
| PK | `BigAutoField` | §4 |
| `db_table` | Explícito, em português | §4 |
| `verbose_name` | Em português, em todo campo | §4 |
| Exclusão | Ninguém apaga. `PROTECT` onde há dinheiro; `CASCADE` só em acessório | P21 |
| Fuso | `USE_TZ = True`, UTC no banco, `America/Sao_Paulo` no projeto | P22 |
| Migrations | Versionadas no git, sem exceção | §4 |
| Testes | Django test runner | §4 |

> O `../hamilton-api/` git-ignora migrations e não tem worker. **Não repetir
> nenhuma das duas coisas** — a meta declarada é que este projeto seja melhor
> que aquele.

---

## Modelo de dados consolidado

Reflete P10, P11, P17, P18, P19, P20 e P21. `PlanoFinanceiro` e
`PerfilProfissional` **não existem** como tabelas: viraram colunas.

O que veio **depois do piloto** está na seção "Acrescentado depois do piloto",
no fim desta parte. Em caso de dúvida, o código manda: `manage.py showmigrations`
e os próprios models são a verdade — este resumo serve para orientar, não para
substituir.

### `contas`

```
Psicologo(AbstractUser)   email(USERNAME_FIELD), nome_completo, crp_numero,
                          crp_regiao, cpf, telefone, foto, timezone, criado_em
                          # colunas do consultório (P11, P17):
                          valor_sessao_padrao, duracao_sessao_padrao(50),
                          cobrar_falta(default True)
HorarioAtendimento        psicologo(FK), dia_semana, inicio, fim
                          # duas linhas no mesmo dia = manhã e tarde;
                          # o almoço é o buraco entre elas (P20)
```

### `pacientes`

```
Paciente          psicologo(FK), nome_completo, nome_social, usa_nome_social,
                  cpf, rg, data_nascimento, genero, email, celular, telefone,
                  modalidade, status(ativo|inativo|espera), grupo(FK),
                  observacoes, cor_avatar, data_cadastro, criado_em, atualizado_em
                  # cobrança do paciente (P11, P19):
                  modelo_cobranca(por_sessao|mensalidade|pacote), valor_sessao(nullable),
                  # `pacote` existe no enum mas sem tela no R1; `convenio` saiu (P19, N3)
                  dia_vencimento
ResponsavelLegal  paciente(FK), nome, cpf, parentesco, telefone, email
Endereco          paciente(FK), cep, logradouro, numero, complemento, bairro,
                  cidade, uf
ContatoEmergencia paciente(FK), nome, telefone, parentesco
Grupo             psicologo(FK), nome
```

### `agenda`

```
Sessao        psicologo(FK), paciente(FK PROTECT), inicio, duracao_min,
              modalidade, status(agendada|realizada|falta|cancelada|remarcada),
              valor,  # congelado na criação (P11)
              recorrencia(FK, null), gerada_por_recorrencia(bool),
              editada_manualmente(bool),  # a edição manual vence o gerador (P12)
              conta(FK 'financeiro.ContaAReceber', null, PROTECT),
              criado_em
              # `pago` é property derivada de conta.quitada, nunca coluna (P10)
Recorrencia   psicologo, paciente, dia_semana, hora, duracao_min,
              frequencia(semanal|quinzenal), data_inicio, data_fim(null), ativa
Bloqueio      psicologo(FK), titulo, inicio, fim, dia_todo,
              tipo(almoco|ferias|supervisao|reserva)
```

### `financeiro`

```
ContaAReceber     psicologo(FK), paciente(FK PROTECT), competencia,
                  origem(sessao|mensalidade), valor, vencimento,
                  situacao(aberta|quitada|isenta|cancelada),
                  valor_pago,  # desnormalizado; UM único escritor (P3)
                  criado_em
                  # nasce quando a sessão é pontuada, não no agendamento (P18)
Recebimento       psicologo(FK), paciente(FK PROTECT), valor, data,
                  forma(pix|dinheiro|transferencia|cartao|outro),
                  observacao, estornado_em(null), criado_em
RecebimentoConta  recebimento(FK), conta(FK), valor_aplicado
                  # N:N: um Pix pode quitar várias contas
Despesa           psicologo(FK), data, categoria(FK), descricao, valor,
                  comprovante, recorrente
CategoriaDespesa  psicologo(FK), nome, dedutivel
```

**A regra que amarra tudo:** pontuar a frequência de uma sessão dispara
`gerar_conta_da_sessao`. `presente` gera conta; `falta` gera conta se
`cobrar_falta` estiver ligado; `cancelada` não gera. Perdão pontual é
`situacao=isenta`. Nada disso mora na view.

---


### Acrescentado depois do piloto

```
# contas — natureza fiscal da conta (P24, P37)
PerfilFiscal          psicologo(FK), regime(PF|PJ),
                      vigencia_inicio, vigencia_fim(null = ainda vale)
                      # Registro TEMPORAL, não flag: virar PJ no meio do ano
                      # não pode reescrever o Carnê-Leão do semestre anterior
                      # (complicacoes.md F8). Upgrade encerra um e abre outro.
                      # dados de emissão, só usados no regime PJ (PJ-01):
                      cnpj, razao_social, inscricao_municipal, municipio, uf,
                      codigo_servico, aliquota_iss, regime_tributario,
                      habilitado_em(null)  # estado conquistado, não campo
                      # deduções do carnê-leão, regime PF (PF-03):
                      dependentes, inss_mensal, pensao_mensal

Psicologo             + formato_titulo_evento  # P36, padrão discreto
                      + google_calendar_id     # P31/P33, um por psicólogo

# agenda — espelho no Google (GCAL-03)
Sessao                + google_event_id, google_pendente, ics_sequencia
                      # Uma coluna basta, e não uma tabela `VinculoGoogle`:
                      # ela existia para defender do loop de eco (G2), e com a
                      # P31 só nós escrevemos. `ics_sequencia` é exigência do
                      # RFC 5545 — sem ela, remarcar não atualiza a agenda do
                      # paciente.

# financeiro — NFS-e da conta PJ (PJ-02)
DocumentoFiscal       psicologo(FK), paciente(FK PROTECT),
                      perfil_fiscal(FK PROTECT),  # o da COMPETÊNCIA, não o de hoje
                      competencia, valor, discriminacao,
                      situacao(rascunho|enfileirado|processando|autorizada|
                               rejeitada|cancelada|substituida),
                      referencia(unique),  # NOSSA, mandada ao fornecedor
                      id_externo, numero, tentativas, ultimo_erro,
                      payload_enviado, xml, pdf
                      # UniqueConstraint(psicologo, paciente, competencia):
                      # o banco recusa a segunda nota mesmo com duas abas (P28)

# financeiro — tabela do IRPF (PF-01). Os ÚNICOS models sem dono:
# a tabela é nacional, igual para todo mundo.
TabelaIRPF            ano(unique), deducao_por_dependente, fonte,
                      redutor_ativo(default False), redutor_isencao_ate,
                      redutor_teto, redutor_constante, redutor_coeficiente
FaixaIRPF             tabela(FK), limite(null = última faixa), aliquota,
                      parcela_deduzir
                      # Dado e não constante: as alíquotas mudam por
                      # ano-calendário, e constante quebra na virada do ano em
                      # silêncio — o erro aparece no bolso do cliente (C5)
```

**A apuração do carnê-leão não tem model.** Ela é derivada em
`financeiro/servicos_irpf.py`, mês a mês desde janeiro, porque o excedente do
livro caixa transporta de um mês para o seguinte. Persistir a apuração criaria
número que envelhece; derivar garante que ela nunca minta.

---

## Situação em 08/09/2026

O piloto está entregue e o escopo cresceu depois dele: Google Agenda por
calendário compartilhado, e-mail com `.ics` ao paciente, NFS-e da conta PJ e
livro caixa com previsão do carnê-leão. **356 testes**, CI verde.

Restam seis stories, e a distinção entre elas importa:

| | Stories | O que significa |
|---|---|---|
| **A fazer** | — | Nada liberado no momento |
| **Travado** | PF-04, NOT-04, ASS-01 a ASS-04 | Bloqueado por decisão de negócio ou por terceiro, **não** por código |

> **Atualização de 21/09/2026.** Entraram duas trilhas novas, e **nada das duas
> está implementado**: `relacionamento` (captação e régua de WhatsApp, REL-01 a
> REL-09) e `prontuario` (PRO-01 a PRO-07). Delas, **quatro stories podem
> começar hoje** — REL-01, REL-02, REL-08 e REL-09 — porque não dependem da
> Meta nem de decisão pendente. Todo o resto espera a WABA da Allos (F-n), a aprovação dos
> templates (F-o) ou a resposta da PRO-01.

Escrever qualquer uma das travadas hoje seria adivinhar, e nos dois casos o
custo de errar é dinheiro do cliente ou retrabalho garantido — o detalhe está
na própria story.

### O que não é código, e é seu

Nenhum destes sai daqui de dentro. Os quatro primeiros deixam funcionalidade
já escrita parada, o que é o pior tipo de pendência: custa nada e não rende
nada até alguém agir.

| Item | Destrava |
|---|---|
| Criar o banco no Neon e apontar `DATABASE_URL` para o endpoint `-pooler` | subir para produção |
| Criar o serviço e os **sete** crons no Render a partir do `render.yaml` | recorrência, mensalidade, Google, fiscal, e-mail mensal |
| Configurar SMTP, com **SPF, DKIM e DMARC** (F-g) | recuperação de senha e o e-mail ao paciente — sem isso vai para spam |
| Criar `agenda@allos.com.br` no Workspace e gerar o `refresh_token` | Google Agenda inteiro (GCAL-01..05) |
| Token de homologação do fornecedor fiscal (F-j) | emissão de NFS-e (PJ-02) |
| Abrir o `.ics` em Google, Apple e Outlook | confirma o CAL-02 — o formato tem teste, o comportamento dos clientes não |
| Perguntar ao contador se o redutor da Lei 15.270/2025 vale para o carnê-leão (F-k) | hoje a previsão mostra imposto que talvez não exista |
| Definir preço e ciclo dos planos (N4) | a trilha ASS-01..04 inteira |
| Criar as contas dos psicólogos com `manage.py criar_psicologo` | o piloto começar |

---

## Livro caixa e previsão de imposto (conta PF)

> Atende o item do briefing original que faltava: **previsão de impostos**. É a
> única função fiscal que serve ao psicólogo **PF** — a maioria da base e o
> tier gratuito — e a única que não depende de terceiro: sem API, sem
> fornecedor, sem outro time. Ver `complicacoes.md` C10, que apontou justamente
> esta metade do fiscal como a de baixo risco e alto valor.

### PF-04 · Exportação para o Carnê-Leão Web
**Estado:** fora do escopo atual

> O CSV está pesquisado em `complicacoes.md` C3 (separador, limite de 1.000
> linhas, código de ocupação 255, rendimento R01.001.001). **Trava no C4:**
> recibos do Receita Saúde já entram sozinhos no Carnê-Leão Web, e exportar os
> mesmos recebimentos lançaria a receita duas vezes — o cliente pagaria imposto
> a mais ou cairia em malha. Antes de construir, é preciso confirmar o
> comportamento numa conta de teste.
>
> A previsão (PF-01..03) não sofre desse risco: ela **estima**, não escritura.

---

---

## Notificações

> Nasce de um defeito encontrado na topbar: o sino tinha o contador **`05`
> fixo no template** e o `aria-label` dizia "5 não lidas". Todo psicólogo via
> cinco notificações que não existiam, e clicar não abria nada. O número e o
> botão de vídeo já foram removidos; esta trilha é o que põe o sino para
> funcionar de verdade.

### NOT-04 · Aviso por e-mail do que não pode esperar
**Estado:** fora do escopo atual

> Sino só é visto por quem abre o sistema. Prazo de DARF e nota rejeitada têm
> data, e quem não entrar naquela semana perde. Depende de decidir **quais**
> sinais valem e-mail — mandar todos vira ruído e o psicólogo cria filtro.
>
> A infraestrutura de envio já existe (CAL-03), mas o G18 continua valendo: a
> reputação do domínio remetente é compartilhada por toda a base.

---

---

## Assinatura via Asaas

### ASS-01 · Cobrar a assinatura via Asaas
**Estado:** fora do escopo atual

> Falta preço, ciclo e existência de trial. Sem isso não dá para criar a
> assinatura no Asaas nem definir os estados de `Assinatura`.

Critérios de aceite (quando destravar):
- [ ] Cliente e assinatura criados no Asaas ao ativar a conta
- [ ] `asaas_customer_id` e `asaas_subscription_id` gravados
- [ ] Falha na chamada não deixa o usuário em estado inconsistente
- [ ] Testado contra o sandbox, nunca contra produção

---

---

### ASS-02 · Webhook do Asaas
**Estado:** fora do escopo atual

Critérios de aceite:
- [ ] Assinatura da requisição validada; o resto é rejeitado
- [ ] Evento repetido não é processado duas vezes (`id_externo` único)
- [ ] Payload cru gravado mesmo quando o processamento falha
- [ ] Status da assinatura muda conforme o evento

---

---

### ASS-03 · Comportamento na inadimplência
**Estado:** fora do escopo atual

> Bloqueia, somente-leitura ou carência de quantos dias? Trava também parte de
> ASS-02, que precisa saber o que fazer ao receber o evento de atraso.

---

---

### ASS-04 · Feature gating
**Estado:** fora do escopo atual

> P7 decidiu **um plano só**, liberando tudo, no primeiro momento. Os models
> `Plano` / `Funcionalidade` **não** entram agora. Quando um segundo plano
> existir, a checagem mora numa função só — `psicologo.pode('chave')` — exposta
> em decorator de view, template tag e serviço. `if plano == 'Y'` espalhado é o
> que transforma mudança comercial em refactor.
>
> **Emenda (P24):** a conta PJ e o módulo de NFS-e serão o primeiro uso real
> dessa função. A regra continua valendo: `psicologo.pode('nfse')` nasce agora
> respondendo pela **natureza da conta**; quando houver assinatura, a mesma
> função passa a consultar o plano. A função nasce antes da tabela.

---

---

## Relacionamento — captação e régua de mensagens

> Módulo novo, decidido na entrevista de 17–21/09/2026. Cobre duas metades que
> o sistema não tem hoje: **captação** (quem ainda não é paciente e pode nunca
> ser) e **régua de mensagens** (o sistema avisa, por WhatsApp, o paciente e o
> terapeuta). A caixa de entrada de conversas ficou **fora do escopo** de
> propósito: guardar diálogo de paciente de psicoterapia no nosso banco é um
> custo de sigilo que nenhuma das duas metades precisa pagar.
>
> **Nada desta seção está implementado.** O que existe é o que ela reusa — ver
> "O que já existe e é reusado", abaixo.

### Decisões tomadas, e o que elas fecharam

| # | Decisão | Consequência |
|---|---|---|
| D1 | **Escopo: captação + régua.** Sem caixa de entrada de conversas. | Nenhum conteúdo de conversa é gravado. O que se grava da resposta do paciente é **intenção**, nunca texto. |
| D2 | **Canal: API oficial da Meta (Cloud API), com número único da Allos** sob o nome **Hamilton**. | Descartada a Evolution API em modo QR. O CNPJ exigido é o da Allos, uma vez, e não o de cada psicólogo. Risco de banimento não recai sobre o número de trabalho do cliente. O psicólogo avisa o paciente que o Hamilton manda — a legitimidade do remetente vem daí. |
| D3 | **Mensagem de saída é template pré-aprovado**, nunca texto gerado. | Mensagem iniciada pela empresa só sai como template. LLM redigindo o lembrete é rejeitado pela API — e erraria o horário. |
| D4 | **Botões de resposta rápida** no template: `Confirmar` · `Preciso remarcar` · `Parar lembretes`. | O toque devolve payload determinístico no webhook. A maioria das respostas não precisa de interpretação nenhuma. |
| D5 | **IA é classificadora, não interlocutora**, e só como plano B de D4. | Ela escolhe **uma** entre quatro intenções (`confirmou`, `quer remarcar`, `quer parar`, `outra coisa`). Cada intenção dispara **frase fixa escrita por nós**. A IA nunca redige texto para o paciente, nunca acolhe, nunca comenta o que a pessoa disse. Ver a justificativa do CFP na seção de riscos. |
| D6 | **Opt-in explícito por paciente, padrão desligado.** | Exigência da política da Meta (opt-in nomeia a empresa) e da LGPD. **Sem trilha de auditoria** — decisão consciente do dono: existe o campo, não existem `data`/`quem marcou`/`texto lido`. O risco fica registrado em "Riscos aceitos". |
| D7 | **Interessado é model próprio**, não `status` novo em `Paciente`. | `'espera'` já significa *paciente real aguardando encaixe*. E seis consultas em produção assumem "toda linha de `paciente` é gente que a clínica atende" — cada uma esquecida poria um interessado no dropdown de agendar sessão. |
| D8 | **Captação é lista com datas, não funil com kanban.** | A **N9** manda não desenhar para o psicólogo de 40 pacientes: ~5 recorrentes significa **menos de um interessado por mês**. Kanban para isso é cerimônia que ninguém faz, e tela que mente é pior que tela que falta. |
| D9 | **Um app só: `relacionamento`**, entre `financeiro` e `painel`. | Nome em português como todo o resto da casa. O cliente de WhatsApp é `relacionamento/whatsapp.py`, no padrão de `agenda/google.py` — **sem** app `integracoes`, que a P2 proíbe pelo nome. |
| D10 | **Webhook processa na própria requisição.** A P6 continua intacta. | 250 pacientes × 4 lembretes = 1.000 mensagens/mês; a 10% de resposta são ~3 respostas por dia. Fila para isso é o foguete que a P6 recusou. Cron não serve: cada cron do `render.yaml` roda `./build.sh`, então "de minuto em minuto" é inviável, e "Confirmado!" 40 minutos depois é pior que nada. |
| D11 | **`confirmacao` é campo separado, não sexto `status` de `Sessao`.** | Confirmação é *o que o paciente disse antes*; status é *o que aconteceu depois*. Empilhar destrói informação e causa bug de dinheiro — ver "O bug que D11 evita". |
| D12 | **Régua liberada para todos; a capacidade é consultada desde o primeiro dia.** | `psicologo.pode('lembrete_whatsapp')` nasce respondendo sempre `True`. Cotizar lembrete é hostil: pune o paciente, que não escolheu nada, e uma mensagem de R$ 0,034 negada custa uma sessão inteira ao psicólogo. |

### O bug que D11 evita

`status='agendada'` é usado em quatro lugares querendo dizer *"ainda não
pontuada"*: `painel/notificacoes.py:79`, `painel/views.py:112` e `:122`, e
`agenda/servicos.py:321`.

Com `'confirmada'` como sexto status, isto aconteceria: o paciente toca
**Confirmar**, a sessão sai de `agendada`, a sessão acontece, o psicólogo
esquece de pontuar, **e o sino nunca avisa** — porque ele só olha
`status='agendada'`. Sem pontuar, `financeiro/servicos.py:55` não fatura.

Resultado: **o paciente que confirmou é justamente o que o psicólogo deixa de
cobrar**, sem erro em lugar nenhum. Campo separado custa zero linha alterada.

### Custo, e um prazo

| Item | Valor |
|---|---|
| Template de **utilidade** (lembrete, aviso de vencimento) | R$ 0,034 |
| Template de **marketing** (prospecção) | R$ 0,3125 |
| **Resposta da empresa** dentro da janela de 24h | grátis **até 30/09/2026** |
| Idem, **a partir de 01/10/2026** | **R$ 0,035**, igual para humano ou IA |

Base inteira: 250 pacientes × 4 sessões/mês × 2 destinatários ≈ 2.000
mensagens = **~R$ 68/mês**, ou R$ 1,36 por psicólogo. O risco deste módulo
**não é dinheiro, é política de plataforma**.

### Riscos aceitos

- **Sem trilha de consentimento (D6).** No dia em que um paciente reclamar, não
  há prova de que ele autorizou — só um booleano. Duas colunas resolveriam.
  Registrado como escolha do dono, não como esquecimento.
- **Número compartilhado.** Denúncia de spam derruba a qualidade do número da
  Allos **para os 50 terapeutas ao mesmo tempo**. É o **G18** outra vez (a
  reputação do remetente é da base toda), com um ativo que não se troca rápido.
  É o que torna D3, D4 e D6 obrigatórios e não preferências.
- **Posicionamento do CFP sobre IA.** O conselho que regula os 50 clientes
  publicou em dez/2025 cartilhas e posicionamento alertando contra *chatbots
  que oferecem serviços terapêuticos automatizados sem mediação humana
  qualificada*, porque *não realizam avaliação clínica, não assumem
  responsabilidade ética e podem agravar quadros*. É a razão de D5: numa base
  de 250 pacientes em psicoterapia recebendo lembrete toda semana, resposta de
  crise **vai** chegar, e não pode chegar numa IA improvisando com o nome da
  Allos assinado embaixo.

### Modelo de dados

```
# relacionamento — captação (REL-08)
Interessado           psicologo(FK), nome, telefone, email(blank),
                      origem(indicacao|instagram|google|convenio|outro),
                      situacao(novo|em_conversa|virou_paciente|perdido),
                      observacao, motivo_perda(blank),
                      criado_em, respondido_em(null), fechado_em(null),
                      paciente(FK PROTECT, null)  # preenchido na conversão
                      # NÃO é apagado ao converter (P21): sem ele se perde a
                      # única coisa que a captação existe para medir — de onde
                      # vem quem fecha.

# relacionamento — régua (REL-04..06)
MensagemEnviada       psicologo(FK), paciente(FK PROTECT, null),
                      sessao(FK PROTECT, null), template, destino,
                      id_externo(unique),  # idempotência, como a ASS-02 exige
                      situacao(enfileirada|enviada|entregue|lida|falhou),
                      erro(blank), criada_em, enviada_em(null)

RespostaRecebida      psicologo(FK), mensagem(FK, null),
                      id_externo(unique),  # a Meta reenvia o webhook
                      intencao(confirmou|quer_remarcar|quer_parar|outra),
                      veio_de_botao(bool), recebida_em
                      # O TEXTO NÃO É GRAVADO (D1). Só a intenção. É isso que
                      # mantém conteúdo de conversa de paciente fora do banco.

# pacientes — opt-in (REL-02)
Paciente              + recebe_lembrete_whatsapp(default False)
                      # Reusa `celular`, que já existe. Coluna e não tabela,
                      # mesma lógica da P11.

# agenda — confirmação (REL-05)
Sessao                + confirmacao(null|confirmada|remarcacao_pedida)
                      + confirmado_em(null)
                      # Campo, NÃO sexto status — ver "O bug que D11 evita".

# contas — capacidade (D12)
CAPACIDADES           + 'lembrete_whatsapp'
                      # Consultada de verdade pelo caminho de envio; hoje
                      # responde sempre True. Não é scaffolding: a regra do
                      # CAPACIDADES é "só entra o que alguma feature consulta".
```

### O que já existe e é reusado

Nada aqui precisa ser escrito de novo — e é por isso que este módulo é menor
do que parece.

| Já existe | Serve para |
|---|---|
| `painel/notificacoes.py` — avisos **derivados do estado**, dispensa com assinatura | REL-07 e REL-09 entram como funções novas ali, sem máquina nova |
| `agenda/emails.py::destinatarios_do_paciente` — menor de idade fala pelo responsável legal | REL-03 e REL-04: a mesma regra vale no WhatsApp, e é fácil esquecer |
| `agenda/google.py` e `financeiro/fiscal/` — integração com env de liga/desliga e cliente falso em teste | `relacionamento/whatsapp.py` copia o padrão |
| `Psicologo.pode()` / `consumir()` — portão de capacidade | D12, sem tabela de plano |
| `formato_titulo_evento` (P36) — o precedente de discrição no texto | REL-03: o raciocínio de "não revelar quem é atendido" já está decidido |
| ASS-02 — *"evento repetido não é processado duas vezes (`id_externo` único)"* | REL-06: mesma solução, outro model |
| GCAL-05 — lote com throttle e backoff em 429 | REL-04: a Meta também tem limite de taxa |
| `render.yaml` com sete crons | REL-04 é o oitavo |

---

---

### REL-01 · App `relacionamento` e o adaptador de WhatsApp
**Estado:** a fazer

> Nasce com a feature, não antes dela (P2). Entra na fila como
> `contas ← pacientes ← agenda ← financeiro ← relacionamento ← painel`.

Critérios de aceite:
- [ ] `core/tests/test_arquitetura.py` passa: `relacionamento` importa `agenda`
      e `financeiro`; nenhum deles importa `relacionamento`
- [ ] `painel` importa `relacionamento`; ninguém importa `painel`
- [ ] `relacionamento/whatsapp.py` com `WHATSAPP_ATIVO`, cliente falso em teste
      e a biblioteca só importada quando a env está ligada
- [ ] Nenhum teste da suíte fala com a API da Meta
- [ ] `db_table` e `verbose_name` em português

---

---

### REL-02 · Opt-in do paciente
**Estado:** a fazer

> Padrão **desligado** (D6). O texto do consentimento sai do sistema e **nomeia
> o Hamilton** — se o psicólogo perguntar "posso te mandar lembrete?" sem citar
> quem manda, o opt-in não vale para o remetente que aparece no celular.

Critérios de aceite:
- [ ] `Paciente.recebe_lembrete_whatsapp` nasce `False` para todos
- [ ] A tela mostra o texto exato do consentimento, não um rótulo genérico
- [ ] Paciente sem `celular` preenchido não pode ter o opt-in ligado
- [ ] Desligar o opt-in impede envio na mesma hora, sem esperar cron
- [ ] Teste de guarda (FUND-05): o opt-in de um psicólogo não é visível a outro

---

---

### REL-03 · Templates aprovados na Meta
**Estado:** fora do escopo atual

> **Travado por terceiro:** aprovação de template leva dias, e sem template
> aprovado a REL-04 não tem o que enviar. É o primeiro item do caminho crítico
> — fechar o texto é o começo do trabalho, não o fim.
>
> Texto acordado, categoria **utilidade**:
> *"Olá {{1}}. Seu horário com {{2}} é amanhã, {{3}}, às {{4}}."*
> `[Confirmar] [Preciso remarcar] [Parar lembretes]`

Critérios de aceite (quando destravar):
- [ ] **Dois** templates aprovados: um ao paciente, um ao responsável legal
      (*"o horário de {{1}} é amanhã…"*)
- [ ] Nenhum texto contém "consulta", "terapia", "sessão", "psicólogo" ou
      "psicologia"
- [ ] Sem endereço — já vai no `.ics` do CAL-02, e na tela de bloqueio é
      informação a mais
- [ ] `{{2}}` configurável pelo psicólogo, default no **primeiro nome**, mesma
      lógica do `formato_titulo_evento`
- [ ] Os três botões devolvem payload distinto e estável

---

---

### REL-04 · Lembrete de véspera
**Estado:** fora do escopo atual

> Travado pela REL-03. O comando pode ser escrito antes, contra o cliente falso.

Critérios de aceite:
- [ ] Management command em cron, oitavo do `render.yaml`, horário civil
- [ ] Só envia a paciente com `recebe_lembrete_whatsapp=True` **e** `celular`
- [ ] Menor de idade com responsável cadastrado: vai **ao responsável, e só a
      ele** — mesma regra do `agenda/emails.py`
- [ ] Sessão `cancelada` ou `remarcada` não gera lembrete
- [ ] **Lembrete tem validade:** o que não pôde ser enviado dentro da janela
      **expira** e vira linha no sino, em vez de chegar atrasado. "Sua consulta
      é amanhã" no sábado depois da sessão é ruído, e ruído ensina o paciente a
      denunciar — que é o caminho curto para derrubar o número da base toda
- [ ] `psicologo.pode('lembrete_whatsapp')` consultado no caminho de envio
- [ ] Falha de envio não interrompe o lote; backoff em 429, como a GCAL-05
- [ ] `assertNumQueries` — nenhuma query dentro do laço

---

---

### REL-05 · Confirmação do paciente
**Estado:** fora do escopo atual

> Travado pela REL-03.

Critérios de aceite:
- [ ] `Sessao.confirmacao` e `confirmado_em` como **campos**; `STATUS_SESSAO`
      fica intacto
- [ ] Os quatro usos de `status='agendada'` continuam contando sessão
      confirmada — teste explícito de que o sino ainda cobra quem confirmou
- [ ] Toque em **Confirmar** grava `confirmada` e responde frase fixa
- [ ] Toque em **Preciso remarcar** grava `remarcacao_pedida`, responde frase
      fixa e levanta aviso no sino. **Não** mexe na agenda
- [ ] Confirmar duas vezes não manda duas respostas (`id_externo` único)
- [ ] A agenda mostra quem confirmou sem esconder o que aconteceu depois
      (confirmou **e faltou** precisa ser visível — é o cruzamento que diz se o
      paciente é confiável)

---

---

### REL-06 · Webhook de entrada, opt-out e a IA classificadora
**Estado:** fora do escopo atual

> Travado pela REL-03. Processa na própria requisição (D10). A obrigação de
> honrar pedido de parar é da política da Meta, não escolha de produto.

Critérios de aceite:
- [ ] Assinatura da requisição validada; o resto é rejeitado
- [ ] Responde 200 rápido; evento repetido não é processado duas vezes
- [ ] Botão **Parar lembretes** desliga o opt-in na hora e confirma
- [ ] Palavra-chave digitada (`PARAR`, `PARE`, `SAIR`, `CANCELAR`, `NÃO QUERO`)
      desliga **sem passar pela IA**
- [ ] IA só entra quando não houve botão nem palavra-chave, com **timeout
      curto e explícito**
- [ ] Timeout ou erro da IA cai em `outra` — degrada para o humano, nunca para
      o silêncio
- [ ] **O texto recebido não é gravado em lugar nenhum**, nem em log. Só a
      intenção
- [ ] A IA nunca produz texto enviado ao paciente: toda resposta é frase fixa
- [ ] Intenção `outra` responde frase fixa que diz o que fazer se for urgente —
      telefone do consultório e **CVV 188** — e levanta aviso **urgente** no
      sino
- [ ] Nenhum dado de paciente sai para a OpenAI sem base legal e contrato
      registrados (transferência internacional de dado sensível)

---

---

### REL-07 · Avisos ao terapeuta por WhatsApp
**Estado:** fora do escopo atual

> É a **NOT-04** com outro canal, e o dono já decidiu quais sinais valem:
> *sessões sem pontuar* e *contas vencidas* — os dois que o sino já calcula.
> Aqui o destinatário é **cliente**, não terceiro: risco de política baixo.
>
> **Falta decidir:** cadência. Diário é ruído; semanal pode perder o mês do
> faturamento. Sem essa resposta, não começa.

Critérios de aceite (quando destravar):
- [ ] Reusa `painel/notificacoes.py`; não recalcula "o que está pendente"
- [ ] Opt-in próprio do psicólogo, separado do do paciente
- [ ] Nada é enviado quando não há pendência — silêncio é o estado normal
- [ ] Um aviso agrupa as pendências; não é uma mensagem por conta vencida

---

---

### REL-08 · Interessado
**Estado:** a fazer

> Lista com datas, não funil (D8). Não depende da Meta — **é a única story
> desta seção que pode ser escrita hoje, inteira.**

Critérios de aceite:
- [ ] `Interessado` com `origem`, `situacao`, `observacao` e as datas
- [ ] Busca por nome ignorando maiúscula e acento, via mixin extraído para o
      `core` (é para isso que o `core` existe, P2)
- [ ] Converter cria o `Paciente` e **preenche a FK** — o `Interessado` não é
      apagado nem editado para "virou paciente" sem deixar rastro
- [ ] Converter duas vezes não cria dois pacientes
- [ ] Interessado **não** aparece em nenhum dropdown de paciente, em nenhuma
      contagem de pacientes, e em nenhum relatório financeiro
- [ ] "De onde vem quem fecha" é uma consulta agregada, não um laço
- [ ] Teste de guarda (FUND-05)

---

---

### REL-09 · Sino: interessado sem resposta
**Estado:** a fazer

> A funcionalidade mais valiosa do módulo, e a mais barata. Com menos de um
> interessado por mês (N9), o problema nunca é o funil — é **esquecer de
> responder**. A pessoa escreve na terça, o psicólogo está em sessão, lembra na
> sexta, e ela já fechou com outro. Acontece justamente *porque* é raro: não há
> rotina que pegue.

Critérios de aceite:
- [ ] Função nova em `painel/notificacoes.py`, derivada do estado
- [ ] `situacao='novo'` há mais de N dias sem `respondido_em` levanta o aviso
- [ ] Responder faz o aviso sumir sozinho, sem dispensar nada
- [ ] Dispensa por assinatura: dispensar dois não esconde o terceiro

---

---

### REL-10 · Prontuário por áudio
**Estado:** movido

> Deixou de ser uma linha desta trilha: o código existe, foi lido, e o trabalho
> é grande o bastante para ter seção própria. Ver **"Prontuário por áudio"**,
> no fim deste arquivo.

---

---

## Decisões a registrar fora deste arquivo

Este arquivo **consome** decisões; não é onde elas nascem. Estas três precisam
ser escritas onde moram, senão a próxima pessoa vai reabrir tudo:

| Onde | O que |
|---|---|
| `historico.md` | **P39** — o módulo `relacionamento`, o canal oficial com número da Allos, e a IA como classificadora. As doze decisões D1–D12 acima são o conteúdo |
| `perguntas.md` | **Revisão da P38** — a premissa "não existe métrica de uso para cotizar o PF" deixou de ser verdadeira (mensagem enviada é contável e tem custo marginal). A conclusão pode continuar a mesma; a premissa não pode ficar errada no papel |
| `perguntas.md` | **Cadência da REL-07** — único item desta seção travado por decisão do dono, e não por terceiro |
| `historico.md` | **P40** — o prontuário por áudio vem para dentro, reescrito em Django. O código do Exyo fica em `referencia/`, não instalado. As razões estão em "Por que não é portar, é reescrever" |
| `historico.md` | **P41** (27/09/2026) — o grilling fechou a PRO-01 e mais: transcrição pela **API da OpenAI** (áudio descartado após transcrever), síntese com **OpenAI `gpt-4o`**, **chave só no `.env`**, modelo reusa `Paciente` (+ `FichaClinica`, não a `Sessao`), export PDF+DOCX, e a limpeza do menu com **Configurações** absorvendo "Meu consultório". Detalhe em "Decidido em 27/09/2026 (P41)" e na seção "Navegação e Configurações". **F-q, PRO-06 e PRO-07 seguem como gate para paciente real** |

---

---

## Fatos a confirmar — acrescentados por esta seção

| # | O que confirmar | Onde | Bloqueia | Quando aperta |
|---|---|---|---|---|
| F-n | Verificação da Allos no Meta Business e criação da WABA | Meta | REL-03 e tudo depois dela | **Primeiro item do caminho crítico** |
| F-o | Aprovação dos dois templates, e se o texto discreto passa na categoria **utilidade** | Meta | REL-04, REL-05, REL-06 | Depois do F-n |
| F-p | Cobrança de R$ 0,035 por resposta a partir de **01/10/2026** — confirmar se vale para resposta a toque de botão | Meta / fornecedor | Nada; muda a conta de custo | Antes do primeiro disparo |
| F-q | Base legal e contrato para mandar dado de paciente à OpenAI (transferência internacional, dado sensível) | Jurídico | REL-06 | Antes de ligar a IA |
| F-r | O volume real de interessados por mês por psicólogo | Perguntar a 3 psicólogos do piloto | Nada; se for ~20 e não ~2, a D8 muda | Antes de desenhar a tela da REL-08 |

---

---

## Navegação e Configurações

> Decidido em 27/09/2026 (P41). Entra junto do prontuário porque o menu precisa
> abrir espaço para ele, e o "Meu consultório" vira aba de Configurações.

### NAV-01 · Limpeza do menu lateral
**Estado:** ✅ concluída (27/09/2026) — ver `entregue.md`

### CFG-01 · Configurações como hub com abas
**Estado:** ✅ concluída (27/09/2026) — ver `entregue.md`

---

---

## Prontuário por áudio

> Código do Arthur Pinho (**Exyo Clínico**), trazido em 21/09/2026 para
> `referencia/prontuario-exyo/` — commit `02ff533` de 03/09/2026. **Nada dele
> está instalado**: não entra no `INSTALLED_APPS`, no `requirements.txt` nem no
> `render.yaml`, e nenhum código nosso o importa. Ver `referencia/README.md`.
>
> **Muda a premissa de uma decisão registrada.** A P38 aceitou que a
> monetização do PF ficasse fora do nosso controle **porque** a transcrição de
> voz era de outro time, *"com data acordada com o outro time"*. O código veio
> para dentro. A conclusão da P38 pode continuar valendo; a premissa não pode
> ficar errada no papel — ver "Decisões a registrar fora deste arquivo".

### Decidido em 27/09/2026 (P41) — a trilha destrava

Entrevista com o dono fechou as escolhas que a PRO-01 travava. **Precisa ser
escrita em `historico.md` como P41**; aqui ela só é consumida.

- **Transcrição: opção (b), API da OpenAI.** Sem worker, cabe no `starter`, não
  reabre a P6. O custo é consciente: inverte a decisão de sigilo do autor — o
  áudio trafega para fora. Mitigação nesta casa: **o áudio é descartado assim
  que transcrito** (não persiste em disco nem em banco), o que já atende metade
  da PRO-07. **Continua travado por F-q** (base legal + contrato + consentimento)
  antes de ligar com paciente real — decisão de infra não apaga a de jurídico.
- **Provedor de síntese: OpenAI `gpt-4o`.** Mantém o `SYSTEM_PROMPT` do
  `synthesizer.py`, calibrado para ele.
- **Chave da OpenAI: só no `.env`** (`OPENAI_API_KEY`, e opcionalmente
  `OPENAI_MODEL`/`OPENAI_BASE_URL`). **Sem campo por profissional** — a
  plataforma paga e controla o custo. Sem a chave, o recurso fica inativo com
  aviso, nunca substitui em silêncio.
- **Modelo de dados: reusa `Paciente`, não a `Sessao` da agenda.** O registro
  clínico é numerado por paciente e independe do agendamento — ver o modelo
  revisado abaixo. `Paciente` ganha uma `FichaClinica` 1-1 para o conteúdo
  clínico que o CFP pede e ainda não existe no cadastro: **demanda inicial,
  objetivos do trabalho e contato de emergência** (conferido em 27/09: nenhum
  está em `pacientes` hoje).
- **Exportação: PDF e DOCX**, os dois (PRO-05).
- **Navegação:** sai **Marketing** e **Meu consultório** do menu; entra
  **Prontuário** (depois de Pacientes) e **Configurações** (hub com abas que
  absorve o "Meu consultório"). Ver "Navegação e Configurações".

> **O gate de segurança não cai.** P41 destrava PRO-02 a PRO-05, mas **PRO-06
> (retenção/auditoria) e PRO-07 (criptografia) seguem abertas** — o grilling não
> as tocou. Enquanto elas não fecharem, a feature roda **só com dados fictícios**
> e a faixa de aviso do autor permanece. Ligar com paciente real depende de
> PRO-06, PRO-07 e F-q, nesta ordem de gravidade.

### Por que não é portar, é reescrever

Stack incompatível de ponta a ponta: FastAPI contra Django, SQLite em arquivo
contra Postgres com migrations versionadas, JWT em `localStorage` contra sessão
Django, React+Vite+Tailwind contra template+WhiteNoise (P9), Railway com volume
contra Render+Neon (P8).

E o pior não é a stack: ele **duplica dois models que já existem aqui**. A
tabela `psychologists` é o nosso `Psicologo`; a tabela `cases` é o nosso
`Paciente`, com os campos de identificação do CFP. Rodar os dois lado a lado
dá dois cadastros do mesmo paciente e duas contas para o mesmo psicólogo — e o
psicólogo digitando o cadastro duas vezes é o fim do produto, não um detalhe.

Some-se que o tenant, lá, é `psychologist_id` conferido à mão em cada rota. Aqui
a P5 fez o manager **exigir** `.do(psicologo)`, e o `core/tests/test_escopo.py`
prova. Trazer o padrão de lá seria trocar uma garantia por disciplina.

**Dos 4.757 linhas do repositório, o que carrega valor são ~700.** O resto é
encanamento que este projeto já tem, e tem melhor.

| Aproveitar | Descartar |
|---|---|
| `synthesizer.py` — o `SYSTEM_PROMPT` com Resolução CFP 01/2009, 06/2019 e Manual Orientativo, e a separação **prontuário oficial** × **notas privativas**. Conhecimento de domínio, caríssimo de reproduzir | `main.py` (FastAPI), `database.py` (SQLite), `security.py` (JWT) — tudo substituído por Django |
| `documents.py` — PDF (`reportlab`) e DOCX (`python-docx`) em A4 com margem de 3 cm do Manual Orientativo, timbre, CRP e campo de assinatura | `frontend/` inteiro como código — vale como **referência de UX**, a reescrever em template |
| `transcription.py` — a lógica do `faster-whisper` local | `cases` e `psychologists` — já existem aqui |
| `documentos base/*.pdf` — as normas do CFP, para consulta | `railway.json`, `Procfile`, `Dockerfile` |

### O achado que bloqueia tudo: onde a transcrição roda

O autor tomou uma decisão deliberada, e está escrita no `transcription.py`:
*"O áudio das sessões nunca é enviado para serviços externos — requisito de
sigilo profissional"*. Ele roda `faster-whisper` na própria máquina.

Isso colide com a nossa infra em dois pontos, e nenhum é pequeno:

1. **Memória.** O plano `starter` do Render tem 512 MB. `faster-whisper base`
   em `int8` carrega modelo e faz inferência em CPU — o próprio arquivo tem
   `TRANSCRIPTION_ENABLED=false` para *"hospedagens com pouca memória"*, o que
   diz que o autor já bateu nisso.
2. **Tempo.** Transcrever 5 respostas de áudio leva minutos em CPU. Numa
   requisição HTTP, isso trava um worker do gunicorn e estoura o timeout.

**Esta é a primeira coisa no projeto que realmente precisa de trabalho
assíncrono** — e a P6 decidiu *"sem fila no release 1"*. Ao contrário da régua
de mensagens (D10), aqui não dá para processar na requisição: não é 1 segundo,
são minutos. Decisão do dono, em PRO-01.

### O que o próprio autor diz que falta

`SECURITY.md` seção 3 — *"o que ainda falta para uso com pacientes reais"* —
tem **nove itens abertos**, e a aplicação exibe uma faixa recomendando **dados
fictícios**. Eles não são paranoia externa; são a lista do autor:

criptografia em repouso do banco e dos áudios · sessão em cookie `HttpOnly` +
CSRF · registro de auditoria · backup testado com retenção do CFP ·
verificação de CRP no cadastro · segundo fator · política de privacidade e
termo de consentimento cobrindo IA · testes das regras de acesso · exportação
e exclusão de dados (LGPD).

Destes, o Django já nos dá de graça: sessão em cookie com CSRF, testes das
regras de acesso (FUND-05 já existe), e a base de exportação/exclusão (N6 já
decidiu *"transição de dados + exclusão a pedido"*). **Continuam nossos:**
criptografia em repouso, auditoria, backup com retenção, verificação de CRP,
segundo fator e o termo de consentimento.

**A retenção não é opcional:** Resolução CFP nº 01/2009 impõe **guarda mínima
de 5 anos**. Hoje não existe política de backup escrita para o Neon em lugar
nenhum deste repositório — e prontuário perdido é infração ética do cliente,
com o nome dele no CRP, não um incidente nosso.

### Modelo de dados — revisado em 27/09/2026 (P41)

> A versão anterior amarrava o registro à `Sessao` da agenda e dizia que
> `Paciente` não ganharia campo. O grilling reverteu os dois pontos: reusa
> `Paciente` (não a agenda) e cria uma `FichaClinica`, porque **demanda inicial,
> objetivos e contato de emergência não existem em `pacientes`** — conferido no
> código, apesar de a tabela de arquitetura listar "contato de emergência" lá.

```
# prontuario — app novo. Reusa `Paciente` (NÃO a `Sessao` da agenda): o registro
# clínico é numerado por paciente e independe do agendamento. Posição na fila e
# no test_arquitetura.py: `pacientes ← prontuario` (importa contas e pacientes;
# ninguém abaixo o importa; painel pode). Decidido em PRO-02.

FichaClinica          psicologo(FK), paciente(OneToOne PROTECT),
                      demanda_inicial, objetivos, contato_emergencia,
                      # conteúdo clínico que o cadastro não tinha; a identificação
                      # (nome social, nascimento, CPF/RG, responsável legal) segue
                      # em `pacientes` e NÃO se duplica aqui
                      criado_em, atualizado_em

RegistroDeSessao      psicologo(FK), paciente(FK PROTECT),
                      numero_sessao, data_sessao,
                      estado(rascunho|transcrevendo|sintetizado|assinado),
                      evolucao,            # o prontuário OFICIAL
                      notas_privativas,    # supervisão — NUNCA no documento
                                           # de acesso do paciente
                      modelo_usado, sintetizado_em(null),
                      assinado_em(null),   # depois disto não edita mais
                      criado_em, atualizado_em
                      # UniqueConstraint(paciente, numero_sessao)

RespostaPosSessao     registro(FK), numero(1..5), texto,
                      transcrito_em(null), erro(blank)
                      # SEM campo de áudio persistido: o áudio vai à OpenAI,
                      # é transcrito e descartado na mesma requisição (P41/PRO-07)
                      # UniqueConstraint(registro, numero)

# contas
CAPACIDADES           + 'prontuario_audio'
                      # É ESTA a capacidade que a N4 chamou de "cota de
                      # transcrição de voz" — e a que a P27 disse que usaria
                      # o mesmo mecanismo de cota+excedente da NFS-e.
```

`Paciente` **não ganha campo de identificação**: nome social, nascimento,
CPF/RG, contatos e `ResponsavelLegal` já estão em `pacientes` — era o que a
tabela `cases` do Exyo duplicava. O que faltava era **conteúdo clínico**
(demanda, objetivos, emergência), e isso vai na `FichaClinica`, separado do
cadastro operacional.

---

---

### PRO-01 · Onde a transcrição roda
**Estado:** ✅ concluída (27/09/2026) — ver `entregue.md`

---

---

### PRO-02 · App `prontuario` e os models
**Estado:** ✅ concluída (27/09/2026) — ver `entregue.md`

---

---

### PRO-03 · As cinco perguntas
**Estado:** ✅ concluída (27/09/2026) — ver `entregue.md`

---

---

### PRO-04 · Síntese: prontuário oficial e notas privativas
**Estado:** ✅ concluída (27/09/2026) — ver `entregue.md`

---

---

### PRO-05 · Exportação em PDF e DOCX
**Estado:** ✅ concluída (27/09/2026) — ver `entregue.md`

---

---

### PRO-06 · Guarda, retenção e auditoria
**Estado:** parcial — retenção e backup resolvidos (P42); auditoria e correção em aberto

> **Requisito legal, não melhoria.** Resolução CFP nº 01/2009: guarda mínima de
> **5 anos**. E a LGPD espera saber quem acessou qual prontuário e quando —
> item 4 dos riscos residuais do autor.
>
> **P42 (21/10/2026):** guarda de 5 anos **no banco e no backup**; o app já não
> apaga registro (sem view de exclusão, `PROTECT`, assinado congela). Backup do
> Neon contratado e política escrita (F-t). Sobra o que está desmarcado abaixo.

Critérios de aceite:
- [x] Política de backup do Neon escrita e testada (F-t, P42)
- [x] Prontuário `assinado` não é editável (feito na PRO-04)
- [ ] Correção vira registro novo que referencia o anterior
- [ ] Trilha de acesso: quem leu, qual registro, quando
- [ ] Encerramento de conta (N6) preserva a guarda de 5 anos ou entrega o
      acervo ao psicólogo — decidir qual, e escrever
- [ ] Exclusão a pedido do titular não pode apagar o que a lei manda guardar:
      o conflito é real e precisa de resposta escrita

---

---

### PRO-07 · Criptografia em repouso
**Estado:** ❌ descartada (P42) — decisão explícita de não cifrar

> **P42 (21/10/2026):** decisão do dono de **não fazer criptografia em repouso**
> de `evolucao`/`notas_privativas`. Fica aqui como registro da escolha, não como
> pendência. O áudio já não persiste (P41).

---

---

## Fatos a confirmar — prontuário

| # | O que confirmar | Onde | Bloqueia | Quando aperta |
|---|---|---|---|---|
| F-s | RAM e tempo reais do `faster-whisper base` transcrevendo 5 respostas | Medir na máquina | PRO-01 opção (a) | Antes de escolher em PRO-01 |
| F-t | Política de backup e PITR do Neon no plano contratado | Neon | PRO-06 | Antes do primeiro prontuário real |
| F-u | Guarda de 5 anos: conta do psicólogo ou nossa? O que diz a Resolução 01/2009 sobre prontuário em sistema de terceiro | Advogado / CFP | PRO-06 e N6 | Antes de vender a feature |
| F-v | O modelo `gpt-5.6-high-luna` do `config.py` existe na conta que vamos usar | OpenAI | PRO-04 | Antes de ligar a síntese |
