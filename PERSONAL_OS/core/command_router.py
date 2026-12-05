from pathlib import Path

from core.ai_engine import AIEngine
from core.brain import Brain
from core.command_registry import build_default_registry
from core.context_manager import ContextManager
from core.deterministic_planner import (
    SPLIT_CONNECTOR_RE,
    expand_command_to_steps,
    try_deterministic_plan,
)
from core.execution_engine import ExecutionEngine
from core.memory_manager import MemoryManager

from core.plan_executor import (
    execute_resolved_intent,
    has_pc_action_intent,
    is_explicit_action,
    is_web_query,
    record_unknown_phrase,
    resolve_pending_offer,
    run_with_ai,
    validate_and_execute_plan,
)

from core.resource_resolver import ResourceResolver
from core.skill_commands import SkillCommandHandler
from shared.json_utils import load_json
from voice.voice_listener import interpret_instruction, normalize_text

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"

import re
from tools.notes_rag import NotesRAG

REMEMBER_FACT_RE = re.compile(
    r"^(?:recuerda(?:\s+que)?|memoriza(?:\s+que)?|anota(?:\s+que)?|apunta(?:\s+que)?|ten\s+(?:presente|en\s+cuenta)(?:\s+que)?)\s+(.+)$",
    flags=re.IGNORECASE,
)
TEACH_PREFIX_FACT_RE = re.compile(
    r"^(?:aprende(?:\s+que)?)\s+(.+)$",
    flags=re.IGNORECASE,
)
LIST_FACTS_PHRASES = {
    "que recuerdas de mi", "que sabes de mi", "mis recuerdos",
    "lista recuerdos", "que te he pedido recordar", "que datos recuerdas",
}
FORGET_FACT_RE = re.compile(
    r"^(?:olvida(?:\s+que)?|borra(?:\s+el)?\s+(?:recuerdo|dato)(?:\s+de)?)\s+(.+)$",
    flags=re.IGNORECASE,
)
NOTES_QUERY_RE = re.compile(
    r"(?:^|\b)(?:que\s+(?:anote|escribi|tengo\s+anotado|apunte)|en\s+mis\s+(?:apuntes|notas)|"
    r"mis\s+(?:apuntes|notas)|segun\s+mis\s+(?:apuntes|notas)|en\s+(?:mi\s+)?obsidian|"
    r"en\s+mi\s+boveda)\b",
    flags=re.IGNORECASE,
)
REVIEW_UNKNOWN_PHRASES = {
    "revisa frases desconocidas", "revisa errores de voz",
    "aprende de mis errores", "revisa frases",
}

BLOCKED_PHRASE_WORDS = (
    "powershell",
    "cmd ",
    "formatea",
    "borra ",
    "elimina ",
    "regedit",
    "rm -r",
    "format ",
)


