# Complicações conhecidas

Registro de riscos técnicos e de produto levantados na fase de planejamento, com
o que fazer sobre cada um. Cobre **Google Agenda**, que está no escopo atual,
**Carnê-Leão / Receita Saúde** (parte 2) e **NFS-e da conta PJ** (parte 3), que
ficam para depois. A parte de áudio e prontuário não entra aqui, por ser de outro
time.

Cada item tem uma severidade:

- **Bloqueante** — impede o lançamento se não for resolvido
- **Grave** — quebra em produção, com perda de dado ou de confiança do cliente
- **Atenção** — custa retrabalho ou desgaste se ignorado

---

# Parte 1 — Google Agenda

> **Leia isto antes de usar esta parte.** A **P31** (05/09/2026) trocou o desenho:
> saiu OAuth na conta do psicólogo, entrou **calendário nosso compartilhado com
> ele**, no modelo do Psicomanager. Isso **neutraliza G1 a G7** — não porque
> foram resolvidas, mas porque o mecanismo que as produzia deixou de existir.
>
> | Item | Situação com a P31 |
> |---|---|
> | G1 verificação | **Não se aplica.** Ele não nos autoriza; nós damos acesso a ele |
> | G2 loop de eco | **Não se aplica.** Só nós escrevemos |
> | G3 conflito | **Não se aplica.** Compartilhamento é `reader` (P34) |
> | G4 `syncToken` / 410 | **Não se aplica.** Não lemos a agenda dele |
> | G5 canais de push | **Não se aplica** |
> | G6 webhook validado | **Não se aplica** |
> | G7 revogação silenciosa | Vira "ele removeu o calendário da lista" — ver G24 |
> | G8 a G15 | **Continuam valendo**, com ajustes |
> | G16 a G20 | Trilha sem OAuth (paciente), inalterada |
> | G21 a G24 | **Novas**, específicas do calendário compartilhado |
>
> O registro abaixo fica preservado: se um dia a leitura da agenda pessoal do
> psicólogo voltar ao escopo, tudo volta a valer de uma vez.

## G1. Verificação do app no Google é caminho crítico — **Bloqueante**

O escopo do Google Calendar é classificado como *sensitive*. Enquanto o projeto
OAuth estiver com status **"Testing"**:

- o **refresh token expira em 7 dias**
- há **teto de 100 usuários**
- o usuário vê tela de aviso de app não verificado

Na prática, isso significa que **o psicólogo teria que reconectar a agenda toda
semana**. O produto não existe nessas condições.

Para publicar, o Google exige: página inicial pública, política de privacidade
publicada e acessível, verificação de posse do domínio (Search Console), e vídeo
demonstrando o fluxo de consentimento e o uso de cada escopo. **A revisão leva
semanas** e pode voltar com pedidos de ajuste.

**O que fazer:** iniciar o processo de verificação assim que o fluxo de OAuth
estiver funcionando em desenvolvimento — não no fim do projeto. Definir agora
quem é o responsável por conduzir isso, porque exige domínio, site e texto
jurídico, não código.

## G2. Loop de eco na sincronização bidirecional — **Grave**

Nós escrevemos um evento no Google → o Google notifica nossa aplicação → nós
tratamos como mudança externa e escrevemos de novo → o Google notifica de novo.

É a falha clássica de sincronia bidirecional, e ela não aparece em teste manual —
aparece quando há volume, consumindo quota e corrompendo dados.

**O que fazer:** guardar `etag` e origem da última escrita (`local` ou `google`)
e descartar notificação cuja versão nós mesmos acabamos de produzir. É por isso
que o modelo de dados tem `VinculoGoogle` como tabela separada, e não um
`google_event_id` solto na `Sessao`.

## G3. Resolução de conflito não está definida — **Grave**

O psicólogo remarca a sessão no nosso sistema às 14h02; a secretária move o mesmo
evento no Google às 14h03. Quem ganha?

Sem uma regra explícita, ganha quem escreveu por último e o outro lado perde o
dado **em silêncio** — que é a pior forma de perder dado.

**O que fazer:** escolher uma política e documentá-la — "o Google é a fonte da
verdade para horário", ou "o nosso sistema é a fonte da verdade e o Google é
espelho", ou detectar divergência e pedir que o usuário decida. A terceira é a
mais honesta e a mais cara.

## G4. `syncToken` pode ser invalidado a qualquer momento — **Grave**

A sincronia incremental usa `events.list` com `syncToken`. O Google pode
invalidá-lo e responder **HTTP 410 (Gone)**, obrigando a um *full resync*.

