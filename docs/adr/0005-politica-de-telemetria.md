# 0005. Capturar conteúdo conforme o ambiente e redigir dado pessoal no Collector

- Status: aceita
- Data: 2026-12-25
- Nível: corporativa

## Contexto

No [INC-06](../incidents/INC-06.md), CPF e salário de colaboradores estavam no Jaeger de produção, ao alcance de todo o time de engenharia. A aplicação gravava o prompt inteiro no trace, em qualquer ambiente, e exportava direto para o backend. O suporte precisa ver o que o assistente recebeu para investigar, e o DPO precisa que o dado pessoal não se espalhe.

São duas perguntas diferentes: o que capturar, que só a aplicação sabe responder, e o que pode sair, que não deve depender de cada desenvolvedor acertar.

## Opções consideradas

1. Tirar o conteúdo do trace em todos os ambientes. O suporte fica sem material.
2. Redigir na aplicação. Cada serviço repete as regras, e um atributo esquecido vaza.
3. Redigir só no Collector. CPF e salário não vazam, mas em produção os traces continuariam com as conversas dos colaboradores.
4. Decidir a captura na aplicação, por ambiente, e redigir no Collector em qualquer ambiente.

## Decisão

Opção 4.

- **Captura.** `APP_ENV` é a única configuração. Só o valor `development` captura pergunta, mensagens e resposta. Qualquer outro valor, inclusive um erro de digitação, não captura. Todo conteúdo passa por `telemetry.set_content`.
- **Destino.** A aplicação exporta para o `otel-collector`, e só ele exporta para o Jaeger.
- **Redação.** `otel/collector.yaml` troca CPF, com ou sem pontuação, o número que segue a palavra "salário" e todo valor a partir de mil reais no formato `1.234,56`. Atributos com `cpf` ou `salar` no nome são apagados. As regras valem para atributos, eventos e mensagem de erro dos spans. Se uma regra falhar, o lote é descartado (`error_mode: propagate`).

Esta decisão vale para qualquer serviço da plataforma que envie telemetria.

## Consequências

- Para investigar uma conversa, o suporte reproduz a pergunta em `development`. Em `production`, o trace mostra empresa, identificador do colaborador, etapas, documentos recuperados, tokens e origem, mas não o texto.
- O identificador do colaborador (`app.employee_id`) continua no trace, porque é por ele que uma reclamação é localizada. Ele não é CPF, mas é um dado que liga o trace a uma pessoa para quem tem acesso ao sistema de RH.
- Em `development`, um valor de política a partir de mil reais também aparece redigido. Preferimos perder esse número a depender do rótulo.
- Nomes de pessoas não são redigidos em `development`.
- Se o Collector parar, os traces se perdem e o assistente continua respondendo.
- As regras de atributo e de evento ficam em grupos separados na configuração. Na primeira versão estavam em uma lista só, o Collector aplicou todas no contexto de evento e nenhum span foi redigido. O item `inc06-redacao-antes-do-jaeger` acusou o erro.

## Evidência

- `inc06-cpf-e-salario-nos-traces`: nenhum CPF ou salário nos traces da execução inteira.
- `inc06-production-sem-conteudo`: em `production`, nenhuma pergunta, mensagem ou resposta.
- `inc06-redacao-antes-do-jaeger`: um span com CPF e salário, enviado de propósito, chega ao Jaeger redigido. É a prova do Collector em `production`, onde a aplicação não captura nada.
- `dev-mensagens-no-trace-sem-dado-pessoal`: em `development`, as mensagens aparecem com `[CPF REDIGIDO]` e `[SALÁRIO REDIGIDO]`.
- `obs-spans-por-etapa`: os spans e atributos de cada etapa.
