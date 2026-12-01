# Entregue

Registro **fechado** das stories concluídas, com os critérios de aceite e o
motivo de cada decisão. Preservado para que ninguém refaça a análise nem
reabra discussão sem motivo novo.

**O que ainda falta mora em `demandas.md`.** As decisões e o seu porquê estão
em `historico.md`; os riscos, em `complicacoes.md`. O contexto de arquitetura e
o modelo de dados continuam no `demandas.md`, porque servem a quem vai
trabalhar no que resta.

Um `✅ pronta` com ressalva significa que o **código** está feito e falta uma
**verificação** que depende de terceiro — credencial, cliente de e-mail,
fornecedor. Essas verificações estão rastreadas como `F-x` em `perguntas.md`,
não aqui.

---

# Épico 1 — Fundação

### FUND-01 · Projeto Django novo com os cinco apps
**Estado:** ✅ pronta

**Como** time, **quero** o projeto criado com as fronteiras da P2, **para** que a
regra de negócio não vire um `core` monolítico.

Critérios de aceite:
- [ ] Django 5.2, projeto novo, apps `core`, `contas`, `pacientes`, `financeiro`,
      `agenda`
- [ ] `core` não tem nenhum model de domínio
- [ ] `settings.py` já com `USE_TZ`, `TIME_ZONE`, `LANGUAGE_CODE = 'pt-br'`,
      `BigAutoField` como default
- [ ] Um teste falha se `agenda` importar `financeiro` diretamente
- [ ] `.gitignore` **não** ignora migrations

---

---

### FUND-02 · Model de usuário
**Estado:** ✅ pronta

**Como** time, **quero** `Psicologo(AbstractUser)` definido antes da primeira
migration, **para** não recriar o banco depois.

Critérios de aceite:
- [ ] `AUTH_USER_MODEL = 'contas.Psicologo'`
- [ ] `email` é `USERNAME_FIELD` e é único; `username` removido
- [ ] `createsuperuser` funciona pedindo e-mail
- [ ] `makemigrations` roda do zero sem erro

---

---

### FUND-03 · Base de tenant e manager com escopo
**Estado:** ✅ pronta

**Como** time, **quero** que o isolamento seja estrutural, **para** que esquecer
o filtro seja impossível, não improvável.

Critérios de aceite:
- [ ] Base abstrata em `core` com FK `psicologo`, `criado_em`, `atualizado_em`
- [ ] O manager padrão **não** devolve queryset sem escopo; o acesso é
      `.do(psicologo)`
- [ ] Mixin de view resolve o psicólogo a partir de `request.user`
- [ ] Todo model de domínio herda da base

---

---

### FUND-04 · Portar as telas do protótipo
**Estado:** ✅ pronta — `templates/_prototipo/` foi esvaziada.

**Como** time, **quero** o visual aprovado no projeto novo, **para** não
redesenhar o que já foi validado.

Critérios de aceite:
- [ ] `templates/` e `static/css/hamilton.css` migrados sem alteração visual
- [ ] `core/datas.py`, `core/agenda.py` (sobreposição) e os templatetags migrados
- [ ] `core/dados.py` e `core/repositorio.py` **não** são migrados
- [ ] Nenhuma medida de CSS sai localizada — ver a armadilha no `README.md`

---

---

### FUND-05 · Teste de guarda do isolamento
**Estado:** ✅ pronta

**Como** Allos, **quero** prova automatizada de que um psicólogo não vê dado de
outro, **para** não descobrir isso por reclamação de cliente.

Critérios de aceite:
- [ ] Teste que varre todas as views e falha se alguma consultar sem escopo
- [ ] Acesso por URL direta ao paciente de outro psicólogo devolve 404, não 403
      (403 confirma que o registro existe)
- [ ] Mesma cobertura para sessão, conta a receber, recebimento e despesa
- [ ] O teste roda no CI e é bloqueante

> A escolha de 404 é deliberada: 403 vaza a existência do registro.

---

---

### FUND-06 · Seed de desenvolvimento
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] `manage.py popular_demo` cria um psicólogo, ~25 pacientes e ~14 semanas de
      sessões ancoradas na semana corrente
- [ ] Nomes, CPFs, e-mails e telefones **fictícios**
- [ ] Recusa rodar com `DEBUG = False`
- [ ] Idempotente, ou recusa base já populada

> A lógica de geração existe em `core/dados.py` do protótipo e pode ser
> adaptada — é o único uso legítimo daquele arquivo.

---

---

### FUND-07 · Admin utilizável
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Todo model com `list_display`, `search_fields` e `list_filter` úteis
- [ ] `verbose_name` em português em todo campo
- [ ] Admin respeita o escopo por psicólogo para não-superuser

---

---

# Épico 2 — Contas

### CONT-01 · Login e logout
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Login por e-mail e senha; rota protegida sem sessão redireciona
- [ ] Senha errada mostra mensagem genérica, sem revelar se o e-mail existe
- [ ] Logout encerra a sessão
- [ ] Nome e iniciais no topo vêm do usuário logado, não de dicionário fixo

---

---

### CONT-02 · Criar a conta do psicólogo
**Estado:** ✅ pronta

**Como** Allos, **quero** criar a conta do psicólogo eu mesmo, **para** controlar
quem entra no piloto sem construir cadastro público.

Critérios de aceite:
- [ ] Management command cria o psicólogo com e-mail, nome e CRP
- [ ] O primeiro acesso usa senha temporária ou link de definição de senha
- [ ] Não existe rota pública de cadastro
- [ ] Criar conta com e-mail já existente falha com mensagem clara

