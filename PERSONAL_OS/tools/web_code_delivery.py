import re
from ai.response_summarizer import ResponseSummarizer

UI_NOISE_RE = re.compile(
    r"^(?:ChatGPT\s+(?:dijo|said)|Gemini\s+(?:dijo|said)|Grok|Dijiste|"
    r"ChatGPT\s+(?:puede cometer errores|can make mistakes).*|"
    r"Grok\s+terminó\s+de\s+responder.*|Última\s+respuesta|Latest\s+response|"
    r"Pensar|Think|Fast|Ejecutar|Copiar(?:\s+código)?|Texto\s+sin\s+formato)\s*:?\s*$",
    flags=re.IGNORECASE | re.MULTILINE,
)

CODE_FENCE_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\n(.*?)```", flags=re.DOTALL)


def process_web_code_delivery(
    label: str,
    raw_answer: str,
    clean_text: str,
    memory=None,
) -> tuple[str, str, dict]:
    """
    Procesa la respuesta web, limpia ruido, extrae bloques de código,
    genera resumen y actualiza memoria con ofertas y conocimiento activo.
    """
    clean_answer = UI_NOISE_RE.sub("", raw_answer)

    code_blocks = [
        {"lang": (lang or "python").lower(), "code": body.strip()}
        for lang, body in CODE_FENCE_RE.findall(raw_answer)
        if body.strip()
    ]

    summary = ResponseSummarizer().summarize(clean_text or label, label, raw_answer)

    if code_blocks and memory is not None:
        memory.remember(
            "pending_offer",
            {
                "kind": "code_actions",
                "code": code_blocks,
                "source": label,
                "raw": raw_answer,
                "saved": False,
            },
        )

    if memory is not None:
        memory.remember(
            "active_knowledge",
            {
                "topic": clean_text or label,
                "source": label,
                "raw_excerpt": raw_answer[:3800],
                "summary": summary,
                "code_blocks": code_blocks,
                "turns": [{"role": "assistant", "content": summary}],
            },
        )

    return clean_answer, summary, {"code_blocks": code_blocks}