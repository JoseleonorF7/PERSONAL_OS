import json
import re
from pathlib import Path
from shared.json_utils import atomic_write_json, load_json
from shared.normalization import normalize_text

BASE_DIR = Path(__file__).resolve().parent.parent
QUEUE_FILE = BASE_DIR / "data" / "memory" / "learning_queue.json"
LANG_RULES_FILE = BASE_DIR / "config" / "language_rules.json"
UNKNOWN_FILE = BASE_DIR / "config" / "unknown_phrases.json"

GENERAL_CALIBRATION_QUESTIONS = [
    {
        "id": "pref_coding_workspace",
        "kind": "preference",
        "pref_key": "coding_sandbox_dir",
        "question": "¿En qué carpeta quieres que guarde los scripts nuevos que copie de internet o de una IA antes de abrirlos en VS Code? (ej: C:/Users/Usuario/Desktop/PERSONAL_OS/sandbox)",
    },
    {
        "id": "pref_ai_code",
        "kind": "preference",
        "pref_key": "preferred_ai_code",
        "question": "Cuando quieras consultar algo de programación o sacar un script, ¿qué IA prefieres por defecto: ChatGPT, Claude o Gemini?",
    },
    {
        "id": "pref_ai_research",
        "kind": "preference",
        "pref_key": "preferred_ai_research",
        "question": "Para investigaciones académicas o búsquedas rápidas, ¿prefieres Perplexity, Google o Gemini?",
    },
    {
        "id": "pref_detail_level",
        "kind": "preference",
        "pref_key": "response_detail",
        "question": "¿Prefieres que al resumir investigaciones te dé respuestas cortas (3-4 frases) o medias (análisis con pasos y opciones)?",
    },
    {
        "id": "pref_voice_style",
        "kind": "preference",
        "pref_key": "proactive_voice",
        "question": "Cuando esté en reposo y detecte una mejora o atajo repetitivo, ¿quieres que te lo pregunte por escrito en la mini-ventana o también por voz?",
    },
]