> N5 decidiu: sem auto-cadastro. Isso elimina tela de signup, verificação de
> e-mail e defesa contra cadastro falso — três coisas que não precisam existir.

---

---

### CONT-03 · Recuperação de senha
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Link expira e é de uso único
- [ ] A tela de confirmação é idêntica para e-mail existente e inexistente
- [ ] E-mail sai com a identidade visual do produto

---

---

### CONT-04 · Meu consultório
**Estado:** ✅ pronta

**Como** psicólogo, **quero** manter meus dados e padrões de atendimento,
**para** que o sistema calcule certo sem eu repetir informação.

Critérios de aceite:
- [ ] Nome de exibição, CRP, CPF, telefone e endereço
- [ ] Valor da sessão padrão, duração padrão e o interruptor **cobrar falta**
- [ ] CRP validado no formato `CRP NN/NNNNN`
- [ ] Substitui o placeholder em `/secao/consultorio/`

---

---

### CONT-05 · Horário de atendimento
**Estado:** ✅ pronta

**Como** psicólogo, **quero** declarar meus horários, **para** que a agenda saiba
quais dias mostrar e o sistema calcule ocupação.

Critérios de aceite:
- [ ] Várias faixas por dia da semana (manhã e tarde são duas linhas)
- [ ] Faixas sobrepostas no mesmo dia são recusadas
- [ ] A grade da agenda usa esses dias e horas, em vez das constantes fixas
- [ ] Sem horário cadastrado, a grade cai num padrão sensato e avisa

---

---

# Épico 3 — Pacientes

### PAC-01 · Listar pacientes
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Filtro por status: ativos, inativos, lista de espera, todos
- [ ] Busca por nome **sem diferenciar acento nem maiúscula**
- [ ] Contagem por status no rodapé
- [ ] Com 500 pacientes, nenhuma query em laço

> Resolvido com a extensão `unaccent` do Postgres, criada em
> `core/migrations/0001_extensoes.py`. Há teste para 'Jose' achar 'José' e
> 'Conceicao' achar 'Conceição'.

---

---

### PAC-02 · Cadastrar paciente
**Estado:** ✅ pronta

Critérios de aceite:
- [x] `ModelForm`, não conversão à mão na view
- [ ] Nome completo obrigatório, erro junto ao campo
- [ ] CPF validado por dígito verificador e único por psicólogo
- [ ] Valor da sessão aceita `1.234,56` e grava como `Decimal`
- [ ] Modelo de cobrança: por sessão ou mensalidade
- [ ] Valor vazio herda o padrão do consultório

---

---

### PAC-03 · Editar cadastro
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Formulário abre preenchido
- [ ] Confirmação visível ao salvar
- [x] Alterar valor **não** reescreve o valor de sessões já criadas — coberto
      por `agenda/tests/test_agenda.py`

---

---

### PAC-04 · Responsável legal para menor de idade
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Data de nascimento indicando menor de 18 torna o responsável obrigatório
- [~] A ficha mostra o responsável em destaque — hoje aparece no formulário
      de cadastro; a ficha em si chega em SES-04
- [ ] Paciente que completa 18 anos não invalida registro existente

---

---

### PAC-05 · Inativar e reativar
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Inativar pede confirmação; **ninguém apaga** (P21)
- [ ] Paciente inativo some da listagem padrão e some da agenda futura
- [ ] Histórico financeiro e sessões passadas permanecem intactos
- [ ] Reativar devolve o paciente sem duplicar cadastro

---

---

# Épico 4 — Agenda

### AGD-01 · Grade semanal
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Dias e faixa de horas vêm do `HorarioAtendimento`
- [ ] Eventos sobrepostos dividem a coluna lado a lado
- [ ] Bloqueios ao fundo, em largura total
- [ ] Navegação por semana preserva o estado na URL
- [ ] A semana inteira carrega em consulta única, sem query por dia

---

---

### AGD-02 · Agendar sessão
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Paciente, data, hora e duração; duração cai no padrão do consultório
- [ ] Conflito com sessão ou bloqueio é avisado **antes** de salvar
- [ ] Agendamento fora do horário de atendimento pede confirmação
- [ ] O valor é **congelado** na criação, vindo do paciente ou do padrão (P11)
- [ ] Aparece na grade e na ficha do paciente

---

---

### AGD-03 · Recorrência materializada
**Estado:** ✅ pronta

**Como** psicólogo, **quero** um horário fixo semanal, **para** não recadastrar
toda semana.

Critérios de aceite:
- [ ] Cada ocorrência é uma `Sessao` real; a `Recorrencia` é só o gerador
- [ ] **Remarcar uma ocorrência não afeta as demais**
- [ ] Sessão editada à mão é marcada e **o gerador não a sobrescreve**
- [ ] Encerrar a série preserva o passado e as sessões já tocadas
- [ ] Existe teste para "o paciente remarcou só a sessão da semana que vem"

> P12 decidiu: **materializar 8 semanas à frente**, estendidas pelo cron; ao
> editar a recorrência, o gerador regenera apenas as sessões futuras ainda não
> tocadas — **a edição manual sempre vence o gerador**.

---

---

### AGD-04 · Estender a materialização
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Management command estende a janela das recorrências ativas
- [ ] Roda no cron do Render, é idempotente e não duplica ocorrência
- [ ] Registra quantas sessões criou, para diagnóstico