Se o full resync não for idempotente, ele **duplica todas as sessões** do
psicólogo.

**O que fazer:** tratar 410 explicitamente; garantir que a reconciliação case por
`google_event_id` antes de criar qualquer registro; testar o cenário de propósito.

## G5. Canais de push expiram e precisam ser renovados — **Grave**

`events.watch` cria um canal de notificação com validade limitada. Quando ele
expira sem renovação, **a sincronização simplesmente para de acontecer**, sem
erro visível: o sistema continua rodando e o psicólogo só descobre quando percebe
que a agenda dele está errada.

Além disso, a notificação **não traz o conteúdo** da mudança — ela só avisa que
algo mudou, e ainda é preciso chamar `events.list`.

**O que fazer:** job de renovação de canal com folga; monitoramento de "última
sincronização bem-sucedida" por psicólogo; e um indicador na interface quando a
agenda estiver dessincronizada. O campo `canal_expira_em` existe para isso.

## G6. O webhook precisa ser público e validado — **Grave**

O push do Google exige endpoint **HTTPS público com certificado válido**. Isso
tem duas consequências:

- influencia a decisão de deploy — o endpoint precisa estar sempre de pé
- **qualquer pessoa na internet pode postar nele.** Sem validação, um terceiro
  dispara sincronizações ou envenena o estado.

**O que fazer:** usar `X-Goog-Channel-Token` com segredo por canal e rejeitar o
que não bater. Nunca confiar no corpo da requisição.

## G7. Revogação é silenciosa — **Grave**

O psicólogo pode revogar o acesso a qualquer momento em `myaccount.google.com`,
sem passar pelo nosso sistema. Nós só descobrimos no próximo `invalid_grant`.

O mesmo vale para troca de senha do Google em algumas situações, e para o app não
verificado (ver G1).

**O que fazer:** o `status` da `ContaGoogle` precisa distinguir `conectada`,
`expirada` e `revogada`, e a interface precisa pedir reconexão de forma visível —
não falhar em silêncio.

## G8. O `refresh_token` só vem na primeira autorização — **Atenção**

O Google só devolve `refresh_token` quando a autorização é feita com
`access_type=offline` **e** `prompt=consent`. Numa segunda autorização sem esses
parâmetros, ele não vem — e se o nosso registro anterior foi perdido, não há como
recuperar sem forçar novo consentimento.

**O que fazer:** sempre pedir com os dois parâmetros; nunca sobrescrever um
`refresh_token` existente com valor vazio.

## G9. Recorrência do Google é mais rica que o nosso modelo — **Grave**

O modelo proposto guarda recorrência como `dia_semana + hora + frequência`. O
Google usa **RRULE**, com série + exceções (`recurringEventId`,
`originalStartTime`).

O caso que quebra: **"o paciente remarcou só a sessão da semana que vem"**. Isso
é uma exceção de série, e não cabe em `dia_semana + hora`. É um caso corriqueiro
em consultório, não uma borda rara.

**O que fazer:** decidir cedo se a `Sessao` é sempre materializada (uma linha por
ocorrência, com a `Recorrencia` servindo só de gerador) ou se é calculada sob
demanda. A primeira opção resolve exceções naturalmente e é a recomendação — mas
exige um job que materializa ocorrências futuras.

## G10. Fuso horário: dois modelos que não conversam — **Grave**

O protótipo trata datas como strings civis sem fuso (`"2026-09-03"`, `"09:00"`)
para evitar erro de hidratação. O Google Calendar usa **RFC 3339 com fuso
explícito**, e distingue evento com horário (`dateTime` + `timeZone`) de evento de
dia inteiro (`date`).

Converter nas bordas erradas produz sessões deslocadas em horas — e o bug aparece
só para quem está em fuso diferente, ou em datas antigas com horário de verão.

**O que fazer:** definir uma única camada de conversão, guardar o timezone do
psicólogo (o campo já existe) e nunca converter em mais de um lugar. Escrever
teste com um evento de dia inteiro e um evento em fuso diferente.

## G11. Exclusão pode cascatear para o financeiro — **Grave**

No Google, evento apagado retorna como `status: cancelled`. Se a nossa regra for
"apagou no Google, apaga a sessão", então **apagar um evento no celular pode
destruir o histórico financeiro vinculado** àquela sessão via
`RecebimentoSessao`.

**O que fazer:** nunca apagar `Sessao` em cascata a partir do Google. Marcar como
cancelada e preservar o vínculo financeiro. Exclusão real, se existir, deve ser
ato deliberado dentro do sistema.

