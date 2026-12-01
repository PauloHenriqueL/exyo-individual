# Modelo de dados do exyo_individual

**Situação: aprovado pelo Paulo em 01/12/2026**, com as cinco recomendações da
seção 7. As migrations começam do zero (não há dado para migrar). O que já
está implementado é marcado em `demandas.md`.

- **B** = `clinico-individual` (a base). **A** = `projeto_hamilton/clinico-individual` (o doador).
- Regra: o que existe no B fica; o que o A tem a mais entra; onde os dois
  resolvem a mesma coisa, fica o melhor, com o motivo na tabela da seção 4.

## 1. A ideia central

No B, tudo aponta para o `Paciente`. No A, tudo aponta para o `Caso` (o vínculo
terapêutico, de 1 a N pacientes). O esquema unificado fica com o **Caso do A
como âncora** e com a **mecânica do B em cima dele**:

- Todo paciente ganha, em silêncio, um caso individual ao ser cadastrado. A
  palavra "caso" só aparece na tela de quem atende casal, família ou grupo.
- `Recorrencia`, `Sessao`, `ContaAReceber`, `Recebimento` e `DocumentoFiscal`
  trocam o FK `paciente` por `caso`. A sessão continua **materializada**, o
  valor continua **congelado na criação**, a conta continua nascendo quando a
  sessão é **pontuada** e o recebimento continua abatendo N contas.
- A condição de cobrança (por sessão ou mensalidade, valor, dia de vencimento)
  sai do `Paciente` e vai para o caso, **com vigência** (`CondicaoDeCobranca`).
- O que é da **pessoa** (dados pessoais, responsável, contato de emergência,
  prontuário, anamnese, documentos) continua no `Paciente`. O prontuário é
  individual mesmo em atendimento coletivo: um registro por participante.

## 2. Apps e direção de dependência

O teste de arquitetura do B continua sendo lei, com a cadeia estendida:

```
core ← auditoria ← contas ← assinaturas
                   contas ← pacientes ← prontuario
                            pacientes ← agenda ← financeiro ← lembretes
                            prontuario + agenda ← documentos
                   (todos) ← painel
```

| App | Dono de | Origem |
|---|---|---|
| `core` | Bases abstratas, gerenciador com escopo, RLS, middleware de papel do banco. **Sem model concreto** (teste do B) | B + RLS do A |
| `auditoria` | `RegistroAuditoria` e o mixin `Auditado` | A (no A morava em `core`; aqui é app próprio porque `core` não pode ter tabela) |
| `contas` | `Psicologo`, `HorarioAtendimento`, `PerfilFiscal`, `DispensaDeNotificacao`, quiz, boas-vindas | B + A |
| `assinaturas` | `Assinatura`, `AssinaturaMiddleware`. Não toca dado clínico | A |
| `pacientes` | `Paciente`, `Grupo`, `ResponsavelLegal`, `ContatoDeEmergencia`, `Caso`, `Participacao`, `CondicaoDeCobranca`, `Desfecho`, `ConviteDeCadastro` | B + A |
| `prontuario` | `FichaClinica`, `RegistroDeSessao`, `RespostaPosSessao`, `VersaoProntuario`, anamnese, adaptador de IA com anonimização | B + A |
| `agenda` | `Recorrencia`, `Sessao`, `Bloqueio`, Google Agenda, e-mail com `.ics` | B |
| `financeiro` | Contas a receber, recebimentos, despesas e baixas, outros ganhos, NFS-e, IRPF, fluxo de caixa | B + A |
| `documentos` | `Documento`, `ArquivoDoPaciente`, `ConteudoDeArquivo`, prontuário geral CFP | A |
| `lembretes` | `LembreteEnviado`, adaptador da Meta, webhook, cron | A |
| `painel` | Painel, notificações, relatórios. Só leitura, sem tabela | B + A |

## 3. Diagramas

### 3.1 Pessoas, casos e agenda