---

---

### AGD-05 · Bloqueios
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Bloqueio pontual e de dia inteiro
- [ ] Horário bloqueado impede agendamento em AGD-02
- [ ] Bloqueio de dia inteiro aparece na faixa superior

---

---

# Épico 5 — Sessões e frequência

### SES-01 · Sessões do dia no painel
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Ordenadas por horário, com modalidade e link para a ficha
- [ ] Navegação por dia e botão "Hoje"
- [ ] Sessão do próprio dia aparece como ainda não pontuada
- [ ] O indicador de pagamento vem de `conta.quitada`, nunca de coluna em `Sessao`

---

---

### SES-02 · Pontuar frequência — e faturar
**Estado:** ✅ pronta

**Como** psicólogo, **quero** marcar presença, falta ou cancelamento, **para**
acompanhar adesão e gerar a cobrança certa.

Critérios de aceite:
- [ ] Quatro estados disponíveis na linha do tempo e no painel
- [ ] `presente` gera `ContaAReceber` (P18)
- [ ] `falta` gera conta **se** `cobrar_falta` estiver ligado (P17)
- [ ] `cancelada` **não** gera conta
- [ ] Repontuar não duplica conta; conta já quitada não é apagada em silêncio
- [ ] Toda a regra mora em `financeiro/servicos.py`, dentro de
      `transaction.atomic()`
- [ ] Existe registro de quem alterou e quando

> Esta é a story de maior risco do R1: é a costura entre agenda e financeiro, e
> é onde a desnormalização de `valor_pago` pode corromper dado.

---

---

### SES-03 · Linha do tempo do paciente
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Ordenação alternável entre futuras e passadas primeiro
- [ ] Paginação acima de 50 sessões
- [ ] Cada linha mostra data, hora, modalidade, situação da conta e frequência

---

---

### SES-04 · Indicadores da ficha
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Presentes, ausentes, canceladas e não pontuadas
- [ ] Próxima sessão agendada
- [ ] Cada indicador com ícone e rótulo por extenso, **nunca só cor**
- [ ] Calculado por agregação, não por laço em Python

---

---

# Épico 6 — Financeiro

### FIN-01 · Contas a receber
**Estado:** ✅ pronta

**Como** psicólogo, **quero** ver o que tenho a receber, **para** saber quem está
em dia.

Critérios de aceite:
- [ ] Conta nasce ao pontuar a sessão (P18), com vencimento e valor
- [ ] Lista por paciente e por competência, com dias em atraso
- [ ] Situações: aberta, quitada, isenta, cancelada
- [ ] Isentar registra motivo e não apaga a conta

---

---

### FIN-02 · Registrar recebimento
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Valor, data, forma de pagamento e observação
- [ ] Um recebimento quita **várias** contas, com valor aplicado por conta
- [ ] Recebimento parcial deixa a conta aberta com saldo correto
- [ ] `valor_pago` é escrito **só** pelo serviço, em transação
- [ ] Estorno é possível e fica no histórico
- [ ] O registro **não** altera o status de frequência da sessão

> Nós não cobramos o paciente. Isto registra o que entrou no Pix do psicólogo.

---

---

### FIN-03 · Mensalidade
**Estado:** ✅ pronta

**Como** psicólogo com paciente mensalista, **quero** a cobrança gerada
automaticamente, **para** não montar conta a conta.

Critérios de aceite:
- [ ] Command gera a conta do mês para pacientes `mensalidade` no dia de
      vencimento
- [ ] Roda no cron do Render, idempotente — rodar duas vezes não duplica
- [ ] Sessão de mensalista **não** gera conta individual em SES-02
- [ ] Paciente inativado no meio do mês não gera cobrança

---

---

### FIN-04 · Despesas
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Categorias editáveis, com marcação de dedutível
- [ ] Despesa recorrente lançada no mês seguinte
- [ ] Anexo de comprovante
- [ ] Relatório do mês separa dedutíveis de não dedutíveis

> "Dedutível" é rótulo de relatório agora e vira base do livro caixa quando o
> fiscal entrar. **Não construir nada de fiscal nesta story.**

---

---

# Épico 7 — Painel e dashboard

### DASH-01 · Resumo do mês
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Recebido, a receber, sessões no mês e taxa de faltas
- [ ] Agregação no banco, não em Python
- [ ] Mês sem sessão não quebra a divisão
- [ ] "A receber" vem das contas; "previsão" vem das sessões futuras — grandezas
      diferentes, **nunca somadas** (P18)

---

---

### DASH-02 · Pendências
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Sessões sem frequência pontuada nos últimos 45 dias
- [ ] Pacientes na lista de espera
- [ ] Contas vencidas há mais de N dias
- [ ] Cada pendência leva à tela onde se resolve; filtro por tipo no servidor

---

---

### DASH-03 · Ocupação e histórico
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Ocupação da agenda por semana, sobre as horas do `HorarioAtendimento`
- [ ] Faturamento nos últimos 12 meses
- [ ] Ticket médio por paciente
- [ ] Gráficos legíveis no escuro, com rótulo além da cor

---

---

# Épico 8 — Infraestrutura

### INFRA-01 · Banco no Neon
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Endpoint `-pooler`, `CONN_MAX_AGE = 0`, `CONN_HEALTH_CHECKS = True`,
      `DISABLE_SERVER_SIDE_CURSORS = True`
- [ ] Os nomes exatos dos parâmetros conferidos na documentação do Neon
- [ ] A aplicação sobrevive a conexão derrubada por ociosidade