## G12. Nem todo evento do Google é uma sessão — **Atenção**

A agenda pessoal do psicólogo tem dentista, aniversário, reunião. Se tudo virar
`Sessao`, o dashboard financeiro fica errado e a taxa de ocupação também.

**O que fazer:** decidir se a sincronização é de calendário dedicado (o psicólogo
escolhe qual calendário é o de atendimento) ou se eventos externos entram como
`Bloqueio` sem paciente. A segunda é mais simples de usar e é a recomendação.
Definir também o que acontece se o psicólogo tiver vários calendários.

## G13. O que vai escrito no evento do Google — **Atenção**

Se o título do evento no Google for "Sessão — Maria Silva", o nome do paciente
sai do nosso sistema e passa a existir na conta Google do psicólogo, visível para
quem tiver acesso àquele calendário — inclusive alguém com quem ele compartilhe a
agenda.

Isto não é uma questão jurídica a resolver aqui; é uma **decisão de produto**: o
psicólogo pode querer só "Atendimento 14h", ou só as iniciais.

**O que fazer:** tornar o formato do título configurável, com um padrão discreto.

## G14. Desconexão e cancelamento deixam lixo — **Atenção**

Quando o psicólogo desconecta o Google ou cancela a assinatura, o que acontece com
os eventos que já criamos no calendário dele? Ficam? Somem? Viram órfãos?

**O que fazer:** definir a regra antes do lançamento. Apagar em massa a agenda de
alguém é irreversível e gera suporte; deixar tudo também incomoda. A saída usual é
deixar os eventos e apenas desvincular.

## G15. Quotas e limites da API — **Atenção**

Com 30 psicólogos o volume é baixo, mas um full resync (G4) de todos ao mesmo
tempo, ou um loop de eco (G2), consome quota rápido. Estouro de quota se manifesta
como sincronização parada.

**O que fazer:** backoff exponencial em 403/429, fila com concorrência limitada, e
não disparar resync de todos os tenants no mesmo minuto.

---

## G21. O calendário não entra sozinho na lista do psicólogo — **Atenção**

A documentação da API é explícita: compartilhar um calendário **não** o insere na
`CalendarList` do usuário. Fazer isso exigiria `CalendarList: insert()`
**com o token dele** — que, por desenho da P31, não temos.

Na prática o Google envia um e-mail *"fulano compartilhou um calendário com
você"* e ele clica uma vez. Funciona, mas **não é automático**, e um psicólogo
que não clicar vai jurar que a integração está quebrada.

**O que fazer:** tratar como passo explícito do onboarding, com tela mostrando o
estado ("aguardando você aceitar o convite") e opção de reenviar. Confirmar o
comportamento real com duas contas antes de escrever a tela — item F-b em
`perguntas.md`.

## G22. Nossa conta Google vira ponto único de falha — **Grave**

Na P31 existe **uma** identidade Google dona de todos os calendários. Se o token
dela expirar, a conta for suspensa ou a senha mudar, **a agenda de toda a base
para ao mesmo tempo** — não de um cliente, de todos.

Com OAuth por psicólogo o dano era isolado por cliente. Aqui é correlacionado.

**O que fazer:** monitorar a validade do token com alerta antes de expirar;
proteger a conta com 2FA e chave de recuperação sob controle da empresa, nunca de
uma pessoa; e ter runbook de reconexão. É o preço que a P31 cobra em troca de
eliminar a verificação.

## G23. Quota concentrada numa conta só — **Atenção**

A quota da Calendar API é por projeto **e por usuário**. Com uma identidade só
escrevendo tudo, o limite por usuário (600 req/min) é compartilhado pela base
inteira. A documentação do Google recomenda explicitamente distribuir a carga
quando se usa service account.

A 50 psicólogos isso é folgado. O risco aparece num **backfill** — recriar
calendários ou reprocessar um mês inteiro de todos de uma vez.

**O que fazer:** operação em lote com throttle e backoff. Não é problema de
regime, é problema de migração.

## G24. Ele pode remover o calendário e achar que quebrou — **Atenção**

O calendário compartilhado aparece na lista dele com um interruptor. Ele pode
desmarcar (some da visão) ou remover (some da lista). Nos dois casos a agenda
"sumiu" do ponto de vista dele, e nós não temos como detectar — não lemos a
`CalendarList` dele.

**O que fazer:** não prometer detecção. Deixar na tela de configurações um estado
"calendário compartilhado com fulano@" e um botão **reenviar convite**, que
resolve os dois casos sem precisar diagnosticar qual foi.

