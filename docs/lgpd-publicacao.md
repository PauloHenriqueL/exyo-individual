# Documentos públicos — LGPD e exigências do Google

Inventário do que precisa **existir numa URL do nosso site** e do que fica
interno. Complementa `google-verificacao.md`, que consome estes documentos.

---

## 1. Por que isto entrou no escopo técnico

`documentacao.md` registra: *"LGPD e conformidade — o jurídico cuida em separado"*.
Isso continua verdade para o **texto jurídico**.

O que mudou: a verificação do app no Google (GOOG-00) **exige** Política de
Privacidade publicada, em domínio verificado, com conteúdo específico sobre dados
do Google. Enquanto ela não estiver no ar, a submissão nem é triada. Deixou de
ser tarefa paralela do jurídico e virou **dependência dura do épico do Google
Agenda**.

Divisão de trabalho, para não haver bola dividida:

- **Jurídico escreve** o texto, as bases legais e as cláusulas.
- **Nós fornecemos os fatos**: que dado é coletado, de onde vem, onde fica
  armazenado, por quanto tempo, com quem é compartilhado e como é apagado.
  Nenhum advogado consegue escrever isso sem nós.
- **Nós publicamos e mantemos as URLs** estáveis.

---

## 2. Papéis — decide o conteúdo de tudo

| Quem | Papel | Sobre qual dado |
|---|---|---|
| Psicólogo | **Controlador** | Dados dos pacientes dele |
| Allos (nós) | **Operador** | Tratamos os dados do paciente por conta e ordem do psicólogo |
| Allos (nós) | **Controlador** | Dados cadastrais do próprio psicólogo (nosso cliente) |

Consequência prática: precisamos de **dois textos diferentes**. Uma Política de
Privacidade (relação nós ↔ psicólogo, onde somos controlador) e um **Adendo de
Tratamento de Dados** (relação nós ↔ psicólogo sobre os dados dos pacientes, onde
somos operador). Enfiar os dois no mesmo texto é o erro comum, e produz um
documento que não serve direito para nenhum dos dois papéis.

Nota de escopo: o paciente **não** é nosso usuário e nunca aceita nada nosso. Quem
tem relação com ele é o psicólogo. Nós no máximo **fornecemos um modelo de aviso**
para ele usar — o que é cortesia útil e argumento de venda, não obrigação nossa.

---

## 3. Documentos públicos — o que precisa estar numa URL

| Documento | URL sugerida | Exigido por | Quem escreve |
|---|---|---|---|
| Homepage pública | `/` | Google | Nós |
| Política de Privacidade | `/privacidade` | Google + LGPD | Jurídico, com fatos nossos |
| Termos de Uso | `/termos` | Google | Jurídico |
| Adendo de Tratamento de Dados | `/termos/dados` | LGPD art. 39 | Jurídico |
| Canal do Encarregado (DPO) | `/privacidade#encarregado` | LGPD art. 41 §1 | Nós (identidade + e-mail) |
| Lista de subprocessadores | `/subprocessadores` | Boa prática / transparência | Nós |
| Exclusão e revogação de dados | `/privacidade#exclusao` | Google + LGPD art. 18 | Nós |

Requisitos técnicos que o Google verifica e costumam ser esquecidos:

- [ ] Todas no **mesmo domínio** da homepage
- [ ] Acessíveis **sem login**
- [ ] **Linkadas a partir da homepage**, não só no rodapé de tela interna
- [ ] URLs **estáveis** — mudar depois de aprovado obriga a atualizar o Cloud
      Console
- [ ] Data de última atualização visível

---

## 4. O que a Política de Privacidade precisa dizer sobre o Google

Esta é a parte que o jurídico não tem como adivinhar. Entregar como texto pronto:

- [ ] **Quais escopos** pedimos e o que cada um permite
- [ ] **Que dado do Google acessamos**: eventos de calendário (título, horário,
      participantes), e nada além
- [ ] **Para quê**: sincronizar a agenda de sessões do psicólogo nas duas direções
- [ ] **Onde fica armazenado**: banco Neon, região declarada
- [ ] **Por quanto tempo** guardamos, e o que acontece ao desconectar
- [ ] **Com quem é compartilhado**: ninguém, além dos subprocessadores listados
- [ ] **Que não usamos** para publicidade, venda, treinamento de modelo ou
      qualquer finalidade alheia à sincronização
