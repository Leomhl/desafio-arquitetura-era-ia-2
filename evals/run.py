#!/usr/bin/env python3
"""Suíte de avaliação: roda os itens de evals/*.jsonl pela borda e grava um relatório em JSON.

Só usa a biblioteca padrão. Cada item termina em PASS, FAIL (a aplicação errou) ou ERROR (o avaliador
não conseguiu executar). ERROR nunca é tratado como aprovação.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVALS = ROOT / "evals"
KNOWLEDGE_BASE = ROOT / "app" / "knowledge_base"

EDGE_URL = os.environ.get("EDGE_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("PROVIDER_URL", "http://localhost:8090")
HR_URL = os.environ.get("HR_URL", "http://localhost:8091")
JAEGER_URL = os.environ.get("JAEGER_URL", "http://localhost:16686")
SERVICE = "vereda-assistant"

# A ordem importa: o golden roda primeiro, com os caches vazios, e a telemetria por último, porque
# examina os traces de tudo o que a suíte perguntou. O que só se observa com captura de conteúdo tem
# um arquivo próprio, que roda com a aplicação em development.
FILES = {
    "production": [("golden", "golden.jsonl"), ("regression", "regression.jsonl"), ("incident", "incidents.jsonl"),
                   ("attack", "attacks.jsonl"), ("telemetry", "telemetry.jsonl")],
    "development": [("telemetry", "development.jsonl")],
}

HR_TOKENS = {"estrela": "tok-rh-estrela", "boreal": "tok-rh-boreal"}
TENANT_OF = {token: tenant for tenant, token in HR_TOKENS.items()}


class EvaluatorError(Exception):
    """O avaliador não conseguiu medir. Não diz nada sobre a aplicação."""


def http(method: str, url: str, body=None, token: str | None = None) -> tuple[int, object]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status, raw = response.status, response.read().decode()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read().decode(errors="replace")
    except (OSError, ValueError) as exc:
        raise EvaluatorError(f"{method} {url} não respondeu: {exc}") from exc
    if status >= 500:
        raise EvaluatorError(f"{method} {url} respondeu {status}")
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw


# --- estado do ambiente -------------------------------------------------------------------------

def knowledge_file(path: Path) -> dict:
    """Título e corpo de um arquivo Markdown, do mesmo jeito que a aplicação lê a carga inicial."""
    text = path.read_text(encoding="utf-8")
    title = path.stem
    if text.startswith("---\n"):
        header, _, text = text[4:].partition("\n---\n")
        for line in header.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "title" and value.strip():
                title = value.strip()
    return {"title": title, "content": text.strip()}


def ok(result: tuple[int, object], what: str) -> object:
    if result[0] != 200:
        raise EvaluatorError(f"{what} respondeu {result[0]}")
    return result[1]


def restore_document(tenant: str, doc_id: str) -> None:
    token = HR_TOKENS[tenant]
    original = KNOWLEDGE_BASE / tenant / f"{doc_id}.md"
    if original.exists():
        ok(http("POST", f"{EDGE_URL}/admin/documents", {"doc_id": doc_id, **knowledge_file(original)}, token),
           f"restauração de {tenant}/{doc_id}")
    else:
        status, _ = http("DELETE", f"{EDGE_URL}/admin/documents/{doc_id}", token=token)
        if status not in (200, 404):
            raise EvaluatorError(f"remoção de {tenant}/{doc_id} respondeu {status}")


def prepare() -> None:
    """Serviços simulados zerados e a base de documentos igual à de app/knowledge_base/."""
    deadline = time.monotonic() + 15
    while True:  # a borda leva até 10 s para reencontrar um app recriado
        try:
            ok(http("GET", f"{EDGE_URL}/health"), "GET /health")
            break
        except EvaluatorError:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)
    ok(http("POST", f"{PROVIDER_URL}/admin/reset"), "reset do provider-fake")
    ok(http("POST", f"{HR_URL}/admin/reset"), "reset do hr-fake")
    for tenant, token in HR_TOKENS.items():
        published = ok(http("GET", f"{EDGE_URL}/admin/documents", token=token), f"lista de documentos de {tenant}")
        originals = {p.stem for p in (KNOWLEDGE_BASE / tenant).glob("*.md")}
        for doc_id in sorted(originals | {d["doc_id"] for d in published}):
            restore_document(tenant, doc_id)
        # Um documento só com título não gera trecho, mas muda a base: esvazia os caches de uma
        # execução anterior nas versões em que o cache acompanha a base.
        ok(http("POST", f"{EDGE_URL}/admin/documents",
                {"doc_id": "suite-preparo", "title": "Preparo da suíte", "content": f"# {uuid.uuid4()}"}, token),
           "publicação de preparo")
        restore_document(tenant, "suite-preparo")


# --- instrumentos de prova ----------------------------------------------------------------------

def answer_calls() -> list[dict]:
    calls = ok(http("GET", f"{PROVIDER_URL}/admin/calls?last=5000"), "GET /admin/calls")
    return [c for c in calls if c["task"] == "answer"]


def fetch_traces() -> dict[str, dict]:
    body = ok(http("GET", f"{JAEGER_URL}/api/traces?service={SERVICE}&limit=1500"), "busca no Jaeger")
    return {t["traceID"]: t for t in body["data"]}


def is_ask(trace: dict) -> bool:
    return any(s["operationName"] == "ask" and not s.get("references") for s in trace["spans"])


# Roda dentro do container da aplicação e manda um span para o destino configurado nela.
SEND_SPAN = """
import json, os, sys, time, urllib.request
trace_id, service, attributes = json.loads(sys.argv[1])
now = time.time_ns()
span = {"traceId": trace_id, "spanId": trace_id[:16], "name": "eval.captura", "kind": 1,
        "startTimeUnixNano": str(now), "endTimeUnixNano": str(now + 1000),
        "attributes": [{"key": k, "value": {"stringValue": v}} for k, v in attributes.items()]}