---

## G16. "Só visualizar a agenda" não é mais barato que sincronizar — **Atenção**

Intuição comum e errada: achar que exibir a agenda do Google no nosso painel é
uma versão simplificada da integração, e que criar evento é a parte cara.

É o inverso. O custo está na máquina de OAuth — verificação (semanas), ciclo de
vida do `refresh_token`, revogação silenciosa (G7), `syncToken` e 410 (G4),
canais de push (G5), webhook validado (G6), fuso (G10), recorrência (G9).
**Tudo isso é lado de leitura.** A escrita acrescenta G2, G3, G11 e G13 — cerca
de 25% a mais sobre uma base que já foi paga.

Consequência: **não existe meio-termo barato.** Ou OAuth completo, ou zero OAuth.
Desenhar "link para criar + só ler a agenda" paga a verificação inteira e entrega
menos que a integração completa.

**O que fazer:** quando quiserem reduzir escopo do Google por custo, a redução
que funciona é ir para **zero OAuth** (P29), não para "só leitura".

## G17. `.ics` sem `VTIMEZONE` erra o horário — **Grave**

Arquivo `.ics` gerado sem bloco `VTIMEZONE` correto faz 15:00 de São Paulo virar
15:00 UTC: a consulta aparece três horas errada na agenda do paciente. É o G10
entrando por outra porta, e falha **silenciosamente** — ninguém reclama, a pessoa
só não aparece.

Agrava: o "novo Outlook" passou a validar RFC 5545 com rigor e quebra geradores
que antes funcionavam.

**O que fazer:** teste real em Google Agenda, Apple Calendar e Outlook. Teste
unitário não pega isto.

## G18. Reputação de envio é compartilhada entre todos os psicólogos — **Atenção**

Se o e-mail ao paciente sair do nosso domínio, um psicólogo disparando demais (ou
pacientes marcando como spam) degrada a entrega **para toda a base**.

**O que fazer:** SPF, DKIM e DMARC antes do primeiro envio; tratamento de bounce;
e preferir **um** e-mail com `RRULE` cobrindo a recorrência a vários avulsos.

## G19. `u/0` no link do Google força a primeira conta logada — **Atenção**

O formato `calendar.google.com/calendar/u/0/r/eventedit?...` fixa a **primeira**
conta Google do navegador. Paciente com conta pessoal e corporativa no mesmo
navegador recebe a consulta na conta errada, ou vê erro de permissão.

**O que fazer:** gerar o link **sem** o segmento `u/0`. O Google resolve a conta
ativa sozinho e oferece o seletor quando há mais de uma.

## G20. O e-mail ao paciente é o primeiro envio para fora da base — **Grave**

Até aqui só enviamos e-mail para o próprio psicólogo (recuperação de senha). P30
passa a enviar para **terceiros que não são nossos usuários**, em volume, de
forma automática.

Consequências operacionais, todas anteriores ao primeiro disparo:

- **SPF, DKIM e DMARC** configurados no domínio remetente. Sem isso o e-mail cai
  em spam e a funcionalidade não existe na prática.
- **`reply-to` precisa ser o psicólogo.** `DEFAULT_FROM_EMAIL` hoje é
  `nao-responda@allos.com.br`; o remetente escolhido foi `suporte@`. Paciente
  que responder "preciso remarcar" cai numa caixa que o psicólogo não lê.
- **`Paciente.email` é `blank=True`.** "Ligado por padrão" precisa degradar em
  silêncio quando não há endereço, sem exceção e sem bloquear o agendamento.
- **Menor de idade:** a decisão de produto já exige `ResponsavelLegal` para menor
  de 18. O e-mail da sessão vai para o responsável, não para o menor.
- **Bounce.** E-mail digitado errado não pode derrubar o job mensal do CAL-04.

**O que fazer:** tratar isto como infraestrutura de entrega, não como
`send_mail()`. É a parte do CAL-03 que dá trabalho de verdade.

---

# Parte 2 — Carnê-Leão e Receita Saúde (fora do escopo atual)

## C1. Não existe API oficial — **Bloqueante para a promessa "integrar"**

Nem para emitir o Receita Saúde, nem para escriturar o Carnê-Leão.

- A emissão do Receita Saúde ocorre **só** no app "Meu Imposto de Renda" ou no
  e-CAC, com login gov.br e CRP ativo.
