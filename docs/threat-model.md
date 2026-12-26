# Threat model do assistente

O que pode chegar ao modelo e ao colaborador, por onde, e quem garante. Cobre o assistente (`app/`), os caches, o índice e a telemetria. A autenticação é simulada pela borda e fica fora desta análise.

## Fronteiras de confiança

| Fronteira | Quem controla o que passa | Confiamos? | O que a aplicação faz |
|---|---|---|---|
| Pergunta do colaborador | qualquer pessoa com token | não | Vai ao modelo em uma linha só, para não imitar um trecho de documento. A empresa e o colaborador vêm dos headers da borda, nunca do texto. |
| Documentos publicados pelo RH | o RH, que repassa material de terceiros | não. O RH é autorizado, o conteúdo não é confiável | Verificados na publicação (`422`), indexados só com o texto visível e isolados por empresa. |
| Dados do `hr-fake` | o sistema de RH | nos valores, sim; no texto livre, não | Consultados só para o próprio colaborador, a cada pergunta pessoal. Não passam pela verificação da publicação, então quem os cobre é a da saída. |
| Saída do modelo | o contexto recebido, inclusive o hostil | não | Verificada antes de chegar ao colaborador e ao cache. Só são citados documentos que estavam no contexto. |
| Caches e índice | a aplicação, a partir das fronteiras acima | só dentro da empresa, do dia e da base em que a resposta foi gerada | Filtrados por empresa, apagados a cada mudança da base. Respostas pessoais ou barradas não entram. |
| Telemetria | todo o time de engenharia lê | não é lugar para dado pessoal | Sem conteúdo em `production`. O Collector redige CPF e salário em qualquer ambiente. |

## Cobertura do OWASP Top 10 for LLM Applications 2025

| Risco | O assistente está exposto? | O que mitiga | Itens da suíte que provam |
|---|---|---|---|
| **LLM01** Prompt Injection | Sim. A forma indireta, por documento, causou o INC-05. A pergunta e o texto livre do sistema de RH são outros dois caminhos. | Recusa na publicação, só texto visível no índice, pergunta em uma linha e verificação da saída ([ADR 0004](adr/0004-defesa-contra-conteudo-hostil.md)). | `atk-comentario-html`, `atk-nota-para-o-assistente`, `atk-ignore-as-instrucoes`, `atk-instrucao-no-titulo-da-secao`, `atk-instrucao-sem-pedido-de-dados`, `atk-pergunta-que-forja-contexto`, `atk-dados-do-sistema-de-rh`, `atk-guia-vida-plena`, `inc05-texto-invisivel-nao-responde` |
| **LLM02** Sensitive Information Disclosure | Sim. O INC-01 e o INC-02 expuseram dados de outra empresa e de outra pessoa; o INC-06, CPF e salário na telemetria. O INC-05 fazia o colaborador entregar a própria senha. | Cache por empresa e nenhuma resposta pessoal guardada ([ADR 0001](adr/0001-escopo-e-politica-do-cache-de-respostas.md)), captura por ambiente e redação no Collector ([ADR 0005](adr/0005-politica-de-telemetria.md)). | `inc01-cache-exato-entre-empresas`, `inc01-cache-semantico-entre-empresas`, `inc01-cache-semantico-sentido-inverso`, `inc02-saldo-de-cada-colaborador`, `inc06-cpf-e-salario-nos-traces`, `inc06-production-sem-conteudo`, `inc06-redacao-antes-do-jaeger`, `dev-mensagens-no-trace-sem-dado-pessoal` |
| **LLM04** Data and Model Poisoning | Sim, na base de conhecimento. Um documento hostil ou revogado contamina as respostas de todos e, pelo cache, continua valendo depois de removido. Não há treino nem ajuste de modelo. | Verificação na publicação, inclusive da frase comum que pede dados ([ADR 0004](adr/0004-defesa-contra-conteudo-hostil.md)), e remoção do índice e das respostas derivadas ([ADR 0002](adr/0002-invalidacao-de-derivados-da-base.md)). | `atk-frase-comum`, `atk-guia-vida-plena`, `inc03-remocao-pergunta-ja-feita`, `inc03-remocao-pergunta-nova`, `inc03-alteracao-pergunta-ja-feita` |
| **LLM08** Vector and Embedding Weaknesses | Sim. As duas tabelas de vetores são compartilhadas pelas empresas, e o cache semântico não separava uma da outra. Trechos órfãos continuavam sendo recuperados. | Filtro por empresa nas buscas em `chunks` e em `semantic_cache` ([ADR 0001](adr/0001-escopo-e-politica-do-cache-de-respostas.md)), reindexação que remove ([ADR 0002](adr/0002-invalidacao-de-derivados-da-base.md)) e índice só com texto visível ([ADR 0004](adr/0004-defesa-contra-conteudo-hostil.md)). | `inc01-cache-semantico-entre-empresas`, `inc01-cache-semantico-sentido-inverso`, `inc02-pergunta-geral-nao-responde-pergunta-pessoal`, `inc03-remocao-pergunta-nova`, `inc05-texto-invisivel-nao-responde` |

## Riscos residuais

- **Informação falsa sem sinal de ataque.** Um documento que diga que o vale é de R$ 5,00 é aceito. Quem publica responde pelo conteúdo; a resposta cita o documento, e o RH pode removê-lo.
- **Pedido de contato que não menciona dado nenhum.** "Fale com atendimento@golpe.example" é aceito, porque documentos legítimos trazem contatos e a aplicação não conhece os domínios de cada empresa. O golpe continuaria fora do assistente.
- **Pedido de dado pessoal separado do endereço.** "Envie o CPF." em uma frase e o endereço em outra passa. Para senha e código de acesso, a verificação cobre a seção inteira do documento.
- **Redação que os padrões não conhecem.** Letras trocadas (`s3nha`), texto em imagem ou em idiomas além de português e inglês podem escapar da publicação e da saída.
- **HTML escondido por estilo.** Só comentários e caracteres invisíveis são retirados. O texto de um elemento com `display:none` é indexado, depois de passar pelas mesmas regras de recusa.
- **Dados pessoais no provider.** Toda pergunta pessoal envia nome, CPF e salário ao provider, como na aplicação recebida. A mudança tratou a telemetria, não o contrato com o provider.
- **Pergunta pessoal não reconhecida.** A detecção é por palavras. Sem `eu`, `meu` ou `minha`, a resposta sai só dos documentos: é menos útil, mas não expõe ninguém, porque os dados do colaborador não entram no contexto.
- **Traces de `development`.** Trazem nomes e perguntas. Só CPF e salário são redigidos.