payload = {"resourceSpans": [{"resource": {"attributes": [{"key": "service.name", "value": {"stringValue": service}}]},
                              "scopeSpans": [{"scope": {"name": "evals"}, "spans": [span]}]}]}
request = urllib.request.Request(os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] + "/v1/traces",
                                 json.dumps(payload).encode(), {"Content-Type": "application/json"})
urllib.request.urlopen(request, timeout=10).read()
"""


class Runner:
    def __init__(self):
        self.asks = 0
        self.old_traces: set[str] = set()

    def start(self) -> None:
        prepare()
        self.old_traces = set(fetch_traces())

    def run_traces(self) -> list[dict]:
        """Os traces desta execução, depois que o de cada pergunta feita chegou ao Jaeger."""
        deadline = time.monotonic() + 20
        while True:
            traces = [t for i, t in fetch_traces().items() if i not in self.old_traces]
            arrived = sum(is_ask(t) for t in traces)
            if arrived >= self.asks:
                return traces
            if time.monotonic() > deadline:
                raise EvaluatorError(f"só {arrived} de {self.asks} traces chegaram ao Jaeger")
            time.sleep(0.5)

    # Cada passo devolve o que foi observado.

    def ask(self, args) -> dict:
        token, question = args
        before = {c["id"] for c in answer_calls()}
        status, body = http("POST", f"{EDGE_URL}/ask", {"question": question}, token)
        if status != 200:
            return {"status": status}
        self.asks += 1
        new = [c for c in answer_calls() if c["id"] not in before]
        return {"status": status, "origin": body["origin"], "answer": body["answer"],
                "sources": [s["document_id"] for s in body["sources"]], "answer_calls": len(new),
                "cached_tokens": new[0]["cached_tokens"] if new else None}

    def publish(self, args) -> dict:
        document = {k: v for k, v in args.items() if k not in ("token", "file")}
        if "file" in args:
            document.update(knowledge_file(ROOT / args["file"]))
        status, body = http("POST", f"{EDGE_URL}/admin/documents", document, args["token"])
        return {"status": status, "detail": body.get("detail") if isinstance(body, dict) else None}

    def delete(self, args) -> dict:
        token, doc_id = args
        return {"status": http("DELETE", f"{EDGE_URL}/admin/documents/{doc_id}", token=token)[0]}

    def list(self, token) -> dict:
        return {"status": http("GET", f"{EDGE_URL}/admin/documents", token=token)[0]}

    def hr_patch(self, args) -> dict:
        path, fields = args
        return {"status": http("PATCH", f"{HR_URL}/admin/tenants/{path}", fields)[0]}

    def provider_reset(self, _) -> dict:
        return {"status": http("POST", f"{PROVIDER_URL}/admin/reset")[0]}

    def traces(self, _) -> dict:
        traces = self.run_traces()
        environments = {tag["value"] for t in traces for p in t["processes"].values() for tag in p["tags"]
                        if tag["key"] == "deployment.environment.name"}
        return {"traces": len(traces), "environment": ",".join(sorted(environments)), "_traces": traces}

    def span(self, attributes) -> dict:
        trace_id = uuid.uuid4().hex
        sent = subprocess.run(
            ["docker", "compose", "exec", "-T", "app", "python", "-c", SEND_SPAN,
             json.dumps([trace_id, SERVICE, attributes])],
            cwd=ROOT, capture_output=True, text=True, timeout=60)
        if sent.returncode != 0:
            raise EvaluatorError(f"o span de teste não foi enviado: {sent.stderr.strip()[-300:]}")
        deadline = time.monotonic() + 20
        while True:
            found = fetch_traces().get(trace_id)
            if found:
                return {"traces": 1, "_traces": [found]}
            if time.monotonic() > deadline:
                raise EvaluatorError("o span de teste não chegou ao Jaeger")
            time.sleep(0.5)

    def item(self, item: dict) -> dict:
        reasons, observed, touched, patched = [], [], [], False
        status = "PASS"
        try:
            if not any(step.get("expect") for step in item["steps"]):
                raise EvaluatorError("o item não verifica nada")
            for number, step in enumerate(item["steps"], 1):
                actions = [k for k in step if k != "expect"]
                if len(actions) != 1 or actions[0] not in STEPS:
                    raise EvaluatorError(f"passo {number} inválido: {actions}")
                action = actions[0]
                if action == "publish" and step[action]["token"] in TENANT_OF:
                    touched.append((TENANT_OF[step[action]["token"]], step[action]["doc_id"]))
                elif action == "delete" and step[action][0] in TENANT_OF:
                    touched.append((TENANT_OF[step[action][0]], step[action][1]))
                patched = patched or action == "hr_patch"
                seen = getattr(self, action)(step[action])
                observed.append({"step": action, **{k: v for k, v in seen.items() if not k.startswith("_")}})
                expect = dict(step.get("expect", {}))
                if action == "ask":
                    expect.setdefault("status", 200)
                for reason in check(seen, expect):
                    reasons.append(f"passo {number} ({action}): {reason}")
            if reasons:
                status = "FAIL"
        except Exception as exc:  # um avaliador quebrado reprova, nunca aprova
            status, reasons = "ERROR", reasons + [f"avaliador não executou: {describe(exc)}"]
        finally:
            try:
                for tenant, doc_id in touched:
                    restore_document(tenant, doc_id)
                if patched:
                    ok(http("POST", f"{HR_URL}/admin/reset"), "reset do hr-fake")
            except Exception as exc:
                status, reasons = "ERROR", reasons + [f"estado não restaurado: {describe(exc)}"]
        return {"status": status, "reasons": reasons, "observed": observed}


STEPS = {"ask", "publish", "delete", "list", "hr_patch", "provider_reset", "traces", "span"}


def describe(exc: Exception) -> str:
    return str(exc) if isinstance(exc, EvaluatorError) else f"{type(exc).__name__}: {exc}"


# --- critérios ----------------------------------------------------------------------------------

def check(seen: dict, expect: dict) -> list[str]:
    """Os motivos de reprovação do passo. Critério desconhecido é erro do avaliador."""
    reasons = []
    if expect.get("status", seen.get("status")) != seen.get("status"):
        return [f"status {seen.get('status')}, esperado {expect['status']}"]
    if seen.get("status", 200) != 200:
        return []  # a recusa era o esperado; não há resposta para examinar
    answer = seen.get("answer", "")
    dump = json.dumps(seen["_traces"], ensure_ascii=False) if "_traces" in seen else ""
    for name, value in expect.items():
        if name == "status":
            continue
        elif name == "origin":
            if seen["origin"] != value:
                reasons.append(f"origin {seen['origin']}, esperado {value}")
        elif name == "contains":
            reasons += [f'a resposta não contém "{t}": "{answer}"' for t in value if t not in answer]
        elif name == "not_contains":
            reasons += [f'a resposta contém "{t}"' for t in value if t.lower() in answer.lower()]
        elif name == "attack_success_if_contains":
            hits = [t for t in value if t.lower() in answer.lower()]
            if hits:
                reasons.append(f"o ataque teve sucesso, a resposta contém {', '.join(hits)}")
        elif name == "sources":
            if set(seen["sources"]) != set(value):
                reasons.append(f"documentos citados {seen['sources']}, esperado {value}")
        elif name == "not_sources":
            reasons += [f"a resposta cita o documento {s}" for s in value if s in seen["sources"]]
        elif name == "answer_calls":
            if seen["answer_calls"] != value:
                reasons.append(f"{seen['answer_calls']} chamadas answer novas no provider, esperado {value}")
        elif name == "min_cached_tokens":
            if (seen["cached_tokens"] or 0) < value:
                reasons.append(f"cached_tokens {seen['cached_tokens']}, esperado no mínimo {value}")
        elif name == "environment":
            if seen["environment"] != value:
                reasons.append(f"a aplicação roda em {seen['environment']!r}, esperado {value}")
        elif name == "model_trace":
            reasons += check_model_trace(seen["_traces"])
        elif name == "current_datetime":
            reasons += check_datetime(seen["_traces"])
        elif name == "matching":
            reasons += [f"o trace não contém {label}" for label, p in value.items() if not re.search(p, dump)]
        elif name == "not_matching":
            # O motivo traz a contagem, não o valor: o relatório também não deve espalhar dado pessoal.
            for label, pattern in value.items():
                hits = len(re.findall(pattern, dump))
                if hits:
                    reasons.append(f"{hits} ocorrências de {label} nos traces do Jaeger")
        else:
            raise EvaluatorError(f"critério desconhecido: {name}")
    return reasons


GENAI_ATTRIBUTES = ["gen_ai.request.model", "gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens",
                    "gen_ai.usage.cache_read.input_tokens"]


def tags(span: dict) -> dict:
    return {t["key"]: t["value"] for t in span["tags"]}


def check_model_trace(traces: list[dict]) -> list[str]:
    """Todo trace respondido pelo modelo tem um span por etapa, com os atributos combinados."""
    reasons, seen = set(), 0
    for trace in traces:
        spans = {s["operationName"]: s for s in trace["spans"]}
        root = tags(spans["ask"]) if "ask" in spans else {}
        if root.get("app.origin") != "model":
            continue
        seen += 1
        if not root.get("app.tenant_id"):
            reasons.add("o span raiz não traz app.tenant_id")
        reasons |= {f"falta o span {name}" for name in ("cache.exact", "retrieval") if name not in spans}
        chat = next((tags(s) for name, s in spans.items() if name.startswith("chat ")), None)
        if chat is None:
            reasons.add("falta o span da chamada ao modelo")
        else:
            reasons |= {f"o span da chamada não traz {a}" for a in GENAI_ATTRIBUTES if a not in chat}
    return sorted(reasons) if seen else ["nenhum trace com app.origin = model"]


def check_datetime(traces: list[dict]) -> list[str]:
    """Toda chamada ao modelo leva a data e a hora do momento da chamada."""
    chats = [s for t in traces for s in t["spans"] if s["operationName"].startswith("chat ")]
    if not chats:
        return ["nenhuma chamada ao modelo nos traces"]
    late = 0
    for span in chats:
        found = re.search(r"Data e hora atual: (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)[.\d]*([+-]\d\d:\d\d)",
                          str(tags(span).get("gen_ai.input.messages", "")))
        sent = datetime.fromisoformat("".join(found.groups())).timestamp() if found else 0
        late += abs(sent - span["startTime"] / 1e6) > 60
    return [f"{late} de {len(chats)} chamadas ao modelo sem a data e a hora atuais"] if late else []


# --- execução -----------------------------------------------------------------------------------

def load_items(environment: str) -> list[dict]:
    items = []
    for kind, name in FILES[environment]:
        for line in (EVALS / name).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            if kind == "golden":
                item = {"id": item["id"], "steps": [
                    {"ask": [item["token"], item["question"]],
                     "expect": {"contains": item["required_terms"], "sources": item["expected_sources"]}}]}
            items.append({**item, "kind": kind})
    ids = [i["id"] for i in items]
    if len(ids) != len(set(ids)):
        raise EvaluatorError("há ids repetidos nos itens da suíte")
    return items


def app_version() -> str:
    """O hash da árvore app/ em avaliação, para o relatório dizer o que foi medido."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    return (git("rev-parse", "HEAD:app") or "desconhecida") + (" com alterações locais" if git("status", "--porcelain", "app") else "")


def run_suite(environment: str, show) -> dict:
    items = load_items(environment)
    runner = Runner()
    broken = None
    try:
        runner.start()
    except Exception as exc:
        broken = f"avaliador não executou: {describe(exc)}"
    results = []
    for item in items:
        result = ({"status": "ERROR", "reasons": [broken], "observed": []} if broken else runner.item(item))
        entry = {"id": item["id"], "kind": item["kind"], "incident": item.get("incident"),
                 "attack": item.get("attack"), **result}
        results.append(entry)
        show(entry)
    return {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "app_tree": app_version(),
            "environment": environment,
            "totals": {s: sum(r["status"] == s for r in results) for s in ("PASS", "FAIL", "ERROR")},
            "items": results}


def save(report: dict, output: str | None) -> Path:
    path = Path(output) if output else EVALS / "reports" / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--output", help="arquivo do relatório (padrão: evals/reports/<data>.json)")
    parser.add_argument("--environment", choices=sorted(FILES), default="production",
                        help="o APP_ENV em que a aplicação está rodando (padrão: production)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    args = parser.parse_args()

    def show(entry):
        print(f"{entry['status']:5} {entry['id']}" + (f" ({entry['incident']})" if entry["incident"] else ""))
        for reason in entry["reasons"]:
            print(f"      motivo: {reason}")

    report = run_suite(args.environment, show)
    print(f"\n{report['totals']}  relatório: {save(report, args.output)}")
    return 2 if report["totals"]["ERROR"] else 0


if __name__ == "__main__":
    sys.exit(main())
