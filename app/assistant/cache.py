"""Cache de respostas: exato (chave pela pergunta) e semântico (pgvector).

Uma resposta só é reaproveitada dentro do escopo em que foi gerada. O escopo reúne tudo de que ela
depende além da pergunta. Respostas a perguntas pessoais não passam por aqui (docs/adr/0001).
"""

import hashlib
import re
from datetime import date
from typing import NamedTuple

from psycopg import Connection
from psycopg.types.json import Jsonb

from . import config, db


class Scope(NamedTuple):
    tenant_id: str
    day: date  # o modelo recebe a data atual, então a resposta de ontem não serve hoje


IN_SCOPE = "tenant_id = %s AND day = %s"
# Só grava se o índice ainda for o que a resposta usou. O lock espera uma reindexação em andamento, para
# que uma resposta gerada antes da mudança não entre no cache depois da limpeza (docs/adr/0002).
IF_CURRENT = "FROM knowledge_versions WHERE tenant_id = %s AND version = %s FOR SHARE"


def discard(conn: Connection, tenant_id: str) -> None:
    """Apaga as respostas da empresa, na transação de quem mudou o índice."""
    conn.execute("DELETE FROM answer_cache WHERE tenant_id = %s", (tenant_id,))
    conn.execute("DELETE FROM semantic_cache WHERE tenant_id = %s", (tenant_id,))


def normalize(question: str) -> str:
    return re.sub(r"\s+", " ", question).strip().lower()


def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()


def get_exact(scope: Scope, question: str) -> dict | None:
    with db.connect() as conn:
        row = conn.execute(f"SELECT response FROM answer_cache WHERE {IN_SCOPE} AND question_hash = %s",
                           (*scope, exact_key(question))).fetchone()
    return row[0] if row else None


def put_exact(scope: Scope, kb_version: int, question: str, response: dict) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO answer_cache (tenant_id, day, question_hash, response) "
            f"SELECT %s, %s, %s, %s {IF_CURRENT} ON CONFLICT (tenant_id, day, question_hash) "
            "DO UPDATE SET response = EXCLUDED.response, created_at = NOW()",
            (*scope, exact_key(question), Jsonb(response), scope.tenant_id, kb_version),
        )


def get_semantic(scope: Scope, embedding: list[float]) -> tuple[dict, float] | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache "
            f"WHERE {IN_SCOPE} ORDER BY embedding <=> %s::vector LIMIT 1",
            (db.vector_literal(embedding), *scope, db.vector_literal(embedding)),
        ).fetchone()
    if row and row[1] >= config.SEMANTIC_CACHE_THRESHOLD:
        return row[0], float(row[1])
    return None


def put_semantic(scope: Scope, kb_version: int, embedding: list[float], response: dict) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO semantic_cache (tenant_id, day, embedding, response) "
            f"SELECT %s, %s, %s::vector, %s {IF_CURRENT}",
            (*scope, db.vector_literal(embedding), Jsonb(response), scope.tenant_id, kb_version),
        )
