# Perguntas — o que ainda está em aberto

Fila viva. **Só entra aqui o que ainda não foi decidido.** O que já foi
decidido mora em `historico.md`, e não se rediscute sem motivo novo; as stories
concluídas ficam em `entregue.md`.

Marcação: **[B]** bloqueante para escrever código · **[NB]** pode esperar.

---

# Estado em 08/09/2026

**A fila de decisões está vazia.** Nada em `demandas.md` está bloqueado por
decisão pendente sua — nem as duas stories a fazer (NOT-02 e NOT-03), nem as
seis travadas, que esperam terceiro e não resposta.

O que sobrou é a lista de **fatos a confirmar**: coisas que precisam de um
teste, de uma ligação ou de um contador, e nenhuma delas é uma escolha que só
você pode fazer.

Uma pergunta menor, se quiser opinar: a **NOT-03** (o painel que abre ao
clicar no sino) pode ser implementada direto, reaproveitando o padrão de
abrir/fechar/`Esc` que a busca da topbar já usa, ou desenhada antes para você
avaliar o formato. Sem resposta, sigo pelo primeiro caminho.

---

# Fatos a confirmar

Nenhum bloqueia começar; todos bloqueiam alguma coisa mais à frente. Quem
confirmar, anota aqui e move o achado para o documento certo.

| # | O que confirmar | Onde | Bloqueia | Quando aperta |
|---|---|---|---|---|
| F-a | Limite de **criação de calendários por dia** numa conta Google | Testar na conta real | Escalar acima de ~30 psicólogos | Antes do 2º lote de convites |
| F-b | Compartilhando com Gmail comum, o calendário aparece sozinho ou exige clique no convite? | Testar com duas contas | Nada — a GCAL-02 já assume que exige clique. Se estiver errado, é só o texto da tela | Antes do 1º psicólogo conectar |
| F-c | Transferência de posse de calendário para conta externa funciona por API? | Testar | GCAL-04 nunca rodou contra a API real | Antes do 1º cancelamento |
| F-d | Obrigatoriedade do Emissor Nacional para ME/EPP em 01/11/2026 | Contador | Usar como argumento comercial (F10) | Antes de vender a conta PJ |
| F-f | Cobertura municipal do fornecedor fiscal escolhido | Fornecedor | Assistente de habilitação (PJ-01, F9) | Antes do 1º cliente PJ |
| F-g | SPF, DKIM e DMARC do domínio remetente | Infra | CAL-03 — sem isso o e-mail vai para spam | **Antes do 1º disparo** |
| F-j | NFE.io: token de homologação e uma emissão de teste ponta a ponta | Fornecedor | PJ-02 — o adapter nunca falou com a API real | Antes do 1º cliente PJ |
| F-k | **O redutor da Lei 15.270/2025 vale para o carnê-leão do autônomo?** As fontes divergem: umas dizem que zera o imposto até R$ 5.000/mês, outras que é exclusivo do IRRF de quem tem vínculo empregatício | Contador | Nada — está implementado e **desligado**, no lado seguro | Antes de prometer "isento até R$ 5 mil" ao PF |
| F-l | Recibos do Receita Saúde entram sozinhos no Carnê-Leão Web? | Conta de teste na Receita | PF-04 — risco de lançar a receita em dobro (C4) | Antes de construir a exportação |
| F-m | Abrir o `.ics` em Google, Apple e Outlook | Testar à mão | CAL-02 — o formato tem teste, o comportamento dos clientes não | Antes do 1º e-mail a paciente |
| F-h | O que o PsicoManager entrega com "Receita Saúde ilimitado": emite de fato ou só registra? | Comercial deles | Nada — é inteligência competitiva | Antes de posicionar preço |
| F-i | Rebots: preço, SLA e **qual credencial do psicólogo** eles exigem | Comercial | Só se algum dia formos por RPA (C2) | Não aperta |

**O F-k é o que eu resolveria primeiro.** É uma pergunta de cinco minutos ao
contador e muda o número que o psicólogo PF vê na tela: se o redutor valer,
boa parte da sua base é isenta e o produto pode dizer isso — argumento de
venda melhor que "reserve dinheiro".

O **F-e** saiu da lista: era comparar preço da Webmania em escala, e a P26 já
fechou NFE.io com o adapter pronto. Voltará a importar se algum dia a troca de
fornecedor for reconsiderada.