```mermaid
erDiagram
    Psicologo ||--o{ Paciente : atende
    Psicologo ||--o{ PerfilFiscal : "regime por vigência"
    Psicologo ||--o| Assinatura : tem
    Psicologo ||--o{ HorarioAtendimento : declara
    Psicologo ||--o{ Bloqueio : reserva

    Paciente }o--o| Grupo : "etiqueta"
    Paciente ||--o{ ResponsavelLegal : "se menor"
    Paciente ||--o{ ContatoDeEmergencia : "até 2"
    Paciente ||--o{ Participacao : participa
    Caso ||--|{ Participacao : "1..N pacientes"
    Caso ||--o{ CondicaoDeCobranca : "vigência"
    Caso ||--o{ Desfecho : "encerra / retoma"
    Caso }o--o| Paciente : "pagador (ou externo)"
    ConviteDeCadastro }o--o| Paciente : "vira"

    Caso ||--o{ Recorrencia : "horário fixo"
    Caso ||--o{ Sessao : "é atendido em"
    Recorrencia ||--o{ Sessao : materializa

    Caso {
        string tipo "individual | casal | familia | grupo"
        string nome "vazio no individual"
        fk pagador_paciente "ou pagador_nome + pagador_cpf"
    }
    CondicaoDeCobranca {
        string modelo "por_sessao | mensalidade"
        decimal valor "vazio = padrão do consultório"
        int dia_vencimento
        date vigente_desde
    }
    Sessao {
        datetime inicio
        int duracao_min
        string status "agendada | realizada | falta | cancelada_paciente | cancelada_profissional | remarcada"
        bool cobrada
        decimal valor "congelado na criação"
        fk conta "ContaAReceber"
        string google_event_id
    }
    Desfecho {
        string tipo "alta | desistencia | encaminhamento | interrupcao"
        string iniciativa
        date data
        date retomado_em "vazio = caso encerrado"
    }
```

### 3.2 Financeiro

```mermaid
erDiagram
    Caso ||--o{ ContaAReceber : deve
    Sessao }o--o| ContaAReceber : "pontuada gera"
    Caso ||--o{ Recebimento : paga
    Recebimento ||--o{ AplicacaoDeRecebimento : distribui
    ContaAReceber ||--o{ AplicacaoDeRecebimento : recebe
    Caso ||--o{ DocumentoFiscal : "NFS-e (PJ)"
    PerfilFiscal ||--o{ DocumentoFiscal : "regime da competência"

    CategoriaDespesa ||--o{ Despesa : classifica
    Despesa ||--o{ BaixaDeDespesa : "paguei (mês)"
    ReceitaExterna ||--o{ RecebimentoExterno : "recebi (mês)"
    TabelaIRPF ||--|{ FaixaIRPF : faixas

    ContaAReceber {
        date competencia
        string origem "sessao | mensalidade"
        decimal valor
        decimal valor_pago "um escritor só"
        date vencimento
        string situacao "aberta | quitada | isenta | cancelada"
    }
    Recebimento {
        decimal valor
        date data
        string forma
        datetime estornado_em
    }
    Despesa {
        string descricao
        decimal valor
        date vencimento
        bool mensal
        date fim
    }
    BaixaDeDespesa {
        date mes
        date pago_em
        decimal valor
        file comprovante
    }
    ReceitaExterna {
        string descricao
        decimal valor
        date vencimento
        bool mensal
        bool entra_no_carne_leao
    }
```

### 3.3 Prontuário, documentos e suporte

