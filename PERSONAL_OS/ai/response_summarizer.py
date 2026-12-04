import json
import re
import urllib.request
from ai.ollama_client import OllamaClient

SYSTEM_SUMMARY = (
    "Eres un asistente personal cercano y claro. "
    "Resume en español lo que dice el 'Texto obtenido' de la web (máximo 5 frases). "
    "REGLA ESTRICTA: Si el texto obtenido NO responde a la pregunta del usuario (por ejemplo solo muestra menús, "
    "botones de login o no tiene relación), responde EXACTAMENTE: "
    "'La página no devolvió una respuesta clara para esa consulta.' "
    "PROHIBIDO inventar precios, datos o responder con tu propia memoria."
)


class ResponseSummarizer:
    def __init__(self, client: OllamaClient | None = None):
        self.client = client or OllamaClient(num_ctx=1536, num_thread=4, num_predict=220, timeout=45)

    def _fallback_extract(self, raw_text: str, max_chars: int = 480) -> str:
        clean = re.sub(r"\s+", " ", raw_text).strip()
        if len(clean) <= max_chars:
            return clean
        cut = clean[:max_chars]
        last_dot = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        if last_dot > 150:
            return cut[: last_dot + 1]
        return cut.rstrip() + "..."

    def summarize(self, question: str, source_name: str, raw_answer: str) -> str:
        raw_clean = re.sub(r"\n{3,}", "\n\n", (raw_answer or "").strip())
        if len(raw_clean) < 25 or raw_clean.lower() == (question or "").strip().lower():
            return f"Abrí {source_name}, pero no apareció una respuesta nueva para resumir."
        if not raw_clean:
            return f"Abrí {source_name}, pero no pude extraer texto de respuesta todavía."

        # Recortar entrada para no saturar los 5.92 GB de RAM ni el contexto de Qwen3
        snippet = raw_clean[:2600]
        if not self.client.is_available():
            return f"(Resumen directo de {source_name}): {self._fallback_extract(snippet)}"

        payload = {
            "model": self.client.model,
            "stream": False,
            "think": False,
            "keep_alive": "60s",
            "messages": [
                {"role": "system", "content": SYSTEM_SUMMARY},
                {
                    "role": "user",
                    "content": (
                        f"Pregunta del usuario: {question}\n"
                        f"Fuente: {source_name}\n"
                        f"Texto obtenido:\n{snippet}\n\n"
                        "Responde en texto plano natural (no JSON).\n/no_think"
                    ),
                },
            ],
            "options": {
                "temperature": 0.3,
                "num_ctx": 1536,
                "num_thread": 4,
                "num_predict": 220,
            },
        }
        try:
            req = urllib.request.Request(
                f"{self.client.base_url}/api/chat",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=45) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            text = body.get("message", {}).get("content", "").strip()
            text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
            return text or self._fallback_extract(snippet)
        except Exception:
            return f"(Resumen directo de {source_name}): {self._fallback_extract(snippet)}"