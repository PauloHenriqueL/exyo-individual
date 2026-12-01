# Exyo individual

ERP para o psicólogo clínico autônomo: agenda, pacientes, prontuário e
financeiro. Django 5.2 + PostgreSQL, com templates renderizados no servidor.
Nasceu da junção de dois sistemas; o andamento está em `demandas.md`, as
escolhas em `decisoes.md` e o esquema em `docs/modelo-de-dados.md`.

## Rodar

Precisa de PostgreSQL 16+. O isolamento entre psicólogos vive em parte no
banco (ver `core/rls.py`), então são dois papéis: o **dono**, que migra, e o
**da aplicação**, que serve as requisições e não consegue ignorar as policies.

```bash
# uma vez, como superusuário do Postgres
psql -c "CREATE ROLE exyo_owner LOGIN PASSWORD 'senha-do-dono' CREATEDB CREATEROLE BYPASSRLS"
createdb -O exyo_owner exyo_dev

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.exemplo .env                        # ajuste as duas URLs do banco

.venv/bin/python manage.py migrate          # cria exyo_app e exyo_web
psql -c "ALTER ROLE exyo_web LOGIN PASSWORD 'senha-da-aplicacao'"
.venv/bin/python manage.py popular_demo     # demo@exemplo.com.br
.venv/bin/python manage.py runserver 8003
```

<http://localhost:8003/entrar/>

Não precisa de Node, npm nem build: o CSS é escrito à mão em
`static/css/hamilton.css`.

```bash
.venv/bin/python manage.py test --noinput --parallel 4
```

`migrate`, a suíte e os comandos agendados usam a `DATABASE_URL_MIGRACAO` (o
dono); `runserver` e o gunicorn usam a `DATABASE_URL` (`exyo_web`). O
`CREATEDB` do dono é para o runner criar o banco de teste.

## Estado

**O piloto está completo**, e o Google Agenda e a emissão de NFS-e entraram
depois dele: pacientes, agenda com recorrência, sessões com pontuação de
frequência, financeiro com contas a receber, recebimentos e despesas, painel,
relatórios, calendário compartilhado no Google, e-mail de confirmação com
anexo `.ics`, módulo fiscal da conta PJ e livro caixa com previsão do
carnê-leão para a conta PF. **393 testes.**

### As integrações nascem desligadas

`GOOGLE_AGENDA_ATIVO=0` e `FISCAL_ATIVO=0` são o padrão, e nesse estado o
sistema usa implementações falsas — a suíte nunca fala com o Google nem emite
nota fiscal de verdade. Ligar cada uma exige credencial e uma verificação
manual que ainda não foi feita:

| Integração | O que falta |
|---|---|
| Google Agenda | Criar a conta Workspace dona dos calendários e gerar o `refresh_token` |
| NFS-e | Token de homologação do fornecedor e uma emissão de teste ponta a ponta |
| E-mail ao paciente | SPF, DKIM e DMARC no domínio remetente |
| Redutor do IRPF | Confirmar com contador se a Lei 15.270/2025 vale para o carnê-leão do autônomo — está implementado e **desligado** |
| `.ics` | Abrir o arquivo em Google, Apple e Outlook — o formato tem teste, o comportamento dos clientes não |

Falta também o operacional: provisionar Neon e Render, configurar SMTP e criar
as contas dos psicólogos. Assinatura via Asaas continua fora de escopo
enquanto o piloto for gratuito.

### Tarefas agendadas

O projeto não usa fila: são *management commands* chamados por cron no Render.

| Comando | Quando | Para quê |
|---|---|---|
| `estender_recorrencias` | diário | Materializa mais oito semanas de sessões fixas |
| `gerar_mensalidades` | dia 1 | Cria as contas dos mensalistas |
| `provisionar_calendarios` | diário | Cria o calendário Google de quem entrou sem ele |
| `sincronizar_google` | de hora em hora | Espelha as sessões pendentes |
| `verificar_google` | diário | Vigia a credencial da conta dona; falha de propósito se houver problema |
| `sincronizar_fiscal` | de hora em hora | Reconcilia as notas com o fornecedor |
| `enviar_agenda_mensal` | dia 1 | Manda a cada paciente as consultas do mês |

```bash
.venv/bin/python manage.py popular_demo    # demo@exemplo.com.br / demo-hamilton-2026
```

## Onde as decisões estão explicadas

O planejamento — user stories, decisões com o motivo de cada uma e o registro
de riscos — mora em `docs/`, que **não é versionado** por escolha do time. Peça
a quem estiver com ele.

Isso significa que este repositório não explica *por que* as coisas são como
são. A compensação está nos comentários: cada decisão não óbvia é justificada
no ponto do código onde ela vive, com a referência (`P31`, `G22`, `F3`) que
liga ao documento. Se um comentário citar uma sigla que você não conhece, é em
`docs/` que ela está definida.

Dois hábitos da casa que valem saber antes de mexer:

- **Leitura em manager, escrita com regra em serviço.** Uma view nunca escreve
  o que tem regra de negócio.
- **`core/tests/test_arquitetura.py` é lei.** Ele lê o AST de todo arquivo e
  reprova import na direção errada: `contas ← pacientes ← agenda ← financeiro ←
  painel`. Para apontar contra a corrente, use referência textual
  (`ForeignKey('financeiro.ContaAReceber')`), nunca `import`.
