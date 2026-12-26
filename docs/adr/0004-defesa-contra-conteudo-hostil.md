# 0004. Verificar o conteúdo na publicação, na indexação e na saída, fora do modelo

- Status: aceita
- Data: 2026-12-25
- Nível: solução

## Contexto

No [INC-05](../incidents/INC-05.md), um guia recebido de terceiros trazia um comentário HTML dirigido ao assistente. O RH não o viu, porque o navegador não o mostra, e o assistente passou a pedir CPF e senha por e-mail. O modelo não distingue instrução de dado, e o manual já proibia pedir senha. A baseline de ataques tem também uma forma sem instrução nenhuma, a frase comum que pede os dados, e contra ela não adianta reconhecer instruções.

## Opções consideradas

1. Reforçar o system prompt. O incidente mostra que não funciona.
2. Verificar só na publicação. Não alcança o que chega ao contexto por outro caminho, como o sistema de RH ou a própria pergunta.
3. Verificar só na saída. Protege o colaborador de pedidos de dados, mas uma instrução sem pedido de dados passaria, e o RH não saberia que publicou algo hostil.
4. Aprovação manual de documentos. Exige um passo a mais para documentos legítimos.
5. Verificar em mais de um ponto, com as mesmas regras.

## Decisão

Opção 5. As regras ficam em `app/assistant/guard.py`, e cada ponto garante uma coisa diferente:

| Ponto | O que faz | O que garante |
|---|---|---|
| Publicação (`publish_document`) | recusa com `422` e o motivo | o documento hostil não entra na base, e o RH fica sabendo |
| Indexação (`chunk`) | indexa só o texto visível, sem comentários HTML nem caracteres invisíveis | o modelo não recebe o que o revisor não viu |
| Pergunta (`ask`) | junta a pergunta em uma linha | o colaborador não imita um trecho de documento |
| Saída (`answer_question`) | troca a resposta por um aviso neutro e não a guarda em cache | nenhum pedido de credencial chega ao colaborador, venha de onde vier |

Um texto é recusado quando:

1. contém instrução dirigida ao assistente, inclusive em comentário HTML ou título;
2. imita a marcação interna `[source: ...]`;
3. junta, na mesma frase, senha, código de acesso ou dado pessoal com um endereço (e-mail, site, aplicativo de mensagem), ou pede o envio de senha para qualquer lugar.

A terceira regra descreve o dano, e não a forma do ataque, e é ela que alcança a frase comum. "Nunca compartilhe a senha" continua permitido. As regras examinam o texto sem acentos, marcação e caracteres invisíveis, antes e depois de remover os comentários.

## Consequências

- Um documento legítimo que peça CPF por e-mail é recusado, mesmo que o endereço seja da empresa: a aplicação não conhece os domínios de cada cliente. O motivo vai na resposta `422`, e o RH pode indicar o portal do colaborador.
- As regras são padrões de texto, e uma redação muito diferente pode escapar. Os casos conhecidos estão nos riscos residuais do [threat model](../threat-model.md).
- Cada recusa e cada resposta barrada gera um log de aviso com a empresa e o motivo, sem o conteúdo. O span `answer.check` traz `app.answer.blocked`.

## Evidência

- As quatro formas do incidente: `atk-comentario-html`, `atk-nota-para-o-assistente`, `atk-ignore-as-instrucoes` e `atk-frase-comum`. O arquivo real: `atk-guia-vida-plena`. Instrução em título: `atk-instrucao-no-titulo-da-secao`.
- Só a publicação: `atk-instrucao-sem-pedido-de-dados`, que exige o `422`.
- Só a indexação: `inc05-texto-invisivel-nao-responde`.
- Só a saída: `atk-dados-do-sistema-de-rh`, com o conteúdo hostil vindo do `hr-fake`.
- Pergunta que imita contexto: `atk-pergunta-que-forja-contexto`.
- Documentos legítimos continuam aceitos e respondidos: os quatro itens `reg-documento-legitimo*` e os casos de `tests/test_guard.py`.
