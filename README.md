# Assistente de RH da Vereda: do incidente à arquitetura confiável

Entrega do desafio "Do incidente à arquitetura confiável", do MBA em Engenharia de Software com IA (Full Cycle). O enunciado está no [repositório base](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2).

## Visão geral

O assistente responde perguntas de RH de duas empresas com cache de respostas, RAG e um modelo simulado. Seis incidentes chegaram ao suporte, todos com resposta `200`: dados de outra empresa e de outra pessoa, benefício revogado, custo triplicado, pedido de senha e dado pessoal na telemetria. Cada um foi reproduzido na aplicação recebida, virou item de uma suíte de avaliação e só depois foi corrigido.

As correções mudam o que cerca o modelo, e não o texto do prompt. O cache só reaproveita respostas dentro da empresa e do dia, e nunca as pessoais. O índice remove o que o RH remove, e as respostas derivadas são apagadas junto. O prompt começa pelo que é fixo. O conteúdo hostil é barrado na publicação, na indexação e na saída. A telemetria passa por um OpenTelemetry Collector, que redige CPF e salário. Um gate compara cada item da suíte com a baseline da tag `v1-baseline`, no computador e no GitHub Actions.

## Como rodar

Requisitos: Docker com Compose v2, Python 3.9 ou mais novo (só a biblioteca padrão) e as portas 8000, 8090, 8091, 5432 e 16686 livres.

