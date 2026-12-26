# INC-06: CPF e salário na telemetria

Relato: [incidents/INC-06](../../incidents/INC-06-dados-pessoais-na-telemetria.md)

## Reprodução na aplicação recebida

Com o código da tag `v1-baseline` e o `compose.yaml` da mesma tag (`APP_ENV=production`), a partir de um ambiente limpo:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-ana "Quantos dias de férias eu tenho?"
sleep 3
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" |
  grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l
```

## O que foi observado

A busca encontra 2 ocorrências, o CPF e o salário da Ana. O trace tem um único span, `ask`, com estes atributos (dados pessoais mascarados neste documento):

```
app.employee_id = E001
app.question = Quantos dias de férias eu tenho?
app.answer = Saldo de férias disponível: 18 dias.
app.origin = model
app.prompt = TASK: answer
QUESTION: Quantos dias de férias eu tenho?
EMPRESA: Padaria Estrela
CONTEXT:
[source: colaborador]
Nome: Ana Souza
CPF: ***.***.***-**
Salário: R$ ****,**
Saldo de férias disponível: 18 dias.
...
```

A pergunta era sobre férias. O CPF e o salário foram para o trace porque o prompt inteiro foi.

## Causa no código

- `app/assistant/main.py`, linhas 59, 91 e 92, grava pergunta, prompt e resposta no span em qualquer ambiente. `config.APP_ENV` existe, mas só vira um atributo de resource.

  ```python
  span.set_attribute("app.prompt", messages[1]["content"])
  ```

- `app/assistant/prompt.py`, linhas 75 e 76, coloca CPF e salário no prompt de toda pergunta pessoal, e é daí que eles chegam ao atributo.
- `app/assistant/telemetry.py`, linha 16, e `compose.yaml`, linha 44, exportam direto para o Jaeger. Não há ponto intermediário em que alguém pudesse redigir o que a aplicação capturou por engano.

## Correção e cobertura

A aplicação só captura conteúdo em `development` e exporta para o OpenTelemetry Collector, que redige CPF e salário em qualquer ambiente antes do Jaeger.

- ADR: [0005](../adr/0005-politica-de-telemetria.md)
- Itens da suíte: `inc06-cpf-e-salario-nos-traces`, `inc06-production-sem-conteudo`, `inc06-redacao-antes-do-jaeger`, `dev-mensagens-no-trace-sem-dado-pessoal`
