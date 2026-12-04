import json
import re
from pathlib import Path
from ai.ollama_client import OllamaClient
from shared.json_utils import load_json

BASE_DIR = Path(__file__).resolve().parent.parent
PERSONA_FILE = BASE_DIR / "config" / "assistant_persona.json"
PREFERENCES_FILE = BASE_DIR / "data" / "memory" / "preferences.json"


class ResponseSummarizer:
    def __init__(self, client: OllamaClient | None = None):
        self.client = client or OllamaClient(num_ctx=1536, num_thread=4, num_predict=180, timeout=90)

    def _build_system_prompt(self, detail_mode: str = "medium") -> str:
        p = load_json(PERSONA_FILE, {})
        role = p.get("role", "Eres un asistente personal claro y directo.")
        tone = " ".join(p.get("tone", []))
        style = " ".join(p.get("style", []))
        avoid = " ".join(p.get("avoid", []))
        
        length_instr = {
            "short": "Proporciona una síntesis muy breve y concisa con únicamente los datos esenciales.",
            "medium": "Proporciona una síntesis equilibrada de los puntos clave.",
            "long": "Proporciona una síntesis completa y detallada, conservando los detalles importantes.",
        }.get(detail_mode, "Proporciona una síntesis equilibrada de los puntos clave.")

        return (
            f"{role} {tone} {style} {avoid} "
            f"{length_instr} "
            "Si el 'Contenido' no contiene información útil para responder la pregunta, "
            "di exactamente: 'La página no devolvió una respuesta clara para esa consulta.'"
        ).strip()

    def _clean_raw(self, text: str) -> str:
        t = re.sub(
            r"^(?:ChatGPT dijo:|Gemini dijo:|Grok dijo:|Dijiste:)\s*",
            "",
            (text or "").strip(),
            flags=re.IGNORECASE,
        )
        if "```" in t or re.search(r"\b(import |from .+ import |def |class |print\()", t):
            return re.sub(r"\n{3,}", "\n\n", t).strip()
        lines = [
            ln.strip()
            for ln in t.splitlines()
            if len(ln.strip()) > 12 or ":" in ln
        ]
        t = "\n".join(lines) if lines else t
        return re.sub(r"\n{3,}", "\n\n", t).strip()

    def _fallback_extract(self, raw_text: str, max_chars: int = 420) -> str:
        clean = re.sub(r"\s+", " ", raw_text).strip()
        if len(clean) <= max_chars:
            return clean
        cut = clean[:max_chars]
        last_dot = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        if last_dot > 120:
            return cut[: last_dot + 1]
        return cut.rstrip() + "..."

    def _load_response_detail(self) -> str:
        try:
            prefs = load_json(PREFERENCES_FILE, {})
            detail = prefs.get("response_detail") or prefs.get("detail_mode") or prefs.get("detail")
            if detail and str(detail).lower() in ("short", "medium", "long"):
                return str(detail).lower()
        except Exception:
            pass
        return "medium"

    def summarize(self, question: str, source_name: str, raw_answer: str, detail_mode: str = "") -> str:
        mode = (detail_mode or "").strip().lower()
        if mode not in ("short", "medium", "long"):
            mode = self._load_response_detail()

        raw_clean = self._clean_raw(raw_answer)
        if len(raw_clean) < 25 or raw_clean.lower() == (question or "").strip().lower():
            return f"Abrí {source_name}, pero no apareció una respuesta nueva para resumir."

        snippet = raw_clean[:1200]
        if not self.client.is_available():
            return self._fallback_extract(snippet)

        user_prompt = (
            f"Pregunta: {question}\n"
            f"Fuente: {source_name}\n"
            f"Contenido:\n{snippet}\n\n"
            "Resume los puntos clave en español claro, fiel al original, conservando datos y cifras relevantes, sin inventar información y respondiendo directamente a la pregunta.\n/no_think"
        )

        try:
            # Usar el streaming centralizado de OllamaClient.generate_text()
            # Ajustar num_predict o temperatura según mode si se desea, o usar generate_text tal cual
            text = self.client.generate_text(
                system_prompt=self._build_system_prompt(mode),
                user_prompt=user_prompt,
                temperature=0.35
            )
            return text or self._fallback_extract(snippet)
        except Exception as err:
            print(f"[SUMMARIZER ERROR] {err}", flush=True)
            return self._fallback_extract(snippet)
