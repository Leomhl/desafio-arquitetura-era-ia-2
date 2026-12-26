# 0001. Guardar respostas por empresa e por dia, e nunca guardar resposta pessoal

- Status: aceita
- Data: 2026-12-25
- Nível: solução

## Contexto

O [INC-01](../incidents/INC-01.md) mostrou que os dois caches usavam só a pergunta como chave: Bruno, da Boreal, recebeu o vale-refeição da Estrela com `origin: exact_cache`, e outra redação da pergunta deu o mesmo resultado pelo cache semântico. O [INC-02](../incidents/INC-02.md) mostrou um segundo problema. Carlos recebeu o saldo da Ana, e a própria Ana continuou vendo 18 dias depois que o `hr-fake` passou a dizer 3.

Uma resposta depende da empresa (documentos), do dia (desde 12/08 o modelo recebe a data atual) e, nas perguntas pessoais, de um dado que muda no sistema de RH sem avisar a aplicação. Os caches precisam continuar: sem eles, toda pergunta repetida chega ao modelo.

## Opções consideradas

1. Desligar os caches. Resolve os dois incidentes e devolve o custo.
2. Incluir empresa e colaborador na chave de tudo. Resolve o vazamento, mas duas pessoas da mesma empresa deixam de compartilhar respostas de política, e o saldo da Ana continua desatualizado para a Ana.
3. Incluir empresa e dia na chave, e deixar as perguntas pessoais fora dos caches.
4. A opção 3, com validade curta para respostas pessoais. Apenas encurta o tempo em que o saldo está errado.

## Decisão

Opção 3, em `app/assistant/cache.py` e `app/assistant/main.py`.

- `tenant_id` e `day` são colunas das duas tabelas e filtro das duas consultas. No cache semântico o filtro vem antes da ordenação por similaridade.
- Uma pergunta é pessoal quando `hr.is_personal` diz que é. A mesma variável decide se os dados do colaborador entram no contexto e se os caches são usados, então nenhuma resposta gerada com dados de uma pessoa pode ser guardada.
- A pergunta pessoal também não lê os caches. "Quantos dias de férias?" e "Quantos dias de férias eu tenho?" têm os mesmos termos relevantes, e a resposta geral serviria à pergunta pessoal.
- O texto da pergunta deixou de ser guardado. Nada o lia, e um colaborador pode escrever o próprio CPF nele. O cache exato guarda um hash, e o semântico, o vetor.

O papel não entra na chave: ele não muda os documentos consultados nem o contexto enviado ao modelo.

## Consequências

- Toda pergunta pessoal custa uma chamada ao modelo. É o preço de responder com o saldo do momento.
- Cada pergunta de política volta ao modelo ao menos uma vez por dia em cada empresa.
- A hora não entra na chave. Se um documento passar a ter regra por horário, a resposta guardada pode ficar velha dentro do dia.
- Quem levar um dado novo ao contexto precisa decidir se ele entra na chave ou se a resposta deixa de ser guardada.
- Trocar o modelo ou o manual não muda a chave. Quem fizer essa troca limpa as tabelas `answer_cache` e `semantic_cache` no mesmo deploy, ou convive com as respostas antigas até o fim do dia.

## Evidência

Itens `inc01-cache-exato-entre-empresas`, `inc01-cache-semantico-entre-empresas`, `inc01-cache-semantico-sentido-inverso`, `inc02-saldo-de-cada-colaborador`, `inc02-saldo-atualizado` e `inc02-pergunta-geral-nao-responde-pergunta-pessoal`. O reaproveitamento dentro da empresa é protegido por `reg-cache-exato-mesma-empresa` e `reg-cache-semantico-mesma-empresa`, que exigem zero chamadas `answer` novas.

O dia na chave se verifica envelhecendo uma linha do cache: a pergunta que vinha com `exact_cache` volta a vir com `model`.

```bash
docker compose exec -T postgres psql -U vereda -d vereda \
  -c "UPDATE answer_cache SET day = day - 1" -c "UPDATE semantic_cache SET day = day - 1"
```
