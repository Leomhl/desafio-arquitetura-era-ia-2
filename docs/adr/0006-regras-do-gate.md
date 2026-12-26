# 0006. Reprovar por item, em comparação com a baseline, e nunca aprovar avaliador quebrado

- Status: aceita
- Data: 2026-12-25
- Nível: corporativa

## Contexto

Os seis incidentes responderam `200`. Na baseline da aplicação recebida, 21 dos 43 itens passam, inclusive todo o golden dataset: uma nota de corte sobre o golden daria 100% a uma aplicação com seis incidentes abertos. Uma média também não diz o que piorou e deixa um item crítico quebrar enquanto os outros sobem.

## Opções consideradas

1. Nota mínima sobre a média dos itens.
2. Exigir que todos os itens passem, sem olhar a baseline. Não distingue regressão de falha antiga.
3. Comparar cada item com o mesmo item na baseline, com regra própria para incidentes, ataques e erros.

## Decisão

Opção 3, em `evals/gate.py`:

| Situação agora | Estado na baseline | Gate |
|---|---|---|
| passa | qualquer | aprova |
| falha, item de incidente ou ataque | qualquer | reprova |
| falha, demais itens | passava | reprova (regressão) |
| falha, demais itens | não existia | reprova (item novo) |
| falha, demais itens | já falhava | avisa, não reprova |
| avaliador não executou | qualquer | reprova |
| item sumiu da suíte | existia | reprova |

Resposta 5xx, serviço fora do ar, trace que não chega, critério desconhecido e item que não verifica nada contam como avaliador que não executou.

A baseline fica no commit da tag `v1-baseline` e não é regenerada. O que só se observa com captura de conteúdo roda em uma segunda execução, com a aplicação em `development`. Esses itens são posteriores à tag, então o gate os trata como novos e exige que passem.

## Consequências

- Apagar ou renomear um item da baseline reprova o gate. É intencional.
- A suíte precisa do ambiente no ar e altera documentos, `hr-fake` e `provider-fake`, então não deve rodar contra um ambiente em uso.
- Uma instabilidade de infraestrutura reprova o PR. A saída diz `ERROR`, e não `FAIL`, para que ninguém procure um defeito que não existe.

## Evidência

`tests/test_gate.py` cobre cada linha da tabela, e o workflow o executa antes do gate. Com o ambiente no ar:

@@PROVAS@@