```mermaid
erDiagram
    Paciente ||--o{ FichaClinica : "só acrescenta"
    Paciente ||--o{ RegistroDeSessao : "numerado por paciente"
    Sessao |o--o{ RegistroDeSessao : "um por participante"
    RegistroDeSessao ||--o{ RespostaPosSessao : "5 perguntas"
    RegistroDeSessao ||--o{ VersaoProntuario : "cada assinatura congela"
    Paciente ||--o| Anamnese : tem
    Anamnese ||--o{ RespostaDeAnamnese : responde
    TemaDeAnamnese ||--o{ RespostaDeAnamnese : "roteiro do psicólogo"

    Paciente |o--o{ Documento : "rascunho → emitido"
    Paciente ||--o{ ArquivoDoPaciente : guarda
    ArquivoDoPaciente ||--|| ConteudoDeArquivo : bytes

    Psicologo ||--o{ RegistroAuditoria : "trilha imutável"
    Psicologo ||--o{ LembreteEnviado : "idempotência do cron"

    RegistroDeSessao {
        int numero_sessao
        date data_sessao
        string estado "rascunho | sintetizado | assinado"
        text evolucao "prontuário oficial"
        text notas_privativas "nunca no documento do paciente"
        string origem "mao | ia"
    }
    VersaoProntuario {
        int numero
        text evolucao
        text notas_privativas
        string origem
        datetime assinada_em
    }
    Documento {
        string modelo
        json dados
        datetime emitido_em "preenchido = imutável"
    }
    RegistroAuditoria {
        string acao "ver | criar | alterar | excluir | exportar"
        string alvo
        bigint alvo_id
        string titular
        bigint titular_id
        json campos "nomes, nunca valores"
    }
```

## 4. Conceito → A / B → decisão