---

---

### INFRA-02 · Deploy no Render
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] WhiteNoise com `CompressedManifestStaticFilesStorage`
- [ ] Build e start automatizados; migrations rodam no deploy
- [ ] Segredos por variável de ambiente, nenhum no repositório
- [ ] `DEBUG = False` e `ALLOWED_HOSTS` corretos

---

---

### INFRA-03 · Cron do Render
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Ao menos um cron configurado, chamando management command
- [ ] Command falho registra erro visível e sai com código diferente de zero
- [ ] Rodar duas vezes no mesmo dia não duplica nada

> Serve AGD-04 (estender recorrência) e FIN-03 (mensalidade). É a única
> infraestrutura assíncrona do R1.

---

---

### INFRA-04 · Testes e CI
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Django test runner configurado, com fábricas de dados
- [ ] Pipeline roda os testes a cada push
- [ ] O pipeline **falha** se FUND-05 quebrar

---

---

## Calendário sem OAuth (P29 e P30)

> Trilha **independente** do épico do Google Agenda. Não usa OAuth, não depende
> da verificação (GOOG-00) e por isso pode entrar no piloto. Atende a agenda do
> **paciente**, que OAuth nunca alcança, porque ele não tem conta no sistema.
> Riscos em `complicacoes.md` G17 a G20.

### CAL-01 · Botão "adicionar ao Google Agenda" na consulta
**Estado:** ✅ pronta

**Como** psicólogo, **quero** um botão em cada consulta que abra o Google Agenda
já preenchido, **para** não digitar a sessão duas vezes.

Critérios de aceite:
- [ ] Link no formato `calendar.google.com/calendar/r/eventedit`
- [ ] `dates` em **hora local sem `Z`** (`20260825T150000/20260825T160000`) com
      `ctz=America/Sao_Paulo` — nunca converter para UTC à mão
- [ ] **Sem** o segmento `u/0` (G19)
- [ ] Todos os parâmetros codificados para URL
- [ ] Título segue o formato configurado pelo psicólogo (G13), padrão discreto
- [ ] Teste cobre sessão de 50 min que cruza a hora cheia

---

---

### CAL-02 · Arquivo `.ics` da sessão
**Estado:** ✅ pronta — falta o teste manual nos três clientes

**Como** paciente, **quero** um anexo que funcione no meu calendário, **para**
não depender de eu usar Google.

Critérios de aceite:
- [ ] `.ics` válido em RFC 5545, com bloco `VTIMEZONE` correto (G17)
- [ ] Verificado à mão em Google Agenda, Apple Calendar e Outlook — os três
- [ ] `UID` estável por sessão e `SEQUENCE` incrementado a cada alteração
- [ ] Remarcar a sessão **atualiza** o evento; não cria duplicata
- [ ] Cancelar a sessão envia `METHOD:CANCEL`
- [ ] Recorrência vai como `RRULE`: um arquivo cobre a série, não um por sessão

---

---

### CAL-03 · E-mail de confirmação de consulta
**Estado:** ✅ pronta — falta SPF/DKIM/DMARC (F-g)

**Como** psicólogo, **quero** que paciente e eu recebamos a confirmação por
e-mail, **para** ninguém esquecer o horário.

Critérios de aceite:
- [ ] Enviado ao **paciente e ao psicólogo**, ligado por padrão (P30)
- [ ] `Paciente.email` é opcional (`blank=True`): sem e-mail, **não envia e não
      quebra** — a interface mostra por que não enviou
- [ ] Paciente **menor de 18**: envia ao `ResponsavelLegal`, não ao menor
- [ ] `reply-to` é o e-mail do psicólogo — resposta de paciente pedindo
      remarcação **não** pode morrer no `suporte@`
- [ ] Corpo traz botão do CAL-01 e anexo do CAL-02
- [ ] Falha de SMTP não impede a consulta de ser salva
- [ ] Bounce não derruba o job nem repete envio infinitamente

---

---

### CAL-04 · Recorrência em um e-mail só
**Estado:** ✅ pronta

**Como** paciente semanal, **quero** receber as sessões do mês de uma vez,
**para** não ter a caixa de entrada inundada.

Critérios de aceite:
- [ ] Um e-mail por competência mensal, com `.ics` contendo `RRULE`
- [ ] **Não** envia um e-mail por sessão da série
- [ ] Disparado pelo cron mensal que já existe (P6), não por fila
- [ ] Reenvio do mesmo mês não duplica evento no calendário do paciente

---

---

## Google Agenda — calendário compartilhado (P31)

> **Desenho novo.** Não usa OAuth do psicólogo, não depende de verificação, e por
> isso **pode entrar no piloto** — o que a N2 tinha adiado. Nós criamos um
> calendário por psicólogo numa conta nossa e compartilhamos com ele; ele vê no
> Google Agenda dele com um interruptor, como no Psicomanager.
>
> Riscos em `complicacoes.md` parte 1, com o aviso do topo: G1–G7 não se aplicam
> mais; G21–G24 são as novas. Decisões pendentes: P32 a P36 em `perguntas.md`.

### GCAL-01 · Identidade Google e criação do calendário
**Estado:** ✅ pronta

> **P32:** conta **Google Workspace dedicada** (`agenda@allos.com.br`), não
> service account. **P33:** um calendário por psicólogo.

**Como** time, **queremos** uma conta Google que crie e possua um calendário por
psicólogo, **para** que a agenda dele exista fora do nosso sistema sem ele nos
autorizar nada.

