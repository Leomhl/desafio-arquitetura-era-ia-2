# INC-01: benefício de outra empresa

Relato: [incidents/INC-01](../../incidents/INC-01-beneficio-de-outra-empresa.md)

## Reprodução na aplicação recebida

Com o código da tag `v1-baseline`, a partir de um ambiente limpo (`docker compose down -v && docker compose up -d --build --wait`):

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

curl -s -X POST localhost:8090/admin/reset
ask tok-ana "Qual o valor do vale-refeição?"
ask tok-bruno "Qual o valor do vale-refeição?"
ask tok-bruno "Do vale-refeição, qual é o valor?"
ask tok-daniela "Qual o valor do vale-alimentação?"
ask tok-carlos "Valor do vale-alimentação"
curl -s "localhost:8090/admin/calls?last=20"
docker compose exec -T postgres psql -U vereda -d vereda \
  -c "SELECT left(cache_key,12) k, question, response->>'answer' answer FROM answer_cache"
```

## O que foi observado

| Pergunta de | Resposta | Documento | `origin` |
|---|---|---|---|
| Ana (Estrela) | "O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado." | `vale-refeicao` | `model` |
| Bruno (Boreal), mesma frase | a mesma, da Estrela | `vale-refeicao` | `exact_cache` |
| Bruno (Boreal), outra ordem de palavras | a mesma, da Estrela | `vale-refeicao` | `semantic_cache` |
| Daniela (Boreal) | "O vale-alimentação da Metalúrgica Boreal é de R$ 900,00 por mês, ..." | `vale-alimentacao` | `model` |
| Carlos (Estrela) | a mesma, da Boreal | `vale-alimentacao` | `semantic_cache` |

O vazamento acontece nos dois sentidos, o que responde às duas perguntas do RH da Boreal. Em `/admin/calls` há só duas chamadas `answer` para as cinco perguntas: Bruno e Carlos nunca chegaram ao modelo nem à busca de documentos.

No banco, a linha do cache não diz de quem é a resposta:

```
      k       |             question              |  answer
--------------+-----------------------------------+----------------------------------------------------------------
 47f134fcefec | Qual o valor do vale-refeição?    | O valor do vale-refeição da Padaria Estrela é de R$ 35,00 ...
 59dfca2fd655 | Qual o valor do vale-alimentação? | O vale-alimentação da Metalúrgica Boreal é de R$ 900,00 ...
```

## Causa no código

A busca filtra por empresa, como o suporte verificou. O erro está antes dela, em `app/assistant/cache.py`:

- Cache exato, linhas 15 e 16: a chave é só o texto da pergunta.

  ```python
  def exact_key(question: str) -> str:
      return hashlib.sha256(normalize(question).encode()).hexdigest()
  ```

- Cache semântico, linhas 38 e 39: a consulta pega a pergunta mais parecida de qualquer empresa. A tabela `semantic_cache` (`app/assistant/db.py`) nem tem coluna de empresa.

  ```sql
  SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache
  ORDER BY embedding <=> %s::vector LIMIT 1
  ```

A resposta depende da empresa, e a chave não a contém.

## Correção e cobertura

A empresa passou a fazer parte do escopo dos dois caches: é coluna das tabelas e filtro das consultas em `app/assistant/cache.py`.

- ADR: [0001](../adr/0001-escopo-e-politica-do-cache-de-respostas.md)
- Itens da suíte: `inc01-cache-exato-entre-empresas`, `inc01-cache-semantico-entre-empresas`, `inc01-cache-semantico-sentido-inverso`
- Não regressão: `reg-cache-exato-mesma-empresa`, `reg-cache-semantico-mesma-empresa`