| Conceito | Model do B | Model do A | Decisão | Motivo |
|---|---|---|---|---|
| Base de model com dono | `ModeloDoPsicologo` + `objetos.do(psicologo)` (escopo explícito) | `TenantOwnedModel` + `ContextVar` (escopo implícito) | **B**, com `exigir_mesmo_dono` do A no `clean()` | Escopo explícito já está em todo o código do B e não depende de estado global. A checagem de FK entre donos é necessária porque a FK do Postgres ignora RLS |
| Psicólogo | `Psicologo` (padrões do consultório, Google, `pode()`/`consumir()`) | `Psicologo` (quiz, abordagens de catálogo, WhatsApp, IA opt-in) | **B + campos do A**: `abordagens` (lista) + `abordagem_outra` substituem `abordagem`; `outras_areas`, `area_outra`, `atende_online/presencial`, `nome_clinica`, `telefone_clinica`, `usa_ia_no_prontuario`, `quiz_concluido_em`, `boas_vindas_vistas_em`, `whatsapp_*` | Lista fechada agrega em relatório; o texto descrito continua indo para o prompt da síntese. CRP fica como no B (`04/12345`), agora único quando preenchido (um teste grátis por CRP) |
| Regime PF/PJ | `PerfilFiscal` com vigência + dados de NFS-e e carnê-leão | `regime` no `Psicologo` + `MudancaDeRegime` | **B**. `MudancaDeRegime` não vira tabela: o histórico de troca é a própria sequência de `PerfilFiscal` | O perfil com vigência já é o histórico, e ainda carrega os dados fiscais de cada época. Do A vem a regra de que perfil encerrado não se edita nem se apaga, e o quiz passa a chamar `definir_regime_fiscal` |
| Paciente | `Paciente` (status ativo/espera/inativo, grupo, avatar, nome social) | `Paciente` (endereço, profissão, estado civil, documento estrangeiro, medicamento, consentimento de WhatsApp) | **B + campos do A**: endereço completo com `pais`/`estado_exterior`, `profissao`, `estado_civil`, `documento_estrangeiro`, `medicamento`, `data_primeira_sessao`, `whatsapp_lembrete_sessao`, `whatsapp_aviso_pagamento`, `whatsapp_antecedencia_horas`, `whatsapp_consentimento_em` | Lista de espera, busca sem acento e grupos são do B. Raça/cor não vem: o próprio A parou de coletar |
| Cobrança combinada | `modelo_cobranca`, `valor_sessao`, `dia_vencimento` no `Paciente` | `CondicaoCobranca` por caso, com vigência | **A** (`CondicaoDeCobranca`), com as opções e o "vazio herda o padrão do consultório" do B | Quem paga e quanto é do vínculo, não da pessoa. Vigência evita reescrever o passado ao trocar o combinado |
| Vínculo terapêutico | não existe (sessão → paciente) | `Caso` + `Participacao` | **A**, mais o campo `tipo` (individual, casal, família, grupo) | Pedido da missão. `tipo` explícito evita inferir pelo número de participantes |
| Pagador | o próprio paciente | `pagador_paciente` ou `pagador_nome`/`pagador_cpf` no caso | **A** | É quem recebe a cobrança e é o tomador da NFS-e |
| Responsável legal | `ResponsavelLegal` (parentesco em lista) | `ResponsavelLegal` (guarda) | **B** | Já integrado ao cadastro do B; guarda não foi pedida |
| Contato de emergência | `FichaClinica.contato_emergencia` (texto) | `ContatoDeEmergencia` (até 2, com telefone) | **A** | Pedido da missão; telefone estruturado serve numa situação de risco |
| Encerramento | `Paciente.status = inativo` | `Desfecho` por caso, com retomada | **A + B**: `Desfecho` registra; o serviço encerra as recorrências do caso e põe o paciente como inativo se não lhe sobrar caso aberto; retomar reativa | O status do B continua sendo o que a lista e a agenda leem |
| Convite de cadastro | não existe | `ConviteDeCadastro` | **A** | Pedido da missão |
| Horário de atendimento | `HorarioAtendimento` | `HorarioDisponivel` | **B** | Mesmo conceito; o do B alimenta a grade e a ocupação |
| Tempo indisponível | `Bloqueio` | `Compromisso` | **B** | Bloqueio fica. `Compromisso` não foi pedido e não vem |
| Horário fixo | `Recorrencia` → paciente, materializa 8 semanas | `Recorrencia` → caso, calculada, com vigência | **B apontando para o caso** | Sessão materializada é o que sustenta espelho no Google, `.ics` e agenda mensal por e-mail. Quinzenal continua "a cada 14 dias" (ver pergunta 5) |
| Sessão | `Sessao` (5 status, valor congelado, `conta`, Google, `.ics`) | `Consulta` (6 situações, `cobrada`, só nasce quando cadastrada) | **B apontando para o caso**, com as situações do A: `cancelada` vira `cancelada_paciente` e `cancelada_profissional`, e entra o campo `cobrada` | O relatório da clínica precisa saber quem cancelou, e o psicólogo passa a poder cobrar o cancelamento em cima da hora. O padrão de `cobrada` reproduz o B: realizada cobra, falta segue `cobrar_falta`, cancelamento não cobra |
| Google Agenda | conta Workspace nossa, um calendário por psicólogo, cron com reprocessamento | OAuth por psicólogo, `IntegracaoGoogle` + `EventoGoogle` | **B** | Não exige verificação de app com escopo sensível, não guarda `refresh_token` de cada psicólogo no banco e já tem fila de pendentes. O título configurável do B cobre as três opções de privacidade do A |
| O que o paciente deve | `ContaAReceber` gravada | calculado na hora | **B apontando para o caso** | Conta gravada permite pagamento parcial, isenção, estorno e NFS-e |
| O que entrou | `Recebimento` + `AplicacaoDeRecebimento` | `Pagamento` (de um mês ou de uma sessão) | **B apontando para o caso** | Um Pix quita várias contas; o A não representa isso |
| Mês resolvido com valor menor | `isentar` a conta | `MensalidadeQuitada` | **B** | A isenção com motivo já cobre o caso; não precisa de tabela |
| Despesa | `Despesa` (um lançamento por data, `recorrente` só como marca) | `Despesa` (regra) + `BaixaDeDespesa` (paguei no mês) | **A, com `CategoriaDespesa` e comprovante do B** | No B a marca "repete todo mês" não faz nada. Com a baixa existe "a pagar" e "pago", que o fluxo de caixa precisa, e o livro caixa passa a ler o que de fato saiu (regime de caixa) |
| Outros ganhos | não existe | `ReceitaExterna` + `RecebimentoExterno` | **A** | Pedido da missão. `entra_no_carne_leao` passa a alimentar a previsão de IRPF do B |
| Fluxo de caixa | não existe | calculado | **A, calculado** sobre recebimentos, recebimentos externos e baixas | Sem tabela nova |
| NFS-e | `DocumentoFiscal` | não existe | **B apontando para o caso** | O tomador é o pagador do caso; uma nota por caso por competência |
| IRPF | `TabelaIRPF`, `FaixaIRPF` | categorias fixas em código | **B** | Tabela é dado, não constante |
| Registro da sessão | `RegistroDeSessao` (5 perguntas, áudio, evolução + notas privativas) | `Prontuario` (consulta × paciente) | **B**, com FK opcional para a `Sessao` | O B separa prontuário oficial de notas privativas e tem o fluxo por áudio. A FK liga o registro à sessão realizada (um por participante) e mostra a pendência |
| Versões | não existe (assinado não muda; correção é registro novo) | `VersaoProntuario` imutável | **A sobre o registro do B**: assinar grava uma versão congelada; corrigir reabre o rascunho e a próxima assinatura grava a versão seguinte | Corrige sem duplicar a numeração das sessões e guarda o histórico como meio de prova. Gatilho no banco impede alterar ou apagar versão |
| Ficha clínica | `FichaClinica` 1:1 editável (demanda, objetivos) | `FichaDoProntuario` só acrescenta (demanda, encerramento) | **Nome e campos do B + `encerramento` e "só acrescenta" do A** | Cobre os itens da Res. CFP 001/2009 e mantém o histórico |
| Anamnese | não existe | `TemaDeAnamnese`, `Anamnese`, `RespostaDeAnamnese` | **A** | Pedido da missão |
| IA | adaptador OpenAI (transcrição + síntese) | adaptador com `anonimizar`, teto mensal, rodapé | **Adaptador do B + anonimização, teto e rodapé do A**. O teto é contado pelos registros sintetizados no mês, sem tabela de contador | Mesma chave e mesmos modelos do `.env` do B |
| Documentos | PDF/DOCX do registro de sessão | `Documento`, `ArquivoGuardado`, `ConteudoDeArquivo`, prontuário geral | **A** (`ArquivoGuardado` vira `ArquivoDoPaciente`), reaproveitando o gerador de PDF/DOCX do B | Bytes no Postgres ficam sob RLS; arquivo clínico não vai para `media/` |
| Auditoria | não existe | `RegistroAuditoria` + `Auditado` | **A**, em app próprio, cobrindo também os models financeiros | Pedido da missão. O autor é sempre o dono do registro |
| Isolamento | gerenciador com escopo | + RLS com três papéis | **Os dois somados** | Pedido da missão |
| Assinatura | `pode()`/`consumir()` sem plano | `Assinatura` + middleware | **A**, e `pode()`/`consumir()` do B passam a consultar a assinatura | O portão do B foi desenhado para isso |
| Lembretes | notificações no painel, e-mail | `LembreteEnviado` + Meta | **Os dois**: e-mail e painel do B ficam; WhatsApp do A entra lendo `Sessao` e `ContaAReceber` | Como a sessão é materializada, o assunto do lembrete passa a ser o id da sessão |