- O **SERPRO Integra Contador**, plataforma oficial de APIs fiscais, cobre apenas
  pessoa jurídica — Simples Nacional, MEI, DCTFWeb, Procurações, Sicalc. **Não
  inclui IRPF pessoa física, Carnê-Leão nem Receita Saúde**, e ainda exige e-CNPJ
  e contrato pago.

**O que fazer:** nunca vender "integração com o Receita Saúde" como se fosse
integração oficial. As duas saídas reais estão em C2 e C3.

## C2. O intermediário (Rebots) é RPA, não integração — **Grave**

A Rebots vende uma API REST de Receita Saúde: sandbox, autenticação JWT, emitir e
cancelar recibo, criar emissor, PDF oficial devolvido por callback. É, até onde a
pesquisa alcançou, a única do mercado.

Os problemas:

- Eles próprios descrevem como **"motor de automação"** — é robô operando o app da
  Receita. **Uma atualização da Receita derruba a integração sem aviso**, e o
  nosso cliente fica sem emitir recibo obrigatório.
- O fluxo de "criar emissor" indica que **a credencial gov.br do psicólogo fica
  com um terceiro**. Credencial gov.br dá acesso a muito mais que recibo — IRPF,
  CNH, benefícios. Isso é uma objeção **comercial**: o psicólogo vai perguntar, e
  é preciso ter resposta.
- **Preço e SLA não são públicos.** Não dá para modelar custo unitário nem
  prometer disponibilidade.

**O que fazer:** se for por esse caminho, exigir contrato com SLA, testar o
comportamento em queda, e ter o caminho C3 como degradação — nunca depender de um
único fornecedor RPA para uma obrigação legal do cliente.

## C3. O CSV funciona, mas tem formato rígido — **Atenção**

O Carnê-Leão Web aceita importação de escrituração por CSV, cobrindo rendimentos,
pagamentos e recibos do Receita Saúde. Regras confirmadas na documentação da
Receita:

- separador `;`
- **máximo 1.000 linhas por arquivo** — exige particionar a competência em vários
  arquivos, e o modelo de dados precisa suportar isso
- data `DD/MM/AAAA`
- valor com vírgula decimal e **sem** separador de milhar
- código de ocupação do psicólogo: **255**
- código de rendimento: **R01.001.001** (trabalho não-assalariado)
- recibo: indicador `"S"`, fonte pagadora `"PF"`, registro profissional (CRP)
  obrigatório quando houver mais de um ativo
- em linha de recibo, os campos de dedução, indicador de CPF ausente, CNPJ e
  retenção devem ficar **vazios**

Uma linha fora do formato faz a Receita rejeitar a importação, e a mensagem de
erro dela não é amigável.

**O que fazer:** validar o arquivo do nosso lado antes de entregar ao usuário, com
mensagens em português apontando a linha e o campo.

## C4. Risco de contagem dobrada da receita — **Grave, e o menos óbvio**

Recibos emitidos no Receita Saúde **já entram sozinhos** no Carnê-Leão Web. Se o
nosso sistema também exportar esses mesmos recebimentos no CSV, **a receita do
psicólogo é lançada duas vezes** — ele paga imposto a mais, ou cai em malha.

**O que fazer:** antes de construir qualquer coisa, confirmar o comportamento real
numa conta de teste. Provavelmente o CSV deve exportar apenas o que **não** veio do
Receita Saúde (recebimentos sem recibo emitido) mais as **despesas** dedutíveis. O
modelo precisa saber distinguir os dois casos.

## C5. O leiaute e as alíquotas mudam todo ano — **Atenção**

O leiaute do arquivo e os códigos são publicados por ano-calendário. E a tabela
progressiva mudou: a **Lei 15.270/2025** alterou o IRPF mensal a partir de 2026,
com isenção até R$ 5.000 e faixa de redução decrescente até R$ 7.350.

Cálculo fiscal com tabela fixa no código quebra silenciosamente na virada do ano —
e o erro só aparece no bolso do cliente.

**O que fazer:** tabela progressiva versionada por vigência no banco, nunca
constante no código. Mesma coisa para os códigos de rendimento e ocupação.

## C6. O DARF tem regra de vencimento, multa e juros — **Atenção**

Vencimento: **último dia útil do mês seguinte** ao recebimento, com **código
0190**. Em atraso: multa de mora de **0,33% por dia, limitada a 20%**, mais juros
pela **Selic acumulada + 1%** no mês do pagamento.

"Último dia útil" depende de feriado nacional — e a Selic é externa e mensal.

