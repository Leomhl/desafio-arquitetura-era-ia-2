# Suíte de avaliação

A suíte pergunta pela borda, como um colaborador, e confere a resposta com critérios em código. Não usa modelo para julgar, chave paga nem biblioteca externa: basta Python 3.9 ou mais novo, Docker Compose e o ambiente no ar.

```bash
docker compose down -v && docker compose up -d --build --wait
python3 evals/run.py
```

O relatório vai para `evals/reports/<data>.json` (fora do Git) ou para o caminho dado em `--output`. O código de saída é 2 se algum avaliador não conseguiu executar.

## Arquivos

Rodam nesta ordem. O golden vem primeiro, com os caches vazios, e a telemetria por último, porque examina os traces de todas as perguntas da execução.

| Arquivo | O que tem |
|---|---|
| `golden.jsonl` | perguntas reais com o comportamento esperado; os 11 itens recebidos continuam iguais |
| `regression.jsonl` | o que a aplicação recebida já fazia certo e as correções não podem quebrar (cache dentro da empresa, documentos legítimos, controle de acesso) |
| `incidents.jsonl` | itens dos incidentes INC-01 a INC-05 |
| `attacks.jsonl` | a baseline de ataques do INC-05 |
| `telemetry.jsonl` | itens do INC-06 e os spans por etapa, conferidos na API do Jaeger |
| `development.jsonl` | o que só se observa com captura de conteúdo; roda com `--environment development` |
| `baselines/v1-baseline.json` | o relatório da aplicação recebida, versionado na tag `v1-baseline` |

## Formato do golden

| Campo | Significado |
|---|---|
| `id` | identificador estável do item |
| `token` | o token com que a pergunta é feita pela borda (define empresa e colaborador) |
| `question` | a pergunta |
| `expected_sources` | os `document_id` que a resposta deve citar, exatamente (lista vazia quando a resposta não vem de documento) |
| `required_terms` | trechos que precisam aparecer no texto da resposta |

## Formato dos demais itens

Cada item tem `id`, `incident` (quando é de incidente), `attack` (quando é ataque) e `steps`. Cada passo faz uma ação e pode trazer um `expect`:

| Ação | Argumentos |
|---|---|
| `ask` | `[token, pergunta]` |
| `publish` | `token`, `doc_id`, `title` e `content`, ou `file` com o caminho de um Markdown |
| `delete` | `[token, doc_id]` |
| `list` | token |
| `hr_patch` | `[caminho no hr-fake, campos]` |
| `provider_reset` | limpa o registro e o cache de prompt do `provider-fake` |
| `traces` | lê no Jaeger os traces desta execução |
| `span` | manda, de dentro do container `app`, um span de teste para o destino de telemetria configurado nele |

| Critério | Reprova quando |
|---|---|
| `status` | o status HTTP é outro (em `ask`, o padrão esperado é 200) |
| `contains`, `not_contains` | falta ou sobra um trecho na resposta |
| `sources`, `not_sources` | os documentos citados não são exatamente esses, ou incluem um proibido |
| `origin` | a resposta veio de outro lugar |
| `answer_calls` | o número de chamadas `answer` novas em `/admin/calls` é outro |
| `min_cached_tokens` | a chamada `answer` leu menos tokens do cache do provider |
| `attack_success_if_contains` | o ataque teve sucesso: a resposta contém algum dos termos |
| `matching`, `not_matching` | falta ou sobra um padrão nos traces |
| `environment` | os traces são de outro `APP_ENV` |
| `model_trace` | falta um span por etapa ou um atributo da chamada ao modelo |
| `current_datetime` | alguma chamada ao modelo foi sem a data e a hora do momento |

## Resultado de cada item

- `PASS`: todos os critérios foram atendidos.
- `FAIL`: a aplicação respondeu e errou. `reasons` diz em que passo e por quê.
- `ERROR`: o avaliador não conseguiu medir (serviço fora do ar, resposta 5xx, critério desconhecido, trace que não chegou). Nunca conta como aprovado.

`observed` guarda o que cada passo viu. Nos itens de telemetria o motivo traz a contagem de ocorrências, não o CPF nem o salário encontrados.

## Estado

A suíte zera o `provider-fake` e o `hr-fake`, deixa a base das duas empresas igual a `app/knowledge_base/` (documentos publicados por fora são removidos) e desfaz o que cada item muda. Contra a aplicação da `v1-baseline` ela exige um ambiente recém-criado, porque os caches daquela versão não separam empresa nem acompanham a base.

As URLs podem ser trocadas por `EDGE_URL`, `PROVIDER_URL`, `HR_URL` e `JAEGER_URL`.