class CommandRouter:
    def __init__(self, confirm_handler=None, output_handler=None, chat_handler=None):
        self.memory = MemoryManager()
        self.context = ContextManager(self.memory)
        self.ai_engine = AIEngine(self.memory)
        self.brain = Brain(self.memory)
        self.access = self.ai_engine.validator.access
        self.resolver = ResourceResolver()
        self.confirm_handler = confirm_handler or self._default_confirm
        self.output_handler = output_handler or (lambda msg: print(msg, flush=True))
        self.chat_handler = chat_handler
        self.skill_handler = SkillCommandHandler(self)

    def _emit_chat(self, role: str, msg: str) -> None:
        if self.chat_handler and msg:
            self.chat_handler(role, str(msg))

    def _emit(self, msg: str) -> None:
        if msg is not None:
            self.output_handler(str(msg))

    def _record_unknown_phrase(self, phrase: str) -> None:
        record_unknown_phrase(phrase, CONFIG_DIR)

    def _handle_memory_and_notes(self, phrase: str, settings: dict, catalog: dict) -> bool | None:
        norm = normalize_text(phrase)

        if norm in REVIEW_UNKNOWN_PHRASES:
            added = self.brain.improver.queue_unknown_phrase_reviews(settings)
            if added or self.brain.improver.has_pending():
                q_msg = self.brain.start_calibration()
                self._emit_chat("Eithan", q_msg)
                self._emit(q_msg)
            else:
                msg = "No hay frases desconocidas pendientes con sugerencias de mejora."
                self._emit_chat("Eithan", msg)
                self._emit(msg)
            return True

        if norm in LIST_FACTS_PHRASES:
            facts = self.memory.list_facts()
            if not facts:
                msg = "Todavía no me has pedido recordar ningún dato personal o técnico."
            else:
                lines = ["Esto es lo que recuerdo:"]
                lines.extend(f"  - {f['text']}" for f in facts[:15])
                msg = "\n".join(lines)
            self._emit_chat("Eithan", msg)
            self._emit(msg)
            return True

        m_forget = FORGET_FACT_RE.match(phrase.strip())
        if m_forget and not norm.startswith(("olvida la habilidad", "borra la habilidad", "elimina la habilidad")):
            target = m_forget.group(1).strip()
            count = self.memory.forget_fact(target)
            if count > 0:
                msg = f"Olvidé {count} recuerdo(s) relacionado(s) con '{target}'."
                self._emit_chat("Eithan", msg)
                self._emit(msg)
                return True

        # Distinguir "aprende que <rutina> es <acción PC>" vs hecho permanente
        m_teach = TEACH_PREFIX_FACT_RE.match(phrase.strip())
        if m_teach:
            body = m_teach.group(1).strip()
            m_skill_parts = re.match(r"^(.+?)\s+(?:es|significa|haz)\s+(.+)$", body, flags=re.IGNORECASE)
            if m_skill_parts:
                rhs = m_skill_parts.group(2).strip()
                if self._try_deterministic_plan(rhs, settings, catalog) or interpret_instruction(rhs, settings=settings, catalog=catalog):
                    return None  # dejar que SkillCommandHandler lo guarde como habilidad
            entry = self.memory.remember_fact(body)
            msg = f"Anotado en memoria permanente: \"{entry['text']}\"."
            self._emit_chat("Eithan", msg)
            self._emit(msg)
            return True

        m_rem = REMEMBER_FACT_RE.match(phrase.strip())
        if m_rem:
            body = m_rem.group(1).strip()
            m_skill_parts = re.match(r"^(.+?)\s+(?:es|significa|haz)\s+(.+)$", body, flags=re.IGNORECASE)
            if m_skill_parts:
                rhs = m_skill_parts.group(2).strip()
                if self._try_deterministic_plan(rhs, settings, catalog) or interpret_instruction(rhs, settings=settings, catalog=catalog):
                    return None
            entry = self.memory.remember_fact(body)
            msg = f"Listo, recordaré que: \"{entry['text']}\"."
            self._emit_chat("Eithan", msg)
            self._emit(msg)
            return True

        if NOTES_QUERY_RE.search(norm) and not any(w in norm.split() for w in ("abre", "abreme", "cierra")):
            chunks = NotesRAG().search(phrase, top_k=3)
            reply = self.brain.answer_from_notes(phrase, chunks)
            self._emit_chat("Eithan", reply)
            self._emit(f"(Eithan): {reply}")
            return True

        return None
    
    def _default_confirm(self, steps: list[dict]) -> bool:
        desc = ", ".join(
            f"{s.get('action')}({s.get('target') or s.get('query') or ''})"
            for s in steps
        )
        try:
            ans = input(f"[CONFIRMACIÓN] ¿Ejecutar acción sensible [{desc}]? [s/N]: ").strip().lower()
            return ans in {"s", "si", "sí", "y", "yes"}
        except Exception:
            return False

    def _build_runtime(self):
        settings = load_json(CONFIG_DIR / "settings.json")
        catalog = load_json(CONFIG_DIR / "commands.json")
        registry = build_default_registry(settings, memory=self.memory)
        engine = ExecutionEngine(registry, catalog)
        return settings, catalog, engine

    def _expand_command_to_steps(self, command_id: str, catalog: dict) -> list[dict]:
        return expand_command_to_steps(command_id, catalog)

    def _try_deterministic_plan(self, phrase: str, settings: dict, catalog: dict) -> list[dict] | None:
        return try_deterministic_plan(
            phrase,
            settings,
            catalog,
            resolver=self.resolver,
            context=self.context,
        )

    def _validate_and_execute_plan(
        self,
        steps: list[dict],
        raw_phrase: str,
        settings: dict,
        engine: ExecutionEngine,
        goal: str = "",
        ai_metrics: dict | None = None,
        trace_out: list[dict] | None = None,
    ) -> bool:
        return validate_and_execute_plan(
            steps=steps,
            raw_phrase=raw_phrase,
            settings=settings,
            engine=engine,
            access=self.access,
            memory=self.memory,
            confirm_handler=self.confirm_handler,
            emit=self._emit,
            emit_chat=self._emit_chat,
            improver=self.brain.improver,
            goal=goal,
            ai_metrics=ai_metrics,
            trace_out=trace_out,
        )

    def _run_with_ai(self, phrase: str, settings: dict, engine: ExecutionEngine) -> bool:
        return run_with_ai(
            phrase=phrase,
            settings=settings,
            engine=engine,
            ai_engine=self.ai_engine,
            memory=self.memory,
            emit=self._emit,
            validate_plan_fn=self._validate_and_execute_plan,
        )

    def run_command_id(self, command_id: str, raw_input: str | None = None) -> str:
        try:
            settings, catalog, engine = self._build_runtime()
            steps = self._expand_command_to_steps(command_id, catalog)
            ok = self._validate_and_execute_plan(steps, raw_input or command_id, settings, engine)
            return "OK" if ok else "Error"
        except Exception as error:
            msg = f"Error: {error}"
            self.memory.record_execution(raw_input or command_id, "unknown", command_id, False, str(error))
            self._emit(msg)
            return msg

    def _handle_pending_offer(self, phrase: str, settings: dict, engine: ExecutionEngine) -> bool | None:
        handled, steps_offer, msg = resolve_pending_offer(phrase, self.memory)
        if not handled:
            return None
        if steps_offer is not None:
            return self._validate_and_execute_plan(steps_offer, phrase, settings, engine)
        if msg:
            self._emit_chat("Asistente", msg)
            self._emit(msg)
        return True

    def run_phrase(self, phrase: str) -> bool:
        phrase = phrase.strip()
        if len(phrase) >= 2 and phrase[0] == phrase[-1] and phrase[0] in {'"', "'"}:
            phrase = phrase[1:-1].strip()
        phrase = phrase.strip()

        settings, catalog, engine = self._build_runtime()
        from core.resource_tracker import ResourceTracker
        ResourceTracker().close_expired()

        if self.brain.has_active_question():
            reply = self.brain.handle_calibration_reply(phrase)
            self._emit_chat("Asistente", reply)
            self._emit(reply)
            return True

        if self.brain.is_calibration_request(phrase):
            q_msg = self.brain.start_calibration()
            self._emit_chat("Asistente", q_msg)
            self._emit(q_msg)
            return True

        offer_result = self._handle_pending_offer(phrase, settings, engine)
        
        if offer_result is not None:
            return offer_result

        mem_notes_result = self._handle_memory_and_notes(phrase, settings, catalog)
        if mem_notes_result is not None:
            return mem_notes_result
        
        direct_q = self.brain.extract_direct_ai_query(phrase)
        if direct_q:
            reply = self.brain.answer_direct_ai(direct_q)
            self._emit_chat("Eithan", reply)
            self._emit(reply)
            return True

        if self.brain.is_self_reflection_query(phrase):
            reply = self.brain.answer_self_reflection(
                phrase, settings, registry=engine.registry
            )
            self._emit_chat("Eithan", reply)
            self._emit(reply)
            return True

        parsed_preview = interpret_instruction(phrase, settings=settings, catalog=catalog)

        if not is_explicit_action(phrase, parsed_preview) and self.brain.can_answer_followup_from_memory(phrase):
            answered, reply = self.brain.answer_followup(phrase)
            if answered:
                self._emit_chat("Eithan", reply)
                self._emit(reply)
                return True

        if parsed_preview and (
            (parsed_preview.get("intent") == "step" and parsed_preview.get("step", {}).get("action") in {"open_web", "web_act"})
            or (parsed_preview.get("intent") == "context" and parsed_preview.get("target_type") == "ask_last_site")
        ):
            resolved = self.context.resolve(parsed_preview, settings=settings)
            if resolved and resolved.get("intent") == "step":
                return self._validate_and_execute_plan([resolved["step"]], phrase, settings, engine)

        det_steps = self._try_deterministic_plan(phrase, settings, catalog)
        if det_steps:
            return self._validate_and_execute_plan(det_steps, phrase, settings, engine)

        lower_norm = f" {normalize_text(phrase)} "
        if not is_web_query(parsed_preview) and any(w in lower_norm for w in BLOCKED_PHRASE_WORDS):
            msg = "Bloqueado por seguridad: no está permitido ejecutar comandos del sistema ni borrar archivos."
            self.memory.record_execution(phrase, "security_block", "", False, msg)
            self._emit(msg)
            return False

        skill_cmd = self.skill_handler.handle(phrase, settings, catalog)
        if skill_cmd is not None:
            return skill_cmd

        learned = self.memory.find_skill(phrase)
        if learned:
            self._emit(f"[SKILL] Ejecutando '{learned['trigger']}'...")
            ok = self._validate_and_execute_plan(learned["steps"], phrase, settings, engine)
            if ok:
                self.memory.mark_skill_used(learned["key"])
            return ok

        def _fallback_ai():
            if not has_pc_action_intent(phrase):
                reply = self.brain.answer_direct_ai(phrase)
                self._emit_chat("Eithan", reply)
                self._emit(f"(Eithan): {reply}")
                return True

            self._record_unknown_phrase(phrase)
            return self._run_with_ai(phrase, settings=settings, engine=engine)







        if not parsed_preview:
            return _fallback_ai()

        resolved = self.context.resolve(parsed_preview, settings=settings)
        if not resolved:
            return _fallback_ai()

        return execute_resolved_intent(
            resolved=resolved,
            phrase=phrase,
            settings=settings,
            catalog=catalog,
            engine=engine,
            emit=self._emit,
            validate_plan_fn=self._validate_and_execute_plan,
            expand_command_fn=self._expand_command_to_steps,
            on_unknown_fn=_fallback_ai,
        )

    def run_step(self, step: dict, raw_input: str = "") -> bool:
        settings, _, engine = self._build_runtime()
        label = raw_input or f"{step.get('action')}({step.get('path') or step.get('target') or ''})"
        return self._validate_and_execute_plan([step], label, settings, engine)