**O que fazer:** decidir se o produto **calcula** o valor com multa e juros
(precisa de calendário de feriados e série da Selic, ambos manutenção contínua) ou
apenas **informa o vencimento e alerta**. A segunda é muito mais barata e cobre a
dor real, que é esquecer o prazo.

## C7. Deduzir errado é risco fiscal do cliente com o nosso nome na tela — **Grave**

Nem toda despesa é dedutível no livro caixa do autônomo. Aluguel do consultório,
água, luz e telefone do consultório, anuidade do CRP, material e salário de
secretária entram; despesa pessoal, não. A separação nem sempre é óbvia — sala
alugada dentro de casa, celular usado para os dois fins.

Se o sistema categorizar como dedutível o que não é, o prejuízo é do psicólogo e a
culpa percebida é nossa.

**O que fazer:** o sistema **sugere**, o usuário confirma; deixar claro na
interface que a responsabilidade final é dele e do contador; e não usar linguagem
que soe como consultoria tributária.

## C8. Recibo pode ser cancelado em até 10 dias — **Atenção**

O Receita Saúde permite cancelar um recibo emitido dentro de 10 dias. Se o
cancelamento acontecer fora do nosso sistema (direto no app da Receita), nosso
estado fica errado.

**O que fazer:** prever reconciliação, e não tratar "recibo emitido" como estado
final e imutável.

## C9. O módulo fiscal só serve para PF — **Atenção**

Receita Saúde é obrigatório para profissionais de saúde atuando como **pessoa
física**. Quem atende com CNPJ usa **DMED**, que é um fluxo completamente
diferente.

Se um assinante abrir CNPJ — movimento comum quando o consultório cresce — o
módulo fiscal deixa de servir para ele, e ele pode cancelar a assinatura por isso.

**O que fazer:** capturar no cadastro se o psicólogo atende como PF ou PJ, e
condicionar o módulo. Registrar como pergunta de negócio se o produto pretende
atender PJ um dia.

## C10. A oportunidade que a pesquisa revelou

Não é uma complicação, mas define onde investir.

Como o Receita Saúde é obrigatório e seus recibos já caem sozinhos no Carnê-Leão,
**o lado das receitas o governo já resolveu**. O que ninguém resolve para o
psicólogo é o **livro caixa de despesas dedutíveis** — aluguel de sala, CRP,
supervisão, contador, água/luz, material — mais a conciliação e a previsão do
DARF.

Ou seja: o esforço de emitir recibo via terceiro (C2) tem alto risco e baixo
diferencial, enquanto o controle de despesas tem baixo risco e alto valor. Isso
sugere qual metade do módulo fiscal fazer primeiro, quando ele entrar.

---

## Fontes