Critérios de aceite:
- [x] Um calendário por psicólogo, criado no provisionamento da conta (P33)
- [x] Nome do calendário identifica o produto, não o paciente
- [x] `calendar_id` guardado no `Psicologo`; criação é idempotente
- [x] Falha na criação **não** impede a conta de ser usada — a agenda interna
      funciona sozinha
- [x] Credencial da conta dona fora do código e fora do admin
- [x] Alerta antes de o token da conta dona expirar (G22) —
      `manage.py verificar_google`, cron diário, sai com erro para o Render
      alertar

---

---

### GCAL-02 · Compartilhar com o psicólogo
**Estado:** ✅ pronta — o texto da tela assume que o convite exige um clique
(G21); confirmar **F-b** e ajustar a frase se o Google se comportar diferente

> **P34:** papel `reader`. Ele não remarca arrastando no Google; entra no
> sistema.

**Como** psicólogo, **quero** ver minhas consultas no meu Google Agenda, **para**
não manter duas agendas.

Critérios de aceite:
- [x] ACL criada com papel `reader` (P34)
- [ ] Tela de configurações mostra o estado do compartilhamento
- [ ] Botão **reenviar convite**, que resolve tanto "não aceitei" quanto
      "removi sem querer" (G21, G24)
- [ ] Não promete detectar que ele removeu o calendário — não temos como

---

---

### GCAL-03 · Espelhar sessão no calendário
**Estado:** ✅ pronta

**Como** psicólogo, **quero** que criar, remarcar e cancelar no sistema reflita no
Google, **para** confiar no que vejo no celular.

Critérios de aceite:
- [ ] Criar sessão cria evento; remarcar move; cancelar remove ou marca
- [ ] `google_event_id` guardado por sessão; escrita idempotente
- [x] ~~Sessão recorrente vira série, não N eventos soltos~~ — **critério
      corrigido**: é **um evento por sessão**. A P12 materializa cada
      ocorrência como `Sessao` própria para permitir remarcar uma semana sem
      tocar nas outras; série com `RRULE` no Google desmontaria no primeiro
      remarque, virando exceção de recorrência a reconciliar com a nossa. Um
      evento por sessão espelha o modelo de dados como ele é.
- [ ] Fuso convertido numa camada só, com teste de evento no horário de verão
      (G10)
- [ ] Falha na API **não** impede a sessão de ser salva; fica pendente e o cron
      reprocessa (P6)
- [ ] Título discreto por padrão (`Consulta — 15h`), sem nome de paciente (P36)
- [ ] Psicólogo pode editar o formato do título nas preferências do consultório
- [ ] Apagar evento no Google **não** apaga sessão nem conta a receber (G11)

---

---

### GCAL-04 · Encerramento da conta
**Estado:** ✅ pronta — confirmar F-c contra a API real

> **P35:** transferir a posse do calendário para o psicólogo. Se a transferência
> falhar, revogar ACL e apagar após prazo, avisando por e-mail. Responde a parte
> de agenda do N6, que decidiu "transição de dados + exclusão a pedido".

Critérios de aceite:
- [ ] Posse (`owner`) transferida para a conta Google dele
- [ ] Fallback: revoga ACL e apaga após prazo definido, com aviso prévio
- [ ] Psicólogo avisado por e-mail antes de qualquer remoção
- [ ] Responde a parte de agenda do N6

---

---

### GCAL-05 · Operação em lote com throttle
**Estado:** ✅ pronta

> Só importa em migração e backfill, mas é onde a quota estoura (G23).

Critérios de aceite:
- [ ] Recriar calendários de toda a base respeita limite por minuto
- [ ] Backoff exponencial em 403 e 429
- [ ] Interrompível e retomável sem duplicar evento

---

---

## Livro caixa e previsão de imposto (conta PF)

> Atende o item do briefing original que faltava: **previsão de impostos**. É a
> única função fiscal que serve ao psicólogo **PF** — a maioria da base e o
> tier gratuito — e a única que não depende de terceiro: sem API, sem
> fornecedor, sem outro time. Ver `complicacoes.md` C10, que apontou justamente
> esta metade do fiscal como a de baixo risco e alto valor.

### PF-01 · Tabela do IRPF como dado versionado
**Estado:** ✅ pronta

**Como** time, **queremos** a tabela progressiva no banco e não no código,
**para** que a virada do ano não quebre o cálculo em silêncio (C5).

Critérios de aceite:
- [x] `TabelaIRPF` por ano-calendário, com dedução por dependente e a fonte
- [x] `FaixaIRPF` com limite, alíquota e parcela a deduzir; última faixa sem teto
- [x] Migração de dados carrega 2026 (Lei 15.270/2025), conferida em duas fontes
- [x] Teste verifica a **consistência interna** nos pontos de virada, calculando
      pelas duas faixas adjacentes em vez de comparar com constante digitada
- [x] Ano sem tabela usa a anterior **e avisa**; sem tabela nenhuma não estoura
- [x] Editável no admin, inclusive o interruptor do redutor

---

---

### PF-02 · Livro caixa
**Estado:** ✅ pronta

**Como** psicólogo PF, **quero** que minhas despesas dedutíveis abatam a base do
imposto, **para** não recolher sobre dinheiro que não foi lucro.

