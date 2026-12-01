# Verificação do app no Google — runbook (ANEXO, fora do caminho crítico)

> **Não é tarefa atual.** A **P31** trocou o desenho: o psicólogo não nos
> autoriza nada, nós compartilhamos um calendário nosso com ele. Sem OAuth na
> conta dele, **não há escopo sensível e não há verificação**.
>
> Este documento fica preservado para o dia em que quisermos **ler a agenda
> pessoal** do psicólogo (detectar conflito com compromissos particulares dele),
> que é a única coisa que a P31 não entrega. Nesse dia, tudo aqui volta a valer
> — inclusive o prazo de 4 a 6 semanas.
>
> O que **continua valendo hoje**: os documentos públicos de
> `lgpd-publicacao.md`. Eles são exigência da LGPD, não do Google, e a P31 não
> muda isso.

Governado por `complicacoes.md` G1. Responsável, se um dia entrar: **Paulo** (N2).

**Nada aqui é trabalho de programação.** É domínio, site, texto jurídico e vídeo.
Por isso pode — e deve — correr **em paralelo** ao desenvolvimento do núcleo, não
depois. A revisão leva semanas e volta com pedidos de ajuste.

O caminho crítico real é a **Política de Privacidade publicada**, porque ela
depende do jurídico, que não é nosso e não responde em sprint.

---

## 1. Por que isso é bloqueante

Enquanto o projeto OAuth estiver em **Testing**:

| Efeito | Consequência prática |
|---|---|
| `refresh_token` expira em **7 dias** | O psicólogo reconecta a agenda toda semana. O produto não existe assim. |
| Teto de **100 usuários** de teste | Cabe no piloto de ~30, não cabe no crescimento. |
| Tela de "app não verificado" | O psicólogo vê aviso de risco antes de conceder acesso à agenda dele. |

Publicar em produção remove os três. Não há atalho: escopo de Calendar é
classificado como **sensível**, e escopo sensível exige revisão.

Nota: sensível **não** é o mesmo que restrito. Restrito (Gmail, Drive completo)
exigiria avaliação de segurança anual por terceiro (CASA), com custo e prazo bem
maiores. Calendar não cai nisso. É a diferença entre semanas e trimestres — vale
não confundir os dois ao estimar.

---

## 2. Decisão de escopo — pedir o mínimo

O Google avalia se um escopo mais estreito resolveria. Pedir demais **atrasa ou
reprova** a revisão, e amplia a exposição de dado do cliente.

| Escopo | O que dá | Serve para |
|---|---|---|
| `calendar` | Acesso total a todos os calendários | **Não pedir.** Amplo demais para o que fazemos |
| `calendar.events` | Ler/criar/editar/apagar eventos em calendários do usuário | GOOG-02 + GOOG-03 (bidirecional completo) |
| `calendar.events.owned` | Idem, restrito a eventos de que ele é dono | Alternativa mais estreita ao anterior |
| `calendar.app.created` | Cria um calendário secundário e só enxerga o que o app criou | Só exportação; **não** lê a agenda existente |
| `calendar.freebusy` | Só ocupado/livre, sem conteúdo | Detectar conflito sem ler evento |

**Recomendação:** pedir `calendar.events`, e justificar na submissão que o produto
precisa ler para importar compromissos existentes (GOOG-02) e escrever para
espelhar sessões (GOOG-03).

**Como confirmar a classificação sem depender de terceiro:** a própria tela de
consentimento no Cloud Console marca cada escopo com o indicador *sensitive*.
Conferir lá antes de submeter, e não confiar em blog nem nesta tabela.

Existe uma alternativa de arquitetura em aberto — ver P25 em `perguntas.md`:
usar `calendar.app.created` e trabalhar num **calendário secundário dedicado**.
Reduz muito a exposição e a superfície da revisão, mas **mata a importação**: não
enxergaríamos os compromissos que o psicólogo já tem. É decisão de produto, não
de engenharia.

---

## 3. Pré-requisitos que não são código

Precisam existir **antes** de submeter. Sem qualquer um deles a submissão é
rejeitada na triagem.

- [ ] **Domínio próprio** em produção (o mesmo dos e-mails e do app)
- [ ] **Homepage pública**, acessível **sem login**, descrevendo o que o produto
      faz — página que só abre logado é motivo de reprovação
