import re
from pathlib import Path
from ai.ollama_client import OllamaClient
from core.self_improver import SelfImprover
from core.self_model import SelfModel
from shared.json_utils import load_json
from shared.normalization import normalize_text

BASE_DIR = Path(__file__).resolve().parent.parent
PERSONA_FILE = BASE_DIR / "config" / "assistant_persona.json"

CALIBRATION_TRIGGERS = {
    "entrevistame", "calibracion", "calibrar", "automejorate",
    "hazme preguntas", "que quieres aprender", "aprende de mi",
}

SELF_META_TRIGGERS = (
    "que sabes hacer", "de que eres capaz", "cuales son tus capacidades",
    "como funcionas", "que puedes hacer en mi pc", "que herramientas tienes",
    "explicame tu estado", "como estas configurado",
)

FOLLOWUP_HINTS = (
    "y como", "como se", "por que", "para que", "dame un ejemplo",
    "explicame mejor", "profundiza", "detalla", "sobre eso", "de lo anterior",
    "que mas", "cual es la diferencia", "resumelo", "traducelo",
    "convierte eso", "hazme un script de eso", "pasalo a codigo",
)


class Brain:
    def __init__(self, memory, client: OllamaClient | None = None):
        self.memory = memory
        self.client = client or OllamaClient(num_ctx=1536, num_thread=4, num_predict=360, timeout=45)
        self.self_model = SelfModel(BASE_DIR)
        self.improver = SelfImprover(memory, self.client)

    def _persona_prompt(self) -> str:
        p = load_json(PERSONA_FILE, {})
        role = p.get("role", "Eres el núcleo cognitivo de PERSONAL_OS.")
        tone = " ".join(p.get("tone", []))
        style = " ".join(p.get("style", []))
        avoid = " ".join(p.get("avoid", []))
        return f"{role} {tone} {style} {avoid}".strip()

    def is_calibration_request(self, phrase: str) -> bool:
        return normalize_text(phrase) in CALIBRATION_TRIGGERS

    def has_active_question(self) -> dict | None:
        return self.memory.recall("pending_calibration_question")

    def start_calibration(self) -> str:
        q = self.improver.get_next_question()
        if not q:
            self.memory.forget("pending_calibration_question")
            return "Por ahora no tengo preguntas pendientes; tengo tus preferencias y patrones al día."
        self.memory.remember("pending_calibration_question", q)
        return f"[Calibración] {q['question']}"

    def handle_calibration_reply(self, phrase: str) -> str:
        pending = self.memory.recall("pending_calibration_question")
        if not pending:
            return ""
        norm = normalize_text(phrase)
        if norm in {"salir", "terminar calibracion", "basta", "detener preguntas"}:
            self.memory.forget("pending_calibration_question")
            return "Calibración pausada. Seguimos en modo ejecución normal."

        feedback = self.improver.apply_answer(pending, phrase)
        nxt = self.improver.get_next_question()
        if nxt:
            self.memory.remember("pending_calibration_question", nxt)
            return f"{feedback}\n\nSiguiente pregunta: {nxt['question']} (o di 'salir' para terminar)"
        self.memory.forget("pending_calibration_question")
        return f"{feedback}\n\nCalibración completada."

    def is_self_reflection_query(self, phrase: str) -> bool:
        norm = normalize_text(phrase)
        return any(t in norm for t in SELF_META_TRIGGERS)

    def answer_self_reflection(self, phrase: str, settings: dict, registry=None) -> str:
        if not self.client.is_available():
            snap = self.self_model.build_snapshot(settings, self.memory, registry)
            return (
                f"Puedo ejecutar {len(snap['capabilities'])} acciones en tu PC, "
                f"gestionar {len(snap['configured']['apps'])} apps y consultar web. "
                "Enciende Ollama si quieres análisis conversacional completo."
            )

        sys_p = (
            f"{self._persona_prompt()} "
            "Responde sobre tus capacidades reales y estado actual en este PC usando SOLO el JSON de AutoModelo."
        )
        snap_txt = self.self_model.to_compact_text(settings, self.memory, registry)
        user_p = f"AutoModelo: {snap_txt}\n\nPregunta del usuario: {phrase}\n/no_think"
        return self.client.generate_text(sys_p, user_p)

    def can_answer_followup_from_memory(self, phrase: str) -> bool:
        knowledge = self.memory.recall("active_knowledge")
        if not knowledge or not knowledge.get("raw_excerpt"):
            return False
        norm = normalize_text(phrase)
        # Si nombra explícitamente abrir otro sitio/app o buscar en Google, NO interceptar
        if re.search(r"\b(abre|cierra|en google|en chatgpt|en gemini|en claude|en youtube|busca en)\b", norm):
            return False
        if any(norm.startswith(h) or h in norm for h in FOLLOWUP_HINTS):
            return True
        # Pregunta corta conversacional mientras hay un tema activo
        if len(norm.split()) <= 10 and not any(v in norm.split() for v in ("abre", "cierra", "ejecuta", "carpeta", "archivo")):
            return True
        return False

    def answer_followup(self, phrase: str) -> tuple[bool, str]:
        """Devuelve (resuelto_en_memoria, respuesta). Si es False, requiere nueva búsqueda web."""
        knowledge = self.memory.recall("active_knowledge") or {}
        if not knowledge.get("raw_excerpt") or not self.client.is_available():
            return False, ""

        turns = knowledge.get("turns", [])[-4:]
        history_txt = "\n".join(f"{t['role']}: {t['content']}" for t in turns)

        sys_p = (
            f"{self._persona_prompt()} "
            "Responde la repregunta usando la información ya obtenida en memoria. "
            "Si la información en memoria NO basta en absoluto para responder, responde únicamente: [NEEDS_WEB]."
        )
        user_p = (
            f"Tema inicial: {knowledge.get('topic', '')} (Fuente: {knowledge.get('source', '')})\n"
            f"Información obtenida previamente:\n{knowledge.get('raw_excerpt', '')[:2600]}\n\n"
            f"Historial breve:\n{history_txt}\n\n"
            f"Nueva pregunta del usuario: {phrase}\n/no_think"
        )
        reply = self.client.generate_text(sys_p, user_p)
        if not reply or "[NEEDS_WEB]" in reply:
            return False, ""

        turns.extend([
            {"role": "user", "content": phrase},
            {"role": "assistant", "content": reply},
        ])
        knowledge["turns"] = turns[-6:]
        self.memory.remember("active_knowledge", knowledge)
        return True, reply