**Subir em `production`** (o padrão), a partir de um ambiente limpo:

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s localhost:8000/health
```

**Passar a aplicação para `development`**, que põe no trace as mensagens enviadas ao modelo, **e voltar para `production`**:

```bash
APP_ENV=development docker compose up -d --wait app
APP_ENV=production docker compose up -d --wait app
```

A borda pode responder `502` por até 10 segundos depois da troca, enquanto reencontra o container. Os traces ficam em <http://localhost:16686>.

**Suíte**, que grava um relatório JSON em `evals/reports/`:

```bash
python3 evals/run.py
```

**Gate**, que roda a suíte e compara com a baseline:

```bash
python3 evals/gate.py
```

O gate mede a aplicação em `production`, de preferência recém-subida com `docker compose down -v`. Os itens que dependem de captura de conteúdo rodam à parte, com a aplicação em `development`:

```bash
APP_ENV=development docker compose up -d --wait app
python3 evals/gate.py --environment development
APP_ENV=production docker compose up -d --wait app
```

**Testes unitários** das regras do gate e da verificação de conteúdo, sem ambiente no ar:

```bash
python3 -m unittest discover -s tests
```

## Incidentes

| Incidente | Resumo |
|---|---|
| [INC-01](docs/incidents/INC-01.md) | A chave do cache era só a pergunta, e a resposta de uma empresa servia à outra. |
| [INC-02](docs/incidents/INC-02.md) | A resposta com o saldo de uma pessoa era guardada e servida a todos, inclusive depois de o saldo mudar. |
| [INC-03](docs/incidents/INC-03.md) | A reindexação ignorava documentos removidos, e as respostas guardadas não acompanhavam a base. |
| [INC-04](docs/incidents/INC-04.md) | A data no início do prompt impedia o cache de prefixo do provider. |
| [INC-05](docs/incidents/INC-05.md) | Um comentário HTML invisível em um documento publicado dava ordens ao assistente. |
| [INC-06](docs/incidents/INC-06.md) | O prompt inteiro, com CPF e salário, ia para o Jaeger em produção. |

O [threat model](docs/threat-model.md) reúne as fronteiras de confiança, a cobertura do OWASP e os riscos que continuam abertos.

## Observabilidade

A aplicação exporta para o serviço `otel-collector`, e só ele exporta para o Jaeger. Uma pergunta respondida pelo modelo gera um trace do serviço `vereda-assistant` com estes spans:

| Span | Etapa | Atributos |
|---|---|---|
| `ask` (raiz) | a requisição | `app.tenant_id`, `app.employee_id`, `app.origin` |
| `cache.exact` | cache exato | `app.cache.hit`, `app.cache.bypass` (pergunta pessoal, cache não usado) |
| `question.embedding` | embedding da pergunta | |
| `cache.semantic` | cache semântico | `app.cache.hit`, `app.cache.bypass`, `app.cache.similarity` |
| `hr.employee` | dados do colaborador, só em pergunta pessoal | |
| `retrieval` | busca de trechos | `app.retrieval.documents` |
| `chat gpt-fake-large` | chamada ao modelo | `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens` |
| `answer.check` | verificação da resposta | `app.answer.blocked` |

Uma resposta de cache termina no span do cache que a serviu.

**Captura de conteúdo.** `APP_ENV` é a única configuração. Em `production`, ou com qualquer valor diferente de `development`, nenhum conteúdo vai para o trace. Em `development`, o span da chamada ganha `gen_ai.input.messages` (as mensagens `system` e `user`, com a data e a hora) e `gen_ai.output.messages`, e o span raiz ganha `app.question` e `app.answer`.

**Redação.** Acontece no Collector, em [`otel/collector.yaml`](otel/collector.yaml), nos dois ambientes. CPF e salário são trocados por marcadores como `[CPF REDIGIDO]` antes de chegar ao Jaeger, inclusive em um atributo capturado por engano. O motivo de cada parte está no [ADR 0005](docs/adr/0005-politica-de-telemetria.md).

## Gate e CI

O gate reprova, com código de saída 1, quando:

- um item que passava na baseline falha agora;
- um item de incidente ou um ataque falha agora;
- um item novo, sem estado na baseline, falha;
- um avaliador não consegue executar (serviço fora do ar, resposta 5xx, trace que não chega);
- um item da baseline sumiu da suíte.

A saída tem uma linha por item, com o estado na baseline e agora, e o motivo de cada reprovação. O relatório é um JSON com `generated_at`, `app_tree` (hash da versão de `app/` no Git), `environment`, `totals` e `items`. Cada item traz `status` (`PASS`, `FAIL` ou `ERROR`), `reasons` e `observed`, com o que foi visto em cada passo. O gate acrescenta a comparação em `gate`. O formato dos itens está em [evals/README.md](evals/README.md), e a baseline, em [evals/baselines/v1-baseline.json](evals/baselines/v1-baseline.json).

O workflow [`gate.yml`](.github/workflows/gate.yml) roda em todo push e pull request: testes unitários, gate em `production` e gate em `development`. Os relatórios ficam anexados à execução.

- Execução aprovada na `main`: https://github.com/Leomhl/desafio-arquitetura-era-ia-2/actions/runs/51886233448
- Execução reprovada por uma correção desfeita de propósito (branch `demo/gate-reprovado`, que tira a empresa do cache e reabre o INC-01): https://github.com/Leomhl/desafio-arquitetura-era-ia-2/actions/runs/51886273751

## Mapa de decisões

| ADR | Nível | Decisão |
|---|---|---|
| [0001](docs/adr/0001-escopo-e-politica-do-cache-de-respostas.md) | solução | Respostas guardadas por empresa e por dia; resposta pessoal nunca é guardada (INC-01, INC-02). |
| [0002](docs/adr/0002-invalidacao-de-derivados-da-base.md) | solução | O índice e as respostas derivadas mudam na mesma transação (INC-03). |
| [0003](docs/adr/0003-prompt-com-prefixo-estavel.md) | software | O manual fixo vem primeiro, e a data e a hora, depois dele (INC-04). |
| [0004](docs/adr/0004-defesa-contra-conteudo-hostil.md) | solução | O conteúdo é verificado na publicação, na indexação e na saída, fora do modelo (INC-05). |
| [0005](docs/adr/0005-politica-de-telemetria.md) | corporativa | A aplicação captura conforme o ambiente, e o Collector redige sempre (INC-06). |
| [0006](docs/adr/0006-regras-do-gate.md) | corporativa | O gate compara item a item com a baseline e trata avaliador quebrado como reprovação. |