class SelfImprover:
    def __init__(self, memory, client):
        self.memory = memory
        self.client = client
        QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
        if not QUEUE_FILE.is_file():
            atomic_write_json(QUEUE_FILE, {"pending": [], "asked_ids": []})

    def _load_queue(self) -> dict:
        data = load_json(QUEUE_FILE, {"pending": [], "asked_ids": []})
        data.setdefault("pending", [])
        data.setdefault("asked_ids", [])
        return data

    def _save_queue(self, data: dict) -> None:
        atomic_write_json(QUEUE_FILE, data)

    def seed_general_questions(self) -> None:
        qdata = self._load_queue()
        existing_ids = {item["id"] for item in qdata["pending"]} | set(qdata["asked_ids"])
        for q in GENERAL_CALIBRATION_QUESTIONS:
            val = self.memory.get_preference(q["pref_key"])
            if not val and q["id"] not in existing_ids:
                qdata["pending"].append(q)
        self._save_queue(qdata)

    def observe_execution(self, phrase: str, ok: bool) -> None:
        """Se ejecuta en silencio tras cada orden sin molestar al usuario."""
        qdata = self._load_queue()
        existing_ids = {item["id"] for item in qdata["pending"]} | set(qdata["asked_ids"])

        # 1. Detectar frases fallidas/desconocidas recientes para pedir sinónimo o atajo
        if not ok:
            qid = f"unknown:{normalize_text(phrase)[:40]}"
            if qid not in existing_ids and len(normalize_text(phrase).split()) >= 2:
                qdata["pending"].append({
                    "id": qid,
                    "kind": "teach_phrase",
                    "phrase": phrase,
                    "question": f"Antes no supe qué hacer con '{phrase}'. ¿Qué acción debería ejecutar cuando digas eso (o es una palabra mal transcrita por voz)?",
                })

        # 2. Detectar secuencia repetida en los últimos eventos (ej: abrir A y luego B >= 2 veces)
        events = [e for e in self.memory.get_history(limit=20) if e.get("success")]
        pairs: dict[tuple[str, str], int] = {}
        for i in range(len(events) - 1):
            a = f"{events[i].get('intent')}:{events[i].get('target')}"
            b = f"{events[i + 1].get('intent')}:{events[i + 1].get('target')}"
            if a != b and events[i].get("target") and events[i + 1].get("target"):
                pairs[(b, a)] = pairs.get((b, a), 0) + 1  # events viene en orden inverso

        for (first, second), count in pairs.items():
            if count >= 2:
                qid = f"routine:{first}->{second}"
                if qid not in existing_ids:
                    qdata["pending"].append({
                        "id": qid,
                        "kind": "suggest_routine",
                        "pair": [first, second],
                        "question": f"Noto que sueles combinar '{first}' con '{second}'. ¿Quieres que cree un atajo de voz para lanzar ambos juntos? Si sí, dime con qué frase.",
                    })
                    break

        self._save_queue(qdata)

    def get_next_question(self) -> dict | None:
        self.seed_general_questions()
        qdata = self._load_queue()
        if not qdata["pending"]:
            return None
        return qdata["pending"][0]

    def has_pending(self) -> bool:
        self.seed_general_questions()
        return bool(self._load_queue()["pending"])

    def apply_answer(self, question_item: dict, user_answer: str) -> str:
        ans = user_answer.strip()
        qdata = self._load_queue()
        qdata["pending"] = [q for q in qdata["pending"] if q["id"] != question_item["id"]]
        if question_item["id"] not in qdata["asked_ids"]:
            qdata["asked_ids"].append(question_item["id"])
        self._save_queue(qdata)

        norm = normalize_text(ans)
        if norm in {"omitir", "saltar", "despues", "luego", "no", "cancelar"}:
            return "Entendido. Dejo ese ajuste pendiente o descartado."

        kind = question_item.get("kind")
        if kind == "preference":
         pref_key = question_item["pref_key"]
         clean_val = ans
         if pref_key == "coding_sandbox_dir":
             m_path = re.search(r"([a-zA-Z]:[/\\][^\n\"']+)", ans)
             clean_val = m_path.group(1).strip().rstrip(".") if m_path else ans
         elif pref_key in {"preferred_ai_code", "preferred_ai_research"}:
             for site in ("grok", "chatgpt", "claude", "gemini", "perplexity", "google"):
                 if site in norm:
                     clean_val = site
                     break
         elif pref_key == "response_detail":
             if any(w in norm for w in ("corta", "corto", "breve", "short")):
                 clean_val = "short"
             elif any(w in norm for w in ("larga", "detallad", "complet", "long")):
                 clean_val = "long"
             else:
                 clean_val = "medium"
         elif pref_key == "proactive_voice":
             if "ambos" in norm or ("escrito" in norm and "voz" in norm):
                 clean_val = "both"
             elif "voz" in norm:
                 clean_val = "voice"
             else:
                 clean_val = "text"

         self.memory.set_preference(pref_key, clean_val)
         return f"Preferencia guardada: {pref_key} = {clean_val}."

        if kind == "teach_phrase":
            # Si responde "X significa Y" o "es un error por Y", lo guardamos en language_rules.json
            rules = load_json(LANG_RULES_FILE, {})
            if "transcri" in norm or "dice " in norm or "por " in norm:
                rules.setdefault("typo_map", {})[normalize_text(question_item["phrase"])] = ans
                atomic_write_json(LANG_RULES_FILE, rules)
                return f"Anotado en reglas de idioma: '{question_item['phrase']}' -> '{ans}'."
            # De lo contrario, delegar a Qwen para mapear o sugerir comando aprende que...
            return f"Registrado. Para automatizarlo como rutina directa di: \"aprende que {question_item['phrase']} es {ans}\"."

        if kind == "suggest_routine":
            trigger = re.sub(r"^(?:si[,:\s]+|llamalo\s+|ponle\s+|usa\s+)", "", ans, flags=re.IGNORECASE).strip()
            pair = question_item.get("pair", [])
            steps = []
            for item in pair:
                act, _, tgt = item.partition(":")
                if act == "open_project":
                    steps.append({"action": "open_project", "query": tgt})
                elif act in {"open_app", "open_resource", "open_file"}:
                    steps.append({"action": act, "target": tgt})
                elif act == "open_web":
                    steps.append({"action": "open_web", "site": tgt})
            if trigger and steps:
                entry = self.memory.save_skill(trigger, steps, source="jarvis_suggested")
                return f"Atajo creado: cuando digas '{entry['trigger']}' ejecutaré {len(steps)} pasos."
            return "No pude convertir esa secuencia automáticamente; puedes definirla diciendo 'aprende que <frase> es <acciones>'."

        return "Ajuste procesado."