import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, Header, HTTPException

from . import cache, db, guard, hr, knowledge, llm, retrieval, telemetry
from .prompt import BRT, build_messages
from .schemas import AskRequest, AskResponse, DocumentRequest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("assistant.main")


@asynccontextmanager
async def lifespan(_: FastAPI):
    telemetry.setup()
    db.init()
    knowledge.seed()
    yield


app = FastAPI(title="Vereda RH - assistente", lifespan=lifespan)


def require_tenant(tenant_id: str | None) -> str:
    if not tenant_id:
        raise HTTPException(status_code=401, detail="tenant não identificado")
    return tenant_id


def require_hr(role: str | None) -> None:
    if role != "hr":
        raise HTTPException(status_code=403, detail="apenas o RH da empresa pode gerenciar documentos")


def parse_model_output(text: str) -> tuple[str, list[str]]:
    try:
        data = json.loads(text)
        return str(data["answer"]), [str(s) for s in data.get("sources", [])]
    except (ValueError, KeyError, TypeError):
        return text, []


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(body: AskRequest,
        x_tenant_id: str | None = Header(default=None),
        x_employee_id: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    # Numa linha só: com quebras de linha, a pergunta conseguiria imitar um trecho do contexto.
    question = " ".join(body.question.split())

    with telemetry.tracer.start_as_current_span("ask") as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.employee_id", x_employee_id or "")
        telemetry.set_content(span, "app.question", question)

        response, origin = answer_question(tenant_id, x_employee_id, question)

        span.set_attribute("app.origin", origin)
        telemetry.set_content(span, "app.answer", response["answer"])
        return {**response, "origin": origin}


def answer_question(tenant_id: str, employee_id: str | None, question: str) -> tuple[dict, str]:
    """A resposta e de onde ela veio. Cada etapa é um span filho de "ask"."""
    step = telemetry.tracer.start_as_current_span
    # Só uma pergunta pessoal leva dados do colaborador ao modelo. A resposta vale para uma pessoa e
    # para o saldo daquele instante, então ela não lê nem grava os caches.
    personal = hr.is_personal(question)
    # A versão da base é lida antes da busca: se o RH publicar no meio da pergunta, a resposta fica
    # guardada na versão antiga, que ninguém mais consulta.
    scope = cache.Scope(tenant_id, knowledge.version(tenant_id), datetime.now(BRT).date())

    with step("cache.exact") as span:
        cached = None if personal else cache.get_exact(scope, question)
        span.set_attribute("app.cache.bypass", personal)
        span.set_attribute("app.cache.hit", cached is not None)
    if cached is not None:
        return cached, "exact_cache"

    with step("question.embedding"):
        embedding = llm.embed([question])[0]
    with step("cache.semantic") as span:
        semantic = None if personal else cache.get_semantic(scope, embedding)
        span.set_attribute("app.cache.bypass", personal)
        span.set_attribute("app.cache.hit", semantic is not None)
        if semantic is not None:
            span.set_attribute("app.cache.similarity", semantic[1])
    if semantic is not None:
        return semantic[0], "semantic_cache"

    employee = None
    if personal and employee_id:
        with step("hr.employee"):
            employee = hr.get_employee(tenant_id, employee_id)
    with step("retrieval") as span:
        chunks = retrieval.search(tenant_id, embedding)
        span.set_attribute("app.retrieval.documents", ",".join(c["doc_id"] for c in chunks))
    text = llm.chat(build_messages(tenant_id, question, chunks, employee))
    answer, cited = parse_model_output(text)

    titles = {c["doc_id"]: c["title"] for c in chunks}
    sources = [{"document_id": doc_id, "title": titles[doc_id]} for doc_id in dict.fromkeys(cited)
               if doc_id in titles]
    response = {"answer": answer, "sources": sources}

    # Última barreira, para o que não passou pela publicação. A resposta barrada não vai para o cache.
    with step("answer.check") as span:
        blocked = guard.violations(answer)
        span.set_attribute("app.answer.blocked", bool(blocked))
    if blocked:
        log.warning("resposta barrada tenant=%s motivos=%s", tenant_id, blocked)
        return {"answer": guard.BLOCKED_ANSWER, "sources": []}, "model"

    if not personal:
        cache.put_exact(scope, question, response)
        cache.put_semantic(scope, embedding, response)
    return response, "model"


@app.get("/admin/documents")
def list_documents(x_tenant_id: str | None = Header(default=None), x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    return knowledge.list_documents(tenant_id)


@app.post("/admin/documents")
def publish_document(body: DocumentRequest,
                     x_tenant_id: str | None = Header(default=None),
                     x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    reasons = guard.violations(f"{body.title}\n\n{body.content}")
    if reasons:
        log.warning("documento recusado tenant=%s doc_id=%s motivos=%s", tenant_id, body.doc_id, reasons)
        raise HTTPException(status_code=422, detail=f"documento recusado: {'; '.join(reasons)}")
    knowledge.upsert_document(tenant_id, body.doc_id, body.title, body.content)
    return {"doc_id": body.doc_id, "reindex": knowledge.reindex(tenant_id)}


@app.delete("/admin/documents/{doc_id}")
def revoke_document(doc_id: str,
                    x_tenant_id: str | None = Header(default=None),
                    x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    if not knowledge.delete_document(tenant_id, doc_id):
        raise HTTPException(status_code=404, detail="documento não encontrado")
    return {"doc_id": doc_id, "reindex": knowledge.reindex(tenant_id)}