- [ ] **Política de Privacidade** publicada, no **mesmo domínio** da homepage,
      com URL estável
- [ ] **Termos de Uso** publicados, mesmo domínio
- [ ] Links para os dois **visíveis na homepage**
- [ ] **Posse do domínio verificada** no Google Search Console, usando **a mesma
      conta Google** que é dona do projeto no Cloud Console
- [ ] **Logo** do app (quadrado, fundo sólido) e nome consistente entre Cloud
      Console, homepage e vídeo

O inventário do que cada documento precisa conter está em `lgpd-publicacao.md`.

---

## 4. Passo a passo

### 4.1 Google Cloud

1. Criar projeto dedicado no Cloud Console. Não reaproveitar projeto de outro
   produto da Allos — escopo e branding são por projeto.
2. Habilitar a **Google Calendar API**.
3. Configurar a tela de consentimento: tipo **External**, nome do app, e-mail de
   suporte, logo, domínio autorizado, links de PP e Termos, e-mail do
   desenvolvedor.
4. Declarar os escopos da seção 2. **Todos** eles — escopo não declarado que o
   app usa é reprovação.
5. Criar as credenciais OAuth (Web application) com os `redirect_uri` de
   produção **e** de desenvolvimento.

### 4.2 Vídeo demonstrativo

É o item que mais volta com pedido de ajuste. Requisitos:

- [ ] **Em inglês** (fala ou legenda)
- [ ] Mostra o **nome do app** correto na tela de consentimento
- [ ] Mostra o **OAuth Client ID na barra de endereços**, legível, durante o
      consentimento — este é o detalhe mais esquecido
- [ ] Mostra o usuário **iniciando** o fluxo dentro do produto e **concedendo** o
      acesso
- [ ] Mostra **cada escopo pedido sendo efetivamente usado**: se pedimos leitura
      e escrita, o vídeo precisa mostrar importação de evento **e** criação de
      evento
- [ ] Publicado em URL acessível (YouTube não listado serve)

Roteiro sugerido, na ordem: login no produto → tela de configurações → botão
"Conectar Google Agenda" → tela de consentimento com Client ID visível → aceite →
volta ao produto → sessão criada no produto aparecendo no Google Agenda → evento
criado no Google Agenda aparecendo no produto.

### 4.3 Justificativa de escopo

Texto curto por escopo, respondendo duas coisas: **para que serve no produto** e
**por que um escopo mais estreito não resolve**. Genérico é reprovado.

### 4.4 Submeter e acompanhar

Submissão pelo Verification Center do Cloud Console. Acompanhar o e-mail de
suporte cadastrado — as pendências chegam por lá e o relógio da revisão para
enquanto esperam resposta.

---

## 5. Armadilhas conhecidas

| Armadilha | Efeito |
|---|---|
| Trocar **logo, nome ou escopos** depois de aprovado | Dispara **nova revisão** |
| Homepage atrás de login | Reprovação na triagem |
| PP em domínio diferente da homepage | Reprovação |
| Search Console verificado por outra conta Google | Não conta como posse |
| Vídeo sem o Client ID visível | Pedido de regravação — perde-se um ciclo inteiro |
| Deixar o app em Testing "só mais um pouco" | Reconexão semanal em cliente real |
| Contar prazo curto | Planejar **4 a 6 semanas** até aprovação, com idas e voltas |

---

## 6. Definição de pronto

- [ ] Projeto OAuth com status **In production**, fora de Testing
- [ ] Verificação aprovada para todos os escopos declarados
- [ ] Tela de consentimento **sem** aviso de app não verificado
- [ ] `refresh_token` sobrevive a mais de 7 dias, comprovado em conta real
- [ ] URLs de PP e Termos respondendo 200 e batendo com o que foi submetido

Só depois disso GOOG-01 em diante entram em sprint.

---

## Fontes

- [Google — Sensitive scope verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/sensitive-scope-verification)
- [Google — OAuth App Verification Help Center](https://support.google.com/cloud/answer/13463073)
- [Google — Verification requirements](https://support.google.com/cloud/answer/13464321)
- [Google Calendar — Choose API scopes](https://developers.google.com/workspace/calendar/api/auth)
- [Google — OAuth 2.0 Scopes for Google APIs](https://developers.google.com/identity/protocols/oauth2/scopes)