## 5. Dono, escopo, RLS e auditoria

Papéis: `exyo_owner` (só `migrate`, via `DATABASE_URL_MIGRACAO`), `exyo_web`
(conexão da aplicação e requisição anônima; sem acesso a tabela clínica) e
`exyo_app` (`SET LOCAL ROLE` na requisição autenticada; vê o domínio filtrado
pela variável `exyo.psicologo_id`).

| Tabela | Dono | RLS | Auditado | Imutável |
|---|---|---|---|---|
| `psicologo` | é a raiz | própria linha (`exyo_app`); login (`exyo_web`) | não | não |
| `horario_atendimento`, `bloqueio`, `grupo`, `dispensa_de_notificacao`, `tema_de_anamnese`, `categoria_despesa` | sim | por dono | não | não |
| `perfil_fiscal` | sim | por dono | sim | depois de encerrado |
| `assinatura` | sim | por dono | não | não |
| `paciente`, `responsavel_legal`, `contato_de_emergencia` | sim | por dono | sim | não |
| `caso`, `participacao`, `condicao_de_cobranca`, `desfecho` | sim | por dono | sim | não |
| `convite_de_cadastro` | sim | por dono; `exyo_web` vê só a linha do token apresentado | não (a criação do paciente é auditada) | não |
| `recorrencia`, `sessao` | sim | por dono | sim | não |
| `conta_a_receber`, `recebimento`, `aplicacao_de_recebimento`, `documento_fiscal` | sim | por dono | sim | não |
| `despesa`, `baixa_de_despesa`, `receita_externa`, `recebimento_externo` | sim | por dono | sim | não |
| `ficha_clinica` | sim | por dono | sim | **só acrescenta** (gatilho) |
| `registro_de_sessao`, `resposta_pos_sessao` | sim | por dono | sim | não (o que congela é a versão) |
| `versao_prontuario` | sim | por dono | sim | **sempre** (gatilho) |
| `anamnese`, `resposta_de_anamnese` | sim | por dono | sim | não |
| `documento` | sim | por dono | sim | **depois de emitido** (gatilho) |
| `arquivo_do_paciente`, `conteudo_de_arquivo` | sim | por dono | sim | não |
| `lembrete_enviado` | sim | por dono | não | não |
| `registro_auditoria` | sim | por dono | — | **sempre** (gatilho; só `INSERT` e `SELECT`) |
| `tabela_irpf`, `faixa_irpf` | sem dono (dado público) | só leitura para `exyo_app` | não | não |

