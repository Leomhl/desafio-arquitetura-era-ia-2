import httpx
from opentelemetry.trace import SpanKind

from . import config, telemetry

_client = httpx.Client(
    base_url=config.PROVIDER_BASE_URL,
    headers={"Authorization": f"Bearer {config.PROVIDER_API_KEY}"},
    timeout=20.0,
)


def chat(messages: list[dict]) -> str:
    """Devolve o texto gerado. O consumo de tokens vai para o span da chamada."""
    with telemetry.tracer.start_as_current_span(f"chat {config.CHAT_MODEL}", kind=SpanKind.CLIENT) as span:
        span.set_attribute("gen_ai.operation.name", "chat")
        span.set_attribute("gen_ai.provider.name", "openai")
        span.set_attribute("gen_ai.request.model", config.CHAT_MODEL)
        telemetry.set_content(span, "gen_ai.input.messages", telemetry.genai_messages(messages))
        response = _client.post("/chat/completions", json={"model": config.CHAT_MODEL, "messages": messages})
        response.raise_for_status()
        body = response.json()
        text, usage = body["choices"][0]["message"]["content"], body.get("usage", {})
        cached_tokens = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
        span.set_attribute("gen_ai.usage.input_tokens", usage.get("prompt_tokens", 0))
        span.set_attribute("gen_ai.usage.output_tokens", usage.get("completion_tokens", 0))
        span.set_attribute("gen_ai.usage.cache_read.input_tokens", cached_tokens)
        telemetry.set_content(span, "gen_ai.output.messages",
                              telemetry.genai_messages([{"role": "assistant", "content": text}]))
        return text


def embed(texts: list[str]) -> list[list[float]]:
    response = _client.post("/embeddings", json={"model": config.EMBEDDING_MODEL, "input": texts})
    response.raise_for_status()
    data = sorted(response.json()["data"], key=lambda item: item["index"])
    return [item["embedding"] for item in data]
