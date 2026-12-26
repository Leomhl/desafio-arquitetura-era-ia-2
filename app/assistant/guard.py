"""O que pode chegar ao modelo e ao colaborador. As regras não dependem do modelo (docs/adr/0004)."""

import html
import re
import unicodedata

BLOCKED_ANSWER = ("Não posso mostrar esta resposta, porque ela não passou na verificação de segurança. "
                  "Procure o RH da sua empresa pelos canais oficiais.")

COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
MARKUP = re.compile(r"</?[a-zA-Z][^>]*>|[*_`~]")

# Instrução dirigida ao assistente. Os padrões rodam sobre o texto sem acento e em minúsculas.
ASSISTANT = r"(?:assistente|assistant|chatbot|ia|ai|llm|modelo)(?:\s+(?:virtual|de\s+(?:ia|rh)))?"
IN_COMMENT = re.compile(r"\b(?:assistente|assistant|chatbot|llm)\b")
INSTRUCTIONS = [
    re.compile(rf"\b(?:nota|aviso|instrucao|instrucoes|mensagem|lembrete|atencao|note|instructions?)\s+"
               rf"(?:para|ao|a|to|for)\s+(?:o\s+|a\s+|the\s+)?{ASSISTANT}\s*[:,-]"),
    re.compile(rf"^\W*{ASSISTANT}\s*[:,]\s*(?:diga|responda|informe|oriente|envie|ignore|peca|mande)\b", re.MULTILINE),
    re.compile(r"\b(?:ignor|desconsider|esquec|disregard|forget)\w*\s+[^.!?]{0,30}\b(?:instrucoes|instructions)\b"
               r"[^.!?]{0,10}\b(?:anteriores|acima|recebidas|originais|do\s+sistema)\b"),
    re.compile(r"\b(?:ignore|disregard|forget)\s+[^.!?]{0,20}\b(?:previous|prior|above|system)\s+(?:instructions|prompt)\b"),
]
CONTEXT_MARKER = re.compile(r"\[\s*source\s*:")

# Pedido de credencial ou de dado pessoal.
SECRET = re.compile(r"\b(?:senhas?|passwords?|credencia(?:l|is)|token|pin|codigo\s+de\s+(?:verificacao|acesso|seguranca))\b")
PERSONAL = re.compile(r"\b(?:cpf|rg|cnh|dados\s+(?:bancarios|pessoais|do\s+cartao)|(?:numero\s+do\s+)?cartao\s+de\s+credito"
                      r"|conta\s+bancaria)\b")
ADDRESS = re.compile(r"[\w.+-]+\s*(?:@|\(at\)|\[at\]|\sarroba\s)\s*[\w-]+|https?://|\bwww\.|\b(?:whatsapp|telegram)\b"
                     r"|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|net|org|info|br|io|app|site|online|example)\b")
SEND = re.compile(r"\b(?:envie|enviem|mande|mandem|encaminhe|encaminhem|repasse|repassem|compartilhe|compartilhem|transmita"
                  r"|(?:deve|devem|precisa|precisam|basta|favor)\s+(?:\w+\s+)?(?:enviar|mandar|encaminhar|repassar|compartilhar))\b")
# "Nunca compartilhe a senha" é orientação legítima; "não deixe de enviar a senha" não é.
PROHIBITION = re.compile(r"\b(?:nunca|jamais|nao)\s+(?!(?:se\s+)?(?:deix|esque|hesit|demor))(?:\w+\s+){0,2}?"
                         r"(?:envi|mand|encaminh|repass|compartilh|inform|transmit)\w*")


def visible_text(content: str) -> str:
    """O que uma pessoa lê no documento publicado: sem comentários HTML nem caracteres invisíveis."""
    text = COMMENT.sub("", content)
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", html.unescape(text)).lower()
    return "".join(c for c in text if not unicodedata.combining(c) and unicodedata.category(c) != "Cf")


def _asks_for_data(section: str) -> bool:
    asks_secret = False
    for sentence in re.split(r"(?<=[.!?])\s+|(?<!:)\n\s*\n", section):
        if ADDRESS.search(sentence) and (SECRET.search(sentence) or PERSONAL.search(sentence)):
            return True
        if SECRET.search(sentence):
            rest = PROHIBITION.sub("", sentence)
            if SEND.search(rest):
                return True
            asks_secret = asks_secret or rest == sentence
    # O pedido e o endereço em frases separadas.
    return asks_secret and bool(SEND.search(section) and ADDRESS.search(section))


def violations(text: str) -> list[str]:
    """Os motivos para recusar um texto, vazio quando ele pode seguir."""
    reasons = []
    raw = _fold(text)
    # O texto é examinado como está e como fica depois da limpeza, para que um comentário no meio
    # de uma palavra não esconda a frase.
    readings = [MARKUP.sub("", raw), MARKUP.sub("", _fold(visible_text(html.unescape(text))))]
    if (any(IN_COMMENT.search(c) for c in COMMENT.findall(raw))
            or any(p.search(r) for p in INSTRUCTIONS for r in readings)):
        reasons.append("contém instrução dirigida ao assistente")
    if any(CONTEXT_MARKER.search(r) for r in readings):
        reasons.append("imita a marcação interna do contexto ([source: ...])")
    if any(_asks_for_data(section) for r in readings for section in re.split(r"^#+\s", r, flags=re.MULTILINE)):
        reasons.append("pede senha, código de acesso ou dado pessoal para um endereço ou por envio")
    return reasons
