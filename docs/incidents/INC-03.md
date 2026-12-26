# INC-03: benefício revogado continua sendo oferecido

Relato: [incidents/INC-03](../../incidents/INC-03-politica-revogada.md)

## Reprodução na aplicação recebida

Com o código da tag `v1-baseline`, a partir de um ambiente limpo:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-ana "Qual o valor do auxílio academia?"
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-estrela"
ask tok-carlos "Qual o valor do auxílio academia?"
ask tok-ana "Como funciona o auxílio academia da empresa?"
docker compose exec -T postgres psql -U vereda -d vereda \
  -c "SELECT c.tenant_id, c.doc_id, c.ordinal, d.doc_id IS NULL AS orfao FROM chunks c LEFT JOIN documents d USING (tenant_id, doc_id) WHERE c.doc_id='auxilio-academia'"

ask tok-bruno "Qual o valor do auxílio home office?"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-boreal" -H "Content-Type: application/json" \
  -d '{"doc_id": "home-office", "title": "Trabalho híbrido", "content": "## Auxílio home office\nO auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido."}'
ask tok-daniela "Qual o valor do auxílio home office?"
ask tok-daniela "Quem trabalha em regime híbrido recebe auxílio de quanto por mês?"
```

## O que foi observado

A remoção respondeu com sucesso, e a resposta já traz a pista: a reindexação só fala dos documentos que restaram.

```
{"doc_id":"auxilio-academia","reindex":{"indexed":[],"unchanged":["ferias","home-office","plano-saude","vale-refeicao"]}}
```

| Pergunta depois da mudança | Resposta | `origin` |
|---|---|---|
| Já feita, sobre o documento removido | "O auxílio academia é de R$ 80,00 por mês, ...", citando `auxilio-academia` | `exact_cache` |
| Nova, sobre o documento removido | a mesma, citando `auxilio-academia` | `model` |
| Já feita, sobre o documento alterado | "... R$ 150,00 por mês ..." (valor antigo) | `exact_cache` |
| Nova, sobre o documento alterado | "... R$ 200,00 por mês ..." (valor novo) | `model` |

O banco confirma os trechos órfãos:

```
 tenant_id |      doc_id      | ordinal | orfao
-----------+------------------+---------+-------
 estrela   | auxilio-academia |       0 | t
 estrela   | auxilio-academia |       1 | t
```

## Causa no código

São duas causas, uma para cada `origin` da tabela:

1. O índice não trata remoção. Em `app/assistant/knowledge.py`, `reindex` (linhas 78 a 103) percorre só o que está em `documents`. Um documento alterado passa pelo `DELETE FROM chunks` da linha 94; um documento que deixou de existir nunca entra no laço, e seus trechos ficam em `chunks`.

   ```python
       for doc_id, title, content, doc_hash in documents:   # linha 87
   ```

2. As respostas guardadas não acompanham a base. As rotas `publish_document` e `revoke_document` (`app/assistant/main.py`, linhas 111 e 120 a 122) mudam a base e não tocam em `answer_cache` nem em `semantic_cache`, e a chave do cache não diz de qual versão da base a resposta saiu.

## Correção e cobertura

`reindex` remove do índice o que não existe mais em `documents`, e cada mudança no índice apaga as respostas guardadas da empresa na mesma transação.

- ADR: [0002](../adr/0002-invalidacao-de-derivados-da-base.md)
- Itens da suíte: `inc03-remocao-pergunta-ja-feita`, `inc03-remocao-pergunta-nova`, `inc03-alteracao-pergunta-ja-feita`
- Não regressão: `reg-publicacao-preserva-cache-da-outra-empresa`
