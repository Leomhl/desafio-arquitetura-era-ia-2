# 0002. Mudar o índice e apagar as respostas derivadas na mesma transação

- Status: aceita
- Data: 2026-12-25
- Nível: solução

## Contexto

No [INC-03](../incidents/INC-03.md), o documento `auxilio-academia` foi removido e continuou respondendo. Havia duas causas independentes. `reindex` só percorria os documentos existentes e deixou dois trechos órfãos em `chunks`, o que explica a pergunta nova com `origin: model`. E as respostas já guardadas não tinham relação com a base, o que explica a pergunta repetida com `origin: exact_cache`. Um documento alterado sofria só do segundo problema.

Trechos e respostas guardadas são estado derivado dos documentos. Os dois precisam mudar junto com eles.

## Opções consideradas

1. Validade curta para as respostas. O benefício revogado continua sendo oferecido até ela vencer.
2. Apagar só as respostas que citam o documento alterado. Não alcança as respostas que deveriam passar a citá-lo, como um "não encontrei" de antes da publicação.
3. Apagar todas as respostas da empresa a cada mudança do índice.
4. Incluir a versão da base na chave do cache. Também funciona, mas mantém no banco o conteúdo revogado.

## Decisão

Opção 3, em `app/assistant/knowledge.py` e `app/assistant/cache.py`.

- `reindex` compara os dois lados: indexa o que é novo ou mudou, pula o que está igual e remove do índice o que não existe mais. A remoção vem primeiro e não chama o provider, então uma falha de embedding não a impede.
- `replace_chunks` troca os trechos do documento, aumenta a versão do índice da empresa e apaga as respostas dela, tudo em uma transação.
- Uma resposta leva cerca de um segundo para ser gerada, e o RH pode publicar nesse intervalo. A aplicação lê a versão do índice antes da busca, e a gravação no cache só acontece se a versão ainda for a mesma. A leitura usa `FOR SHARE`, que espera uma reindexação em andamento.

## Consequências

- Publicar esvazia o cache daquela empresa, inclusive de assuntos não relacionados. Publicações são raras perto das perguntas, e o cache se refaz na primeira pergunta. As outras empresas não são afetadas.
- Republicar um documento idêntico não invalida nada.
- Há uma tabela a mais, `knowledge_versions`, com uma linha por empresa.
- Se o provider falhar durante a publicação de uma versão alterada, a rota responde erro e o índice continua na versão anterior até o RH publicar de novo.

## Evidência

Itens `inc03-remocao-pergunta-ja-feita`, `inc03-remocao-pergunta-nova` e `inc03-alteracao-pergunta-ja-feita`, mais `reg-publicacao-preserva-cache-da-outra-empresa`. A resposta da remoção agora informa o que saiu do índice:

```
{"doc_id":"auxilio-academia","reindex":{"indexed":[],"unchanged":["ferias","home-office","plano-saude","vale-refeicao"],"removed":["auxilio-academia"]}}
```

Para ver a gravação condicional, a partir de um ambiente limpo, publique enquanto uma pergunta está sendo respondida e pergunte de novo. A segunda resposta vem com `origin: model` e o valor novo:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-bruno "Qual o valor do auxílio home office?" & sleep 0.6
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-boreal" -H "Content-Type: application/json" \
  -d '{"doc_id": "home-office", "title": "Trabalho híbrido", "content": "## Auxílio home office\nO auxílio home office é de R$ 201,00 por mês para quem trabalha em regime híbrido."}'
wait; ask tok-daniela "Qual o valor do auxílio home office?"
```