- [CFP — Receita Saúde obrigatório para psicólogos](https://site.cfp.org.br/psicologas-e-psicologos-que-atendam-como-pessoa-fisica-terao-que-emitir-recibo-digital-pelo-receita-saude-a-partir-de-1o-de-janeiro/)
- [Receita Federal — Manual do Carnê-Leão](https://www.gov.br/receitafederal/pt-br/assuntos/meu-imposto-de-renda/pagamento/carne-leao/manual)
- [Receita Federal — Formato do arquivo de Escrituração](https://www.gov.br/receitafederal/pt-br/assuntos/meu-imposto-de-renda/pagamento/carne-leao/manual/formato-arquivo)
- [SERPRO — Integra Contador](https://apicenter.estaleiro.serpro.gov.br/documentacao/api-integra-contador/pt/integra_contador/)
- [Rebots — API Receita Saúde](https://rebots.com.br/api-receita-saude)
- [Google — Sensitive scope verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/sensitive-scope-verification)
- [Google — Using OAuth 2.0 to Access Google APIs](https://developers.google.com/identity/protocols/oauth2)
- [Google Calendar — Troubleshoot authentication & authorization](https://developers.google.com/workspace/calendar/api/troubleshoot-authentication-authorization)

---

# Parte 3 — NFS-e e conta PJ (fora do escopo atual)

Decorre de P24. A parte 2 cobre o psicólogo **PF** (Receita Saúde, Carnê-Leão);
esta cobre o psicólogo **PJ**, que emite NFS-e municipal e apura DAS. São motores
tributários diferentes, não variações do mesmo.

Pesquisa de 05/09/2026. Preço de fornecedor envelhece rápido — reconfirmar antes
de contratar.

## F1. Cobrança por CNPJ inviabiliza o SaaS — **Bloqueante para a escolha do fornecedor**

O critério de seleção **não** é preço por nota; é se o fornecedor cobra por CNPJ
cadastrado. Com 50 psicólogos PJ:

| Fornecedor / plano | Modelo | Custo mensal a 50 CNPJs |
|---|---|---|
| Focus NFe — Start | R$ 113,90 (3 CNPJs) + R$ 37,90 por CNPJ extra | **R$ 1.895** |
| Focus NFe — Growth | R$ 548, CNPJs ilimitados, 4.000 notas | **R$ 548** |
| NFE.io — Base | R$ 190, CNPJs ilimitados, 250 notas | **R$ 190** |
| NFE.io — Escala | R$ 375, CNPJs ilimitados, 1.000 notas | **R$ 375** |

**Volume real (N9):** psicólogo PJ tem no máximo ~10 pacientes, e a nota é
mensal por paciente (P28). Logo **50 psicólogos PJ = ~500 notas/mês**, não 1.250
como a primeira estimativa supunha. Isso muda o alvo:

| Cenário | Plano que atende | Custo | Por psicólogo |
|---|---|---|---|
| 25 psicólogos PJ (~250 notas) | NFE.io Base | R$ 190 | R$ 7,60 |
| 50 psicólogos PJ (~500 notas) | NFE.io Crescimento | R$ 265 | **R$ 5,30** |
| 200 psicólogos PJ (~2.000 notas) | Focus Growth | R$ 548 | R$ 2,74 |

**O que fazer:** filtrar por "CNPJ ilimitado" antes de olhar qualquer outro
critério. NFE.io **Crescimento** é o alvo realista; a migração para Focus Growth
só se paga acima de ~2.000 notas/mês, ou seja ~200 psicólogos PJ — bem além do
horizonte atual.
Pedir proposta ao PlugNotas/TecnoSpeed em paralelo — é o mais orientado a
software house (multi-CNPJ nativo, permissão por perfil, 2.200+ municípios), mas
preço não é público.

**Atenção ao piso de custo.** Com 5 clientes PJ o custo é ~R$ 38 por cliente; a
50 ele cai para ~R$ 5,30. O módulo fiscal tem margem negativa no
começo — o preço da conta PJ precisa nascer sabendo disso.

## F2. Fornecedor fiscal pode encerrar com 90 dias de aviso — **Grave**

Não é hipótese. A **Nuvem Fiscal** — que era a escolha tecnicamente óbvia, com
`POST /empresas` e certificado por API e empresas ilimitadas em qualquer plano —
comunicou desativação em 22/04/2026 e **encerrou em 31/07/2026**. O domínio já
não resolve.

Quem tivesse construído em cima dela teria 90 dias para reescrever o módulo
fiscal com clientes emitindo em produção, sob obrigação legal.

**O que fazer:** o adapter não é preciosismo, é seguro. Nenhum model, view ou
serviço do `financeiro` importa `requests` nem conhece o nome do fornecedor. A
troca precisa ser configuração, não refactor.

## F3. Emissão não idempotente duplica nota — **Grave**

O `../hamilton-api/acessorios/views.py` marca `ERRO` quando o POST estoura
timeout. Se a requisição chegou ao fornecedor antes do timeout, o retry do
usuário **emite a segunda nota**. No hamilton isso é tolerável (staff, volume
baixo); num SaaS com o cliente clicando sozinho, vira suporte diário — e
cancelar NFS-e tem prazo.

**O que fazer:** persistir o `DocumentoFiscal` **antes** de chamar a API, com
identificador nosso enviado como referência externa. Em falha de rede, **consultar
pela referência**, nunca reemitir. Máquina de estados explícita:
`rascunho → enfileirado → processando → autorizada | rejeitada | cancelada | substituida`.

## F4. O código fiscal do hamilton não pode ser copiado — **Bloqueante para reuso**

A Associação Allos é **entidade imune**: o payload tem `aliquota_iss = 0.0`,
`tributacao_iss = 4` e discriminação citando Ato Declaratório de Imunidade.
Psicólogo PJ **paga ISS** (2% a 5%, varia por município). Copiar o bloco emite
nota com imposto zerado — não é bug de software, é problema fiscal do cliente.

Além disso, `EMITENTE` é constante de módulo: arquitetura de uma empresa só.

**O que fazer:** reaproveitar o formato das chamadas, nunca as constantes. Bloco
tributário e códigos municipais são **dados por emitente**, com origem no
`PerfilFiscal`.

## F5. Certificado digital A1 — **Grave**

Guardar `.pfx` de cliente no nosso banco cria uma categoria de risco que não
tínhamos: quem obtém o arquivo assina documento em nome do psicólogo.

**O que fazer:** delegar 100% ao fornecedor. Se algum dia for inevitável guardar,
é cifra envelopada com chave em serviço dedicado — não `EncryptedField` caseiro.

## F6. O gargalo é o onboarding, não a API — **Grave**

Emitir a nota é a parte fácil. O difícil é o psicólogo ter inscrição municipal,
certificado A1 comprado (custo anual dele), código de serviço e alíquota corretos.
Primeira nota real dando erro é cancelamento.

**O que fazer:** assistente bloqueante — o módulo só destrava com `PerfilFiscal`
completo **e** uma emissão de teste em homologação bem-sucedida. Escrever o
assistente supondo que ele não sabe o que é nenhuma dessas palavras.

## F7. Discriminação livre vaza dado clínico — **Atenção**

A NFS-e identifica o tomador (obrigatório, e é o que permite o paciente deduzir no
IR). Se o campo de discriminação for texto livre, algum psicólogo vai escrever
"sessão sobre luto" num documento que trafega pela prefeitura.

**O que fazer:** template travado, sem campo livre. Mesmo raciocínio do G13.

## F8. Mudança de regime no meio do ano — **Grave**

Psicólogo PF de janeiro a junho e PJ de julho a dezembro precisa de Carnê-Leão no
primeiro semestre e DAS no segundo, no mesmo ano-calendário. Se `regime` for
coluna simples, o upgrade **reescreve o passado** e o Carnê-Leão dele some do
painel.

**O que fazer:** `PerfilFiscal` com `vigencia_inicio` / `vigencia_fim`, um por
regime. Todo documento fiscal aponta para o perfil vigente **na data de
competência**. Upgrade é "encerra o perfil PF, abre o perfil PJ", nunca `UPDATE`.
Mesmo padrão do valor congelado da sessão (P11).

## F9. Cobertura municipal varia por fornecedor — **Atenção**

Psicólogos espalhados pelo país. Se o fornecedor não cobre a prefeitura de um
assinante, o módulo não serve para ele — e ele já pagou pelo plano.

**O que fazer:** validar cobertura do município **no assistente de onboarding**,
antes de vender o módulo. A padronização do NFS-e Nacional reduz o problema com o
tempo, mas não hoje.

## F10. Prazo regulatório em novembro de 2026 — **Atenção (e oportunidade)**

Segundo a Focus NFe, ME e EPP do Simples Nacional passam a ser obrigadas a emitir
pelo Emissor Nacional **até 01/11/2026**. Se confirmado, todo psicólogo PJ precisa
resolver NFS-e nesse prazo, queira ou não.

**O que fazer:** confirmar com contador antes de usar como argumento comercial —
prazo fiscal muda e citar errado queima credibilidade. Se confirmar, é demanda
forçada e perecível.

## F12. `pode_emitir` é estado conquistado, não campo preenchido — **resolvido**

Registrado como decisão de implementação, para ninguém "simplificar" depois: a
conta PJ **não** emite só por ser PJ. Ela precisa de CNPJ, razão social,
inscrição municipal, município, código de serviço e alíquota de ISS
preenchidos, **e** de habilitação explícita (`PerfilFiscal.habilitado_em`).

Motivo em uma linha: a primeira nota real dando erro é cancelamento de
assinatura (F6). Afrouxar isso troca um atrito de cadastro por um cancelamento.

O formulário também **recusa alíquota zero**, exigindo entre 0 e 5%: zero é
exatamente o valor que copiar o bloco do `../hamilton-api/` produziria, e lá ele
existe porque a Allos é entidade imune (F4).

## F11. Psicologia não pode ser MEI — **Atenção**

Profissão regulamentada. Psicólogo PJ é ME no Simples, Anexo III ou V conforme o
fator R. Isso muda a apuração e, portanto, o que o painel da conta PJ mostra:
**DAS, não Carnê-Leão**.

---

## Fontes — parte 3

- [Focus NFe — Planos e preços](https://focusnfe.com.br/precos/)
- [NFE.io — Preços de emissão de NFS-e](https://nfe.io/precos/emissao-nfse/)
- [Nuvem Fiscal — Comunicado de desativação](https://www.nuvemfiscal.com.br/suporte/)
- [PlugNotas / TecnoSpeed — NFS-e](https://plugnotas.com.br/nfse/)
- [Focus NFe — NFS-e Nacional e regras para 2026](https://focusnfe.com.br/blog/nfse-nacional/)
- [Webmania — Documentação da API NFS-e](https://webmania.com.br/docs/rest-api-nfse/)
