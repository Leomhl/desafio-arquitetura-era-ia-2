# 0003. Pôr o que é fixo no começo do prompt e a data no fim das instruções

- Status: aceita
- Data: 2026-12-25
- Nível: software

## Contexto

No [INC-04](../incidents/INC-04.md), o custo por chamada passou de US$ 0,0013 para US$ 0,0045 a partir de 12/08, dia em que a data e a hora entraram na primeira linha do system prompt. O provider cobra a 10% do preço o prefixo já visto nos últimos 5 minutos, a partir de 1.024 tokens. Com a hora no começo, com microssegundos, não há prefixo em comum e `cached_tokens` é sempre 0.

A data e a hora continuam sendo necessárias em toda chamada.

## Opções consideradas

1. Tirar a data. Desfaz uma feature pedida pelo produto.
2. Arredondar a data para o dia. O prefixo se manteria durante o dia, mas o modelo perderia a hora.
3. Manter a data completa e colocá-la depois do manual fixo.

## Decisão

Opção 3. Em `app/assistant/prompt.py`, `system_prompt` devolve o manual e, na última linha, a data e a hora. A pergunta e os trechos, que mudam a cada chamada, já ficavam depois, na mensagem do usuário.

## Consequências

- O manual inteiro passa a ser lido do cache do provider nas chamadas seguidas.
- O ganho depende de chamadas a menos de 5 minutos uma da outra. A primeira depois disso paga o preço cheio.
- Qualquer texto variável acrescentado antes do fim do manual, inclusive o nome da empresa, traz o problema de volta.

## Evidência

Item `inc04-prefixo-no-cache-do-provider`: a segunda chamada `answer` precisa ter `cached_tokens` de no mínimo 1.024. Que o modelo continua recebendo a data e a hora é provado por `dev-modelo-recebe-data-e-hora`, que compara o horário no trace de cada chamada com o início do span (roda com a aplicação em `development`).

As mesmas duas perguntas seguidas, antes e depois, em `/admin/calls`:

| 2ª chamada `answer` | `input_tokens` | `cached_tokens` | `cost_usd` | `duration_ms` |
|---|---|---|---|---|
| Aplicação recebida | 1643 | 0 | 0.0045175 | 1369 |
| Depois da mudança | 1642 | 1408 | 0.001347 | 805 |

O custo volta ao patamar anterior a 12/08 (US$ 0,0013 por chamada).