- [ ] **Como revogar**: dentro do produto e em myaccount.google.com
- [ ] Declaração de **Limited Use** (abaixo, obrigatória e literal)

### Frase de Limited Use — copiar exatamente

Precisa aparecer na Política de Privacidade ou em página dedicada linkada da
homepage, **em inglês**, como afirmação positiva:

> The use of information received from Google Workspace scopes will adhere to the
> [Google User Data Policy](https://developers.google.com/terms/api-services-user-data-policy),
> including the Limited Use requirements.

Pode vir acompanhada da versão em português, mas a inglesa é a que a revisão
procura. Parafrasear é motivo de pendência.

---

## 5. Documentos internos — não vão para URL pública

Existem por exigência da LGPD ou por sobrevivência operacional, mas não são
publicados:

| Documento | Base | Por que importa aqui |
|---|---|---|
| ROPA — registro das operações de tratamento | Art. 37 | É o inventário que alimenta todos os textos públicos. Fazer primeiro. |
| Política de retenção e descarte | Art. 15-16 | Responde N6 (o que acontece no cancelamento) |
| Plano de resposta a incidentes | Art. 48 | Há prazo para comunicar ANPD e titulares. Improvisar no dia é o pior cenário |
| Contratos com subprocessadores | Art. 39 | Neon, Render, provedor de e-mail, Google, e o provedor fiscal quando entrar |
| Nomeação formal do Encarregado | Art. 41 | Precisa de nome antes de publicar o canal |

**Ordem recomendada:** ROPA primeiro. Todo o resto é derivado dele, e escrever
política de privacidade sem inventário de dados é como escrever migration sem
model.

---

## 6. Subprocessadores — lista que precisa existir

Confirmar região de armazenamento de cada um antes de publicar. Transferência
internacional (art. 33) é declarável, não proibida — o problema é declarar errado.

| Fornecedor | Papel | Dado que toca |
|---|---|---|
| Neon | Banco de dados | Todo o dado da aplicação |
| Render | Hospedagem | Dado em trânsito e em memória |
| Google | Calendar API | Eventos de agenda, sob autorização do psicólogo |
| Provedor de e-mail (SMTP) | Envio transacional | E-mail e nome do psicólogo |
| Provedor de NFS-e | Emissão fiscal | Só quando o módulo PJ entrar — inclui **CPF e nome do paciente** |

A última linha é a mais sensível da tabela e ainda não existe. Registrada aqui
para não ser esquecida quando o módulo fiscal entrar.

---

## 7. A decisão de produto que reduz risco de verdade

Nenhum texto jurídico compensa mandar dado demais para fora. Duas escolhas de
engenharia valem mais que dez páginas de política:

1. **G13 — o que vai escrito no evento do Google.** Se o título for
   "Sessão — Maria Silva", o nome do paciente passa a existir na conta Google do
   psicólogo, visível para quem ele compartilhe a agenda. O padrão precisa ser
   **discreto** (iniciais ou só "Atendimento"), com o formato completo sendo uma
   escolha explícita dele.
2. **Escopo mínimo.** Ver P25 em `perguntas.md`: calendário secundário dedicado
   em vez de acesso à agenda inteira.

---

## 8. Definição de pronto

- [ ] ROPA levantado
- [ ] Encarregado nomeado, com e-mail funcionando
- [ ] `/privacidade`, `/termos` e `/subprocessadores` no ar, respondendo 200
- [ ] Frase de Limited Use presente, literal, em inglês
- [ ] Homepage linkando os documentos, acessível sem login
- [ ] Domínio verificado no Search Console pela conta dona do projeto Cloud
- [ ] URLs preenchidas na tela de consentimento do Cloud Console

---

## Fontes

- [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy)
- [Google Workspace user data and developer policy](https://developers.google.com/workspace/workspace-api-user-data-developer-policy)
- [Google — Sensitive scope verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/sensitive-scope-verification)
- [LGPD — Lei 13.709/2018](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm)
