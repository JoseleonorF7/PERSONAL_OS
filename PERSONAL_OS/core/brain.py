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

DIRECT_EITHAN_RE = re.compile(
    r"^(?:(?:oye|hey|eh)\s+)?(?:(?:preguntale|pregunta|dile|consulta|habla)\s+(?:a|con)\s+)?(?:eithan|ethan)\b[:,\s-]*(.*)$"
    r"|^(?:responde\s+tu|contesta\s+tu|dime\s+tu|tu\s+mismo|sin\s+abrir\s+(?:navegador|chrome)|sin\s+buscar\s+en\s+internet)\b[:,\s-]*(.*)$",
    flags=re.IGNORECASE,
)

CODE_FENCE_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\n(.*?)```", flags=re.DOTALL)

UI_NOISE_RE = re.compile(
    r"^(?:ChatGPT\s+(?:dijo|said)|Gemini\s+(?:dijo|said)|Grok|Dijiste|"
    r"ChatGPT\s+(?:puede cometer errores|can make mistakes).*|"
    r"Grok\s+terminó\s+de\s+responder.*|Última\s+respuesta|Latest\s+response|"
    r"Pensar|Think|Fast|Ejecutar|Copiar(?:\s+código)?|Texto\s+sin\s+formato)\s*:?\s*$",
    flags=re.IGNORECASE | re.MULTILINE,
)


class Brain:
    def __init__(self, memory, client: OllamaClient | None = None):
        self.memory = memory
        self.client = client or OllamaClient(num_ctx=1536, num_thread=4, num_predict=320, timeout=90)
        self.self_model = SelfModel(BASE_DIR)
        self.improver = SelfImprover(memory, self.client)

    def answer_from_notes(self, question: str, chunks: list[dict]) -> str:
        if not chunks:
            return "No encontré apuntes relacionados en tus archivos locales (.md o .txt)."

        snippets = []
        sources = []
        for idx, ch in enumerate(chunks[:3], 1):
            sources.append(f"{ch['name']} ({ch['heading']})")
            snippets.append(f"[{idx}] Archivo: {ch['name']} | Sección: {ch['heading']}\n{ch['text'][:480]}")
        context_txt = "\n\n".join(snippets)

        if not self.client.is_available():
            return f"Encontré esto en {', '.join(sources)}:\n\n{chunks[0]['text']}"

        sys_p = (
            f"{self._persona_prompt()} "
            "Responde en español basándote ÚNICAMENTE en los fragmentos de apuntes del usuario. "
            "Cita el nombre del archivo donde está el dato. Si los fragmentos no responden la pregunta, dilo claramente."
        )
        user_p = f"Apuntes encontrados:\n{context_txt}\n\nPregunta del usuario: {question}"

        try:
            reply = self.client.generate_text(sys_p, user_p, temperature=0.25, num_predict=320)
        except Exception as err:
            return f"Encontré notas en {', '.join(sources)}, pero falló el resumen ({err})."

        reply = re.sub(r"^(?:Eithan|Asistente)\s*:\s*", "", reply or "").strip()
        if not reply:
            reply = f"Encontré esto en {chunks[0]['name']}:\n{chunks[0]['text']}"

        self.memory.remember("active_knowledge", {
            "topic": question,
            "source": f"Apuntes ({', '.join(dict.fromkeys(c['name'] for c in chunks[:3]))})",
            "raw_excerpt": context_txt[:3600],
            "summary": reply,
            "code_blocks": [
                {"lang": (lang or "python").lower(), "code": body.strip()}
                for lang, body in CODE_FENCE_RE.findall(context_txt)
                if body.strip()
            ],
            "turns": [{"role": "user", "content": question}, {"role": "assistant", "content": reply}],
        })
        return reply
    
    def summarize_code_delivery(self, source: str, question: str, raw_answer: str, code_blocks: list[dict]) -> str:
        clean_prose = UI_NOISE_RE.sub("", re.sub(r"```[\s\S]*?```", "", raw_answer or "")).strip()
        clean_prose = re.sub(r"\s+", " ", clean_prose)
        lang = (code_blocks[-1].get("lang") or "python") if code_blocks else "código"

        if self.client.is_available() and len(clean_prose) > 20:
            try:
                sys_p = (
                    f"{self._persona_prompt()} "
                    "Resume en 1 o 2 frases breves en español qué hace el código recibido. NO incluyas bloques de código ni repitas la pregunta."
                )
                usr_p = f"Fuente: {source}\nPetición: {question}\nTexto recibido:\n{clean_prose[:700]}"
                brief = self.client.generate_text(sys_p, usr_p, temperature=0.25, num_predict=90)
                if brief:
                    return f"{brief.strip()} ¿Quieres que lo guarde en Visual Studio Code, lo ejecute, o ambos?"
            except Exception:
                pass

        return f"Recibí de {source} el script en {lang}. ¿Quieres que lo guarde en Visual Studio Code, lo ejecute, o ambos?"

    def _persona_prompt(self) -> str:
        p = load_json(PERSONA_FILE, {})
        role = p.get("role", "Eres Eithan, el núcleo cognitivo de PERSONAL_OS.")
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
        fallback = self.self_model.to_human_summary(settings, self.memory, registry)
        if not self.client.is_available():
            return fallback

        sys_p = (
            f"{self._persona_prompt()} "
            "Responde en español natural (máximo 5 frases, sin JSON) explicando tus capacidades y estado actual según el Resumen."
        )
        snap_txt = self.self_model.to_compact_text(settings, self.memory, registry)
        user_p = f"Resumen del sistema: {snap_txt}\n\nPregunta: {phrase}"
        try:
            reply = self.client.generate_text(sys_p, user_p, temperature=0.3, num_predict=240)
            return reply or fallback
        except Exception:
            return fallback

    def extract_direct_ai_query(self, phrase: str) -> str | None:
        norm = normalize_text(phrase)
        if re.search(r"\b(?:en\s+google|en\s+chatgpt|en\s+gemini|en\s+claude|en\s+youtube|en\s+grok|en\s+perplexity)\b", norm):
            return None
        m = DIRECT_EITHAN_RE.match(norm)
        if m:
            q = (m.group(1) or m.group(2) or "").strip()
            if not q:
                return None
            # Si después de "Eithan" viene una orden explícita de PC, no interceptar como charla
            from core.plan_executor import has_pc_action_intent
            if has_pc_action_intent(q):
                return None
            cleaned = re.sub(
                r"^(?:dime|explicame)\s+|^que\s+(?!es\b|son\b|significa\b|hace\b|sirve\b|pasa\b|diferencia\b|tipos?\b)",
                "",
                q,
            ).strip()
            return cleaned or q
        if re.match(r"^(?:dame|hazme|crea|genera|escribe)\s+(?:un\s+)?(?:script|codigo|programa|funcion)\b", norm):
            return phrase.strip()
        return None

    def answer_direct_ai(self, question: str) -> str:
        if not self.client.is_available():
            return "Ollama no está activo en este momento; enciéndelo para conversar con Eithan."

        detail = str(self.memory.get_preference("response_detail") or "short").lower()
        length_hint = {
            "short": "Responde claro y conciso (2-5 frases, o código limpio si te piden un script).",
            "medium": "Responde de forma clara, estructurada y con ejemplos breves si ayudan.",
            "long": "Responde con explicación completa y detallada.",
        }.get(detail, "Responde claro y conciso.")

        chat_turns = self.memory.recall("chat_history") or []
        recent_turns = chat_turns[-6:]
        hist_lines = []
        for t in recent_turns:
            role_lbl = "Usuario" if t.get("role") == "user" else "Eithan"
            content_snip = str(t.get("content", ""))[:320]
            hist_lines.append(f"{role_lbl}: {content_snip}")
        hist = "\n".join(hist_lines)

        sys_p = (
            f"{self._persona_prompt()} "
            f"Respondes directamente en conversación natural en español sin abrir el navegador. {length_hint}"
        )
        facts = self.memory.search_facts(question, limit=4)
        facts_block = ""
        if facts:
            facts_lines = "\n".join(f"- {f['text']}" for f in facts)
            facts_block = f"Hechos conocidos del usuario:\n{facts_lines}\n\n"

        ctx_block = f"Conversación reciente:\n{hist}\n\n" if hist else ""
        user_p = f"{facts_block}{ctx_block}Usuario: {question}"
        


        try:
            reply = self.client.generate_text(sys_p, user_p, temperature=0.4, num_predict=360)
        except Exception as err:
            return f"Eithan tardó demasiado en responder ({err}). Inténtalo con una pregunta más puntual."

        if not reply:
            return "Eithan devolvió una respuesta vacía."

        # Limpia si el modelo antepuso su propio nombre
        reply = re.sub(r"^(?:Eithan|Asistente)\s*:\s*", "", reply).strip()

        new_chat = [*chat_turns, {"role": "user", "content": question}, {"role": "assistant", "content": reply}][-10:]
        self.memory.remember("chat_history", new_chat)

        code_blocks = [
            {"lang": (lang or "python").lower(), "code": body.strip()}
            for lang, body in CODE_FENCE_RE.findall(reply)
            if body.strip()
        ]
        if code_blocks:
            self.memory.remember("active_knowledge", {
                "topic": question,
                "source": "Eithan",
                "raw_excerpt": reply[:3800],
                "summary": reply,
                "code_blocks": code_blocks,
                "turns": new_chat[-6:],
            })

        return reply

    def can_answer_followup_from_memory(self, phrase: str) -> bool:
        knowledge = self.memory.recall("active_knowledge")
        if not knowledge or not knowledge.get("raw_excerpt"):
            return False
        norm = normalize_text(phrase)
        if re.search(
            r"\b(abre|cierra|guarda|pasa|copia|manda|ejecuta|corre|lanza|prueba|"
            r"carpeta|archivo|visual studio|vscode|vs code|ultimo script|"
            r"en google|en chatgpt|en gemini|en claude|en youtube|en grok|busca en)\b",
            norm,
        ):
            return False
        if any(norm.startswith(h) or h in norm for h in FOLLOWUP_HINTS):
            return True
        if re.search(r"\b(eso|esto|ese|esa|anterior|ahi|mas detalles)\b", norm) and len(norm.split()) <= 10:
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
            f"Nueva pregunta del usuario: {phrase}"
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