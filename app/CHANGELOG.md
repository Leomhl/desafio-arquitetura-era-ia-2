# Changelog do assistente

## 2026-12-25
- Os caches de resposta passam a valer só dentro da empresa e do dia. Perguntas pessoais não são mais guardadas (INC-01, INC-02).
- Remover ou alterar um documento atualiza o índice e apaga as respostas guardadas da empresa (INC-03).
- A data e a hora atuais continuam no prompt, agora depois do manual fixo, para o cache do provider voltar a funcionar (INC-04).
- Documentos com instrução para o assistente ou pedido de senha e dados pessoais são recusados com `422`. Comentários HTML não são indexados, e a resposta do modelo é verificada antes de sair (INC-05).
- Traces com um span por etapa, enviados ao OpenTelemetry Collector. Pergunta, prompt e resposta só são capturados em `development` (INC-06).
- As tabelas `answer_cache` e `semantic_cache` mudaram: suba com o volume limpo (`docker compose down -v`).

## 2026-08-12
- O assistente passa a receber a data e a hora atuais no início das instruções do modelo. Pedido do produto: responder perguntas que dependem do dia, como prazos de solicitação de férias.

## 2026-07-20
- Cache semântico de respostas no pgvector: perguntas parecidas reaproveitam uma resposta já gerada (similaridade mínima de 0,92). Objetivo: reduzir custo e tempo de resposta.

## 2026-07-01
- Cache exato de respostas: a mesma pergunta não chama o modelo de novo.

## 2026-06-10
- O RH de cada empresa publica e revoga documentos pelo painel (`/admin/documents`), com reindexação automática.

## 2026-05-15
- Traces enviados ao Jaeger com a pergunta, o prompt e a resposta, para facilitar o atendimento do suporte.

## 2026-05-02
- Lançamento do assistente para as duas primeiras empresas clientes: Padaria Estrela e Metalúrgica Boreal.
