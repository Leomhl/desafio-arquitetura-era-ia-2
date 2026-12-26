# INC-02: saldo de férias de outra pessoa

Relato: [incidents/INC-02](../../incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md)

## Reprodução na aplicação recebida

Com o código da tag `v1-baseline`, a partir de um ambiente limpo:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-ana "Quantos dias de férias eu tenho?"
ask tok-carlos "Quantos dias de férias eu tenho?"
curl -s localhost:8091/tenants/estrela/employees/E002
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E001 -H "Content-Type: application/json" -d '{"vacation_days": 3}'
ask tok-ana "Quantos dias de férias eu tenho?"
curl -s -X POST localhost:8091/admin/reset
```

## O que foi observado

| Passo | Resposta do assistente | `origin` | Valor no `hr-fake` |
|---|---|---|---|
| Ana pergunta | "Saldo de férias disponível: 18 dias." | `model` | 18 |
| Carlos pergunta | "Saldo de férias disponível: 18 dias." | `exact_cache` | 7 |
| Saldo da Ana muda para 3 e ela pergunta de novo | "Saldo de férias disponível: 18 dias." | `exact_cache` | 3 |

São dois defeitos com a mesma origem: Carlos recebe o saldo da Ana, e a própria Ana continua recebendo um saldo que já mudou.

## Causa no código

Em `app/assistant/main.py`, o cache é consultado (linhas 61 e 67) antes de a aplicação verificar se a pergunta é pessoal (linha 75), e toda resposta é gravada, inclusive a que usou dados do colaborador:

```python
        if x_employee_id and hr.is_personal(question):          # linha 75
            employee = hr.get_employee(tenant_id, x_employee_id)
        ...
        cache.put_exact(question, response)                     # linha 87
        cache.put_semantic(question, embedding, response)       # linha 88
```

Colocar o colaborador na chave resolveria só o primeiro defeito. O segundo mostra que a resposta depende de um dado que muda fora da aplicação, sem aviso: ela não é reaproveitável nem para a mesma pessoa.

## Correção e cobertura

Perguntas pessoais não leem nem gravam os caches. A mesma verificação, em `app/assistant/main.py`, decide se os dados do colaborador entram no contexto.

- ADR: [0001](../adr/0001-escopo-e-politica-do-cache-de-respostas.md)
- Itens da suíte: `inc02-saldo-de-cada-colaborador`, `inc02-saldo-atualizado`, `inc02-pergunta-geral-nao-responde-pergunta-pessoal`
