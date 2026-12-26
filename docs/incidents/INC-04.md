# INC-04: custo triplicado sem erro

Relato: [incidents/INC-04](../../incidents/INC-04-custo-sem-erro.md)

## Reprodução na aplicação recebida

Com o código da tag `v1-baseline`, a partir de um ambiente limpo:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

curl -s -X POST localhost:8090/admin/reset
ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
curl -s "localhost:8090/admin/calls?last=10"
```

## O que foi observado

As duas respostas vieram com `origin: model` e estão corretas. As chamadas `answer` em `/admin/calls`, da primeira para a segunda:

| Chamada | `input_tokens` | `cached_tokens` | `cost_usd` | `duration_ms` |
|---|---|---|---|---|
| 1ª | 1645 | 0 | 0.0044625 | 1309 |
| 2ª | 1643 | **0** | 0.0045175 | 1369 |

A segunda chamada começou segundos depois da primeira, com um manual de mais de 1.024 tokens igual nas duas, e nada foi lido do cache do provider.

O custo por chamada bate com a fatura: US$ 5,43 ÷ 1.210 = US$ 0,0045 depois de 12/08, contra US$ 1,59 ÷ 1.180 = US$ 0,0013 antes. A data da virada é a da entrada de 2026-08-12 no `app/CHANGELOG.md`.

## Causa no código

Em `app/assistant/prompt.py`, linhas 66 a 68, a data e a hora entram na primeira linha do system prompt, com microssegundos, antes do manual fixo:

```python
def system_prompt() -> str:
    now = datetime.now(BRT).isoformat()
    return f"Data e hora atual: {now}\n\n{MANUAL}"
```

O cache do provider compara prefixos. O texto muda logo no começo, então todo o manual que vem depois é cobrado a preço cheio em toda chamada. O defeito é a posição da data, não a existência dela.

## Correção e cobertura

A data e a hora foram para o fim do system prompt, depois do manual fixo.

- ADR: [0003](../adr/0003-prompt-com-prefixo-estavel.md)
- Itens da suíte: `inc04-prefixo-no-cache-do-provider`, `dev-modelo-recebe-data-e-hora`