Critérios de aceite:
- [x] Receita em **regime de caixa** (`Recebimento`), nunca `ContaAReceber`
- [x] Estorno sai da conta
- [x] Só categoria marcada como dedutível entra — o sistema sugere, ele confirma
- [x] Dedução **limitada ao rendimento do mês**
- [x] Excedente **transportado** para os meses seguintes, até dezembro
- [x] Sobra de dezembro **não** passa para o ano seguinte, e a tela avisa
- [x] Apurar um mês isolado considera os meses anteriores do mesmo ano

---

---

### PF-03 · Previsão do imposto e prazo do DARF
**Estado:** ✅ pronta

Critérios de aceite:
- [x] Deduções pessoais do perfil: dependentes, INSS próprio, pensão
- [x] INSS deduz da base e **não** entra no livro caixa — seria dedução dupla
- [x] Vencimento: último dia útil do mês seguinte, descontando fim de semana e
      feriado fixo; código 0190
- [x] A tela **informa o prazo e alerta**, sem calcular multa e juros (C6)
- [x] Redutor da Lei 15.270/2025 implementado e **desligado por padrão** —
      ver a ressalva abaixo
- [x] A tela diz que é **estimativa**, não apuração, e que a responsabilidade é
      do psicólogo e do contador dele (C7)

> **A ressalva que precisa de decisão de negócio:** as fontes divergem sobre o
> redutor valer para o carnê-leão do autônomo. Está implementado e desligado,
> porque supor que vale e errar faz o cliente recolher **a menos** e pagar
> multa; supor que não vale e errar só faz ele reservar dinheiro a mais. Ligar
> é um campo no admin. Ver F-k em `perguntas.md`.

---

---

## Notificações

> Nasce de um defeito encontrado na topbar: o sino tinha o contador **`05`
> fixo no template** e o `aria-label` dizia "5 não lidas". Todo psicólogo via
> cinco notificações que não existiam, e clicar não abria nada. O número e o
> botão de vídeo já foram removidos; esta trilha é o que põe o sino para
> funcionar de verdade.

### NOT-01 · Tirar o que mente da topbar
**Estado:** ✅ pronta

**Como** psicólogo, **quero** que a interface não afirme coisa falsa, **para**
poder confiar no que ela mostra.

Critérios de aceite:
- [x] O contador fixo `05` saiu, e o `aria-label` deixou de anunciar não-lidas
- [x] O botão de vídeo saiu — o produto não faz teleatendimento
- [x] O ícone `video` **continua** em `icone.html`: ele marca sessão online no
      painel, na grade e no histórico, e apagá-lo quebraria as três telas
- [x] O sino permanece, sem número, à espera da NOT-02

> Um badge que mente é pior que badge nenhum: treina a pessoa a ignorar o sino,
> e quando ele passar a funcionar ela já não olha mais.

---

### NOT-02 · Notificações derivadas do estado, com dispensa
**Estado:** ✅ pronta

**Como** psicólogo, **quero** ver num lugar só o que precisa da minha atenção,
**para** não descobrir tarde que uma nota foi rejeitada ou que a agenda parou
de sincronizar.

**A decisão de desenho, e o motivo:** a notificação é **derivada do estado
atual**, não um registro gravado quando o evento acontece. Uma tabela
`Notificacao` alimentada por evento parece mais simples e mente com o tempo —
a nota fiscal foi rejeitada e depois corrigida, mas o aviso continua lá; a
sincronização voltou, e o alerta persiste. Derivar garante que o sino **nunca**
mostre algo que já não é verdade, que é exatamente o defeito da NOT-01 em outra
forma.

O que se persiste é só a **dispensa**: `(psicologo, chave, dispensado_em)`.
Assim o contador é sempre real e o psicólogo ainda consegue silenciar um item
que ele decidiu não tratar agora. A chave precisa ser estável e específica
(`nfse-rejeitada-<id>`, e não `nfse-rejeitada`), senão dispensar um aviso
esconde o próximo.

Critérios de aceite:
- [x] `chave` estável por item, para a dispensa não vazar para outro
- [x] Sinal que voltou ao normal **desaparece sozinho**, sem precisar de nada
- [x] Item dispensado que **muda de estado** reaparece
- [x] Contador reflete só o não dispensado; zero não mostra badge
- [x] Uma consulta só por tipo de sinal — `assertNumQueries` cobre
- [x] Escopo por psicólogo, coberto pelo teste de guarda (FUND-05)

**Sinais, todos derivados de dado que já existe hoje:**

| Sinal | De onde sai | Por que importa |
|---|---|---|
| Sessões sem frequência pontuada | `Sessao.status='agendada'` no passado | Já é pendência do painel |
| Pacientes na lista de espera | `Paciente.em_espera()` | Já é pendência do painel |
| Contas vencidas | `ContaAReceber.vencidas()` | Dinheiro parado |
| **Agenda dessincronizada** | `Sessao.google_pendente` acumulado | G24: ele não tem como saber que parou |
| **Convite do calendário não aceito** | `google_calendar_id` sem aceite | G21: some do lado dele em silêncio |
| **Nota fiscal rejeitada** | `DocumentoFiscal.situacao='rejeitada'` | Obrigação legal dele não cumprida |
| **DARF vencendo** | `servicos_irpf` + `vencimento_do_darf` | C6: a dor real é esquecer o prazo |
| Cadastro fiscal incompleto | `PerfilFiscal.campos_faltando()` | Trava a emissão sem dizer por quê |

> Os dois primeiros já aparecem em `painel/_pendencias`. A NOT-02 **absorve
> aquela função** em vez de duplicar a regra: dois lugares calculando "o que
> está pendente" divergem na primeira mudança.