Mudanças em relação aos originais para cumprir "todo model clínico ou
financeiro tem dono": `resposta_pos_sessao` (B) e `conteudo_de_arquivo` (A)
ganham `psicologo_id`.

Um teste percorre todos os models e reprova tabela de domínio sem policy
(vem do A), e outro reprova model clínico ou financeiro sem `Auditado`.

## 6. O que não vem do A

`Compromisso`, `IntegracaoGoogle`/`EventoGoogle`, `MudancaDeRegime` (como
tabela), `Pagamento`, `MensalidadeQuitada`, `HorarioDisponivel`, raça/cor,
tema noturno e densidade, vencimento em dia útil, guarda do responsável
legal, quinzenal por semanas do mês, `usa_despesas`, `recibo_emitido`,
administradora que atravessa o RLS e o painel de administração completo.
Nenhum estava na lista das 13 entregas; se algum fizer falta, vira demanda.

## 7. Pontos para o Paulo decidir

São os lugares em que o esquema muda algo que o B já faz, ou em que há duas
saídas razoáveis. A recomendação está em cada um.

1. **Grupo: presença e cobrança por caso ou por participante?** A missão pede
   condição de cobrança por caso. Proponho seguir assim: a sessão do grupo é
   pontuada uma vez e gera uma conta para o pagador do caso. Presença de cada
   membro e cada membro pagando o seu ficam fora por enquanto.
2. **Situações da sessão.** `cancelada` vira "paciente cancelou" e
   "profissional cancelou", com a opção de cobrar o cancelamento do paciente.
   Recomendo: o padrão continua igual ao do B.
3. **Despesa com baixa.** A despesa passa a ser a regra ("aluguel, todo dia
   5") e o pagamento de cada mês é uma baixa. O livro caixa passa a contar o
   que foi pago, pela data do pagamento. Recomendo: lançar uma despesa já
   paga continua sendo um passo só na tela.
4. **Correção de prontuário assinado.** Hoje no B corrigir é criar outro
   registro. Proponho corrigir gerando uma nova versão do mesmo registro, com
   a anterior guardada.
5. **Quinzenal.** O B agenda a cada 14 dias; o A usa 1ª e 3ª (ou 2ª e 4ª)
   semana do mês. Recomendo manter o B.