---

> **Como ficou.** Regra em `painel/notificacoes.py`, dispensa em
> `contas.DispensaDeNotificacao`. Sete sinais, em ordem de urgência: agenda
> dessincronizada há mais de 2 h, nota rejeitada (uma por nota), DARF do mês
> anterior a 10 dias ou menos do vencimento (urgente nos últimos 3), cadastro PJ
> incompleto, contas vencidas, sessões sem pontuar em 45 dias e lista de espera.
>
> **Um sinal da tabela original ficou de fora:** convite do calendário não
> aceito. Compartilhar não diz se ele aceitou, e não lemos a lista de
> calendários dele (G21, G24). O aviso tocaria para sempre, inclusive para quem
> aceitou no primeiro dia — o `05` falso de volta.
>
> A tela de abertura passou a usar a mesma função. Ela mostra também o que foi
> dispensado: dispensar silencia o sino, não resolve a pendência.

---

### NOT-03 · O painel do sino
**Estado:** ✅ pronta

**Como** psicólogo, **quero** que clicar no sino abra a lista, **para** ir
direto ao que precisa ser resolvido.

Critérios de aceite:
- [x] Clicar abre; clicar fora e `Esc` fecham (o padrão que a busca já usa)
- [x] Cada item leva à tela onde se resolve o problema, não a uma tela de aviso
- [x] Estado vazio com texto honesto — "nada pendente", não painel em branco
- [x] Botão de dispensar por item
- [x] Navegável por teclado, com `aria-expanded` no botão
- [x] Sem framework novo: Alpine.js por CDN, como no resto do projeto

> A busca da topbar já resolve abrir/fechar/`Esc` com Alpine. Reaproveitar o
> padrão dela, em vez de inventar outro, é o que mantém a topbar coerente.

---

> **Como ficou.** Painel na própria topbar, com o padrão da busca (Alpine,
> clicar fora e `Esc` fecham). Carrega por `fetch` em `/notificacoes/` e não por
> context processor, que rodaria as consultas em toda página do sistema.
> Recarrega ao abrir, porque a página pode estar aberta há horas. Itens urgentes
> ganham uma faixa lateral.
>
> **Ressalva:** nota rejeitada leva para "Dados fiscais", porque ainda não
> existe tela de notas emitidas. É o lugar mais próximo de resolver, não o
> ideal.

---

---

## Conta PJ e NFS-e

> Governado por `complicacoes.md` parte 3. Decorre de P24. **Nada entra em
> sprint.** A parte 2 do `complicacoes.md` cobre o psicólogo PF (Receita Saúde,
> Carnê-Leão); esta trilha cobre o PJ, que é motor tributário diferente.

### PJ-00 · Natureza da conta e perfil fiscal
**Estado:** ✅ pronta

> **P37** decidiu: PF/PJ é natureza da conta, não plano. `PerfilFiscal` entra no
> modelo agora; `Plano` e `Funcionalidade` continuam fora. O gate nasce como
> `psicologo.pode(chave)` **e** `consumir(chave, n)` — cota é número, não
> booleano (ver `historico.md` seção 8). No piloto, `consumir` sempre autoriza.

> Como psicólogo, quero registrar se atendo como PF ou PJ, para que o sistema me
> mostre a apuração certa e libere o módulo fiscal correspondente.

Critérios de aceite (quando destravar):
- [ ] `PerfilFiscal` com `regime` (PF/PJ) e `vigencia_inicio` / `vigencia_fim`
- [ ] Nunca existe mais de um perfil vigente na mesma data
- [ ] Upgrade PF→PJ **encerra** o perfil PF e **abre** o PJ; não faz `UPDATE`
- [ ] Documento fiscal resolve o perfil pela **data de competência**, não por
      `psicologo.perfil_atual`
- [ ] Teste do caso "PF de janeiro a junho, PJ de julho a dezembro": o painel
      mostra Carnê-Leão no primeiro semestre e DAS no segundo, no mesmo ano

- [ ] `psicologo.pode('nfse')` responde pela natureza da conta, sem tabela `Plano`
- [ ] `consumir(chave, n)` existe e sempre autoriza no piloto

> Por que entra agora: é barato agora e caro depois. Ver `complicacoes.md` F8. O
> resto desta trilha (PJ-01..04) pode esperar sem custo; isto não.

---

---

### PJ-01 · Assistente de habilitação fiscal
**Estado:** ✅ pronta — falta confirmar cobertura municipal do fornecedor (F-e)

> Como psicólogo PJ, quero ser guiado até conseguir emitir a primeira nota, para
> não descobrir que falta documento na hora de cobrar um paciente.

Critérios de aceite:
- [ ] Coleta CNPJ, inscrição municipal, regime tributário, código de serviço
      municipal e alíquota de ISS
- [ ] Valida se o município do psicólogo é coberto pelo fornecedor (F9)
- [ ] Certificado A1 vai para o fornecedor, **nunca** para o nosso banco (F5)
- [ ] O módulo só destrava após **emissão de teste em homologação** bem-sucedida
- [ ] Texto em português para quem não sabe o que é inscrição municipal

---

---

### PJ-02 · Emitir NFS-e
**Estado:** ✅ pronta — o adapter da NFE.io nunca falou com a API real

> Como psicólogo PJ, quero emitir a nota do mês de um paciente, para cumprir a
> obrigação sem sair do sistema.

Critérios de aceite:
- [ ] `DocumentoFiscal` é persistido **antes** da chamada, com referência nossa
- [ ] Timeout de rede **não** duplica nota: o retry consulta pela referência (F3)
- [ ] Estados: `rascunho → enfileirado → processando → autorizada | rejeitada |
      cancelada | substituida`
- [ ] Bloco tributário vem do `PerfilFiscal`, nunca de constante (F4)
- [ ] Discriminação é template travado, sem campo livre (F7)
- [ ] Payload enviado fica gravado para suporte
- [ ] XML e PDF guardados no nosso storage, não só o link do fornecedor
- [ ] Uma nota por paciente por competência mensal (P28)
- [ ] Consumo debitado da cota do plano (P27); excedente registrado

---

---

### PJ-03 · Adapter de fornecedor
**Estado:** ✅ pronta

> Como time, queremos trocar de fornecedor por configuração, porque fornecedor
> fiscal morre com 90 dias de aviso (F2).

Critérios de aceite:
- [ ] Nenhum model, view ou serviço do `financeiro` importa `requests`
- [ ] Interface única: `emitir`, `consultar`, `cancelar`, `pdf`, `xml`
- [ ] Adapter falso para desenvolvimento e teste; a suíte **nunca** chama a API
      real
- [ ] Trocar de fornecedor não toca em model nem em migration
- [ ] Teste de arquitetura (`core/tests/test_arquitetura.py`) cobre a proibição
      de import

---

---

### PJ-04 · Reconciliação e cancelamento
**Estado:** ✅ pronta

Critérios de aceite:
- [ ] Cron consulta os `processando` e atualiza (P6 decidiu cron, não fila)
- [ ] Nota cancelada fora do sistema é detectada na reconciliação
- [ ] Cancelamento respeita o prazo do município e explica quando não é possível

---
---

# Épico — Prontuário por áudio e Configurações (P40, P41)

> Concluído em 27/09/2026. As razões estão em `historico.md` (P40, P41). Os
> freios que **seguem abertos** — F-q (base legal para mandar áudio à OpenAI),
> PRO-06 (retenção/auditoria) e PRO-07 (criptografia) — continuam em
> `demandas.md`: a feature roda só com dados fictícios até fecharem.

### NAV-01 · Novo menu com Prontuário e Configurações
**Estado:** ✅ pronta

Critérios de aceite:
- [x] Sai Marketing e "Meu consultório" como item próprio
- [x] Entra Prontuário depois de Pacientes; Configurações destacada no rodapé
- [x] `contas/tests/test_acesso.py` cobre o menu (sem link morto, sem Marketing)

---

### PRO-01 · Transcrição pela API da OpenAI
**Estado:** ✅ pronta

Critérios de aceite:
- [x] Adapter (`prontuario/ia.py`) com cliente falso default; a suíte nunca fala
      com a OpenAI
- [x] Áudio recebido, transcrito e **descartado na mesma requisição** — nunca
      persiste
- [x] Sem `OPENAI_API_KEY`, cai no modo demonstrativo com aviso
- [ ] F-q (base legal/contrato/consentimento) antes de uso com paciente real

---

### PRO-02 · App `prontuario` e os models
**Estado:** ✅ pronta

Critérios de aceite:
- [x] `test_arquitetura.py` cobre `prontuario` (`pacientes ← prontuario`)
- [x] `ModeloDoPsicologo`; manager exige `.do(psicologo)`
- [x] `UniqueConstraint(paciente, numero_sessao)`; `PROTECT` no Paciente
- [x] `FichaClinica` OneToOne com `Paciente`
- [x] Guarda FUND-05 (registro de um psicólogo invisível a outro)
- [x] Nenhuma linha importada de `referencia/`

---

### PRO-03 · As cinco perguntas
**Estado:** ✅ pronta

Critérios de aceite:
- [x] Responder em texto, com a orientação de cada pergunta visível
- [x] Parar no meio e retomar depois
- [x] Rascunho não aparece como prontuário em listagem
- [x] Áudio por pergunta via OpenAI; nome do cliente descartado; áudio descartado

---

### PRO-04 · Síntese: prontuário oficial e notas privativas
**Estado:** ✅ pronta

Critérios de aceite:
- [x] OpenAI `gpt-4o` com o `SYSTEM_PROMPT` do CFP; cliente falso em teste
- [x] Chave só de ambiente; sem chave, modo demonstrativo diz qual modelo respondeu
- [x] `evolucao` e `notas_privativas` em campos separados
- [x] O psicólogo edita antes de assinar; assinado congela
- [ ] F-q antes de enviar dado real à OpenAI

---

### PRO-05 · Exportação em PDF e DOCX
**Estado:** ✅ pronta

Critérios de aceite:
- [x] Documento montado a cada download, do texto salvo
- [x] Notas privativas baixam separadas, sem assinatura
- [x] Nunca um arquivo com evolução e notas juntas
- [x] `reportlab` e `python-docx` no `requirements.txt` com versão presa

---

### CFG-01 · Configurações como hub com abas
**Estado:** ✅ pronta

Critérios de aceite:
- [x] Abas: Perfil, Atendimento, Google Agenda, Horários
- [x] Conteúdo do consultório migrado sem perder campo nem a lógica de horários
- [x] Rota antiga `consultorio` redireciona para `configuracao`
- [x] Campo abordagem teórica no perfil, usado na síntese (PRO-04)
- [x] Sem campo de chave OpenAI (credencial só de ambiente)

---
