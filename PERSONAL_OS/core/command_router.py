import json
import re
import time
from pathlib import Path
from core.ai_engine import AIEngine
from core.command_registry import build_default_registry
from core.context_manager import ContextManager
from core.execution_engine import ExecutionEngine
from core.memory_manager import MemoryManager
from core.resource_resolver import ResourceResolver
from voice.voice_listener import CLOSE_VERBS, OPEN_VERBS, SEARCH_VERBS, interpret_instruction, normalize_text

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"

SPLIT_CONNECTOR_RE = re.compile(
    r"\s*(?:,|(?:\s+y\s+(?:despu[eé]s|luego)\s+)|(?:\s+(?:despu[eé]s|luego)\s+)|(?:\s+y\s+))\s*",
    flags=re.IGNORECASE,
)

BLOCKED_PHRASE_WORDS = ("powershell", "cmd ", "formatea", "borra ", "elimina ", "regedit")


def load_json(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


class CommandRouter:
    def __init__(self, confirm_handler=None, output_handler=None):
        self.memory = MemoryManager()
        self.context = ContextManager(self.memory)
        self.ai_engine = AIEngine(self.memory)
        self.access = self.ai_engine.validator.access
        self.resolver = ResourceResolver()
        self.confirm_handler = confirm_handler or self._default_confirm
        self.output_handler = output_handler or (lambda msg: print(msg, self._emit(...)))

    def _emit(self, msg: str) -> None:
        self.output_handler(msg)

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
        registry = build_default_registry(settings)
        engine = ExecutionEngine(registry, catalog)
        return settings, catalog, engine

    def _expand_command_to_steps(self, command_id: str, catalog: dict) -> list[dict]:
        command = catalog.get("commands", {}).get(command_id)
        if not command:
            raise ValueError(f"Comando no registrado: {command_id}")
        if command.get("action") == "sequence":
            steps = []
            for sub_id in command.get("steps", []):
                steps.extend(self._expand_command_to_steps(sub_id, catalog) if isinstance(sub_id, str) else [sub_id])
            return steps
        return [command]

    def _try_deterministic_plan(self, phrase: str, settings: dict, catalog: dict) -> list[dict] | None:
        norm_full = normalize_text(phrase)
        if not norm_full:
            return None

        # 1. ¿Coincide directo con un workspace configurado? (ej: "prepara mi entorno de programacion")
        for ws_key in settings.get("workspaces", {}):
            ws_norm = normalize_text(ws_key)
            if norm_full == ws_norm or norm_full.endswith(f" {ws_norm}"):
                if any(w in norm_full.split() for w in ("prepara", "abre", "inicia", "activa", "entorno", "modo")):
                    return self.resolver.resolve_open_target(ws_key, settings)

        # 2. Dividir ANTES de normalize_text para conservar comas (",")
        raw_parts = [p.strip() for p in SPLIT_CONNECTOR_RE.split(phrase) if p.strip()]
        parts = [normalize_text(p) for p in raw_parts if normalize_text(p)]
        if len(parts) <= 1:
            return None

        first_words = parts[0].split()
        inherited_verb = first_words[0] if first_words and first_words[0] in (OPEN_VERBS | CLOSE_VERBS | SEARCH_VERBS) else ""

        steps: list[dict] = []
        for idx, part in enumerate(parts):
            parsed = interpret_instruction(part, settings=settings, catalog=catalog)
            if (not parsed or parsed.get("intent") in {"open_any", "search"}) and idx > 0 and inherited_verb:
                part_first = part.split()[0]
                if part_first not in (OPEN_VERBS | CLOSE_VERBS | SEARCH_VERBS):
                    parsed = interpret_instruction(f"{inherited_verb} {part}", settings=settings, catalog=catalog)

            if not parsed or parsed.get("intent") not in {"command", "step", "preference"}:
                return None  # Si cualquier parte es ambigua, NO dividir: pasar completo a Qwen3

            resolved = self.context.resolve(parsed, settings=settings)
            if not resolved:
                return None
            if resolved["intent"] == "command":
                steps.extend(self._expand_command_to_steps(resolved["command_id"], catalog))
            elif resolved["intent"] == "step":
                steps.append(resolved["step"])
            else:
                return None

        return steps

    def _validate_and_execute_plan(
        self,
        steps: list[dict],
        raw_phrase: str,
        settings: dict,
        engine: ExecutionEngine,
        goal: str = "",
        ai_metrics: dict | None = None,
    ) -> bool:
        # 1. Validar TODOS los pasos antes de ejecutar el primero
        for idx, step in enumerate(steps, 1):
            if step.get("action") == "run_tool":
                continue
            ok, reason = self.access.authorize_step(step, settings)
            if not ok:
                msg = f"Paso {idx} rechazado por seguridad: {reason}"
                self.memory.record_execution(raw_phrase, step.get("action", "unknown"), "", False, msg)
                print(msg, self._emit(...))
                return False

        # 2. Pedir confirmación si hay acciones sensibles
        sensitive = [s for s in steps if self.access.requires_confirmation(s)]
        if sensitive and not self.confirm_handler(sensitive):
            msg = "Ejecución cancelada por el usuario (acción sensible)."
            self.memory.record_execution(raw_phrase, "confirm_cancel", "", False, msg)
            print(msg, self._emit(...))
            return False

        # 3. Ejecutar pasos y recopilar reporte
        t_tools_0 = time.perf_counter()
        done: list[str] = []
        failed: list[str] = []

        for step in steps:
            action = step.get("action", "unknown")
            target = str(step.get("target") or step.get("query") or step.get("path") or "")
            try:
                result = engine.execute_step(step)
                self.memory.record_execution(raw_phrase, action, target, True, result)
                done.append(result)
                print(result, self._emit(...))
            except Exception as error:
                err_msg = str(error)
                self.memory.record_execution(raw_phrase, action, target, False, err_msg)
                failed.append(f"{action}({target}): {err_msg}")
                print(f"Error: {err_msg}", self._emit(...))

        tools_s = round(time.perf_counter() - t_tools_0, 2)
        if ai_metrics is not None or len(steps) > 1:
            metrics_txt = (
                f" | IA: {ai_metrics.get('wall_s')}s (load={ai_metrics.get('load_s')}s, "
                f"prompt={ai_metrics.get('prompt_eval_s')}s, eval={ai_metrics.get('eval_s')}s)"
                if ai_metrics else ""
            )
            print(f"[RESUMEN] {goal or raw_phrase} -> OK={len(done)}, Error={len(failed)} | Herramientas: {tools_s}s{metrics_txt}", self._emit(...))

        return len(failed) == 0

    def run_command_id(self, command_id: str, raw_input: str | None = None) -> str:
        try:
            settings, catalog, engine = self._build_runtime()
            steps = self._expand_command_to_steps(command_id, catalog)
            ok = self._validate_and_execute_plan(steps, raw_input or command_id, settings, engine)
            return "OK" if ok else "Error"
        except Exception as error:
            msg = f"Error: {error}"
            self.memory.record_execution(raw_input or command_id, "unknown", command_id, False, str(error))
            print(msg, self._emit(...))
            return msg

    def _run_with_ai(self, phrase: str, settings: dict, engine: ExecutionEngine) -> bool:
        print("[AI] Consultando planificador local (Qwen3 1.7B)...", self._emit(...))
        try:
            plan_result = self.ai_engine.plan_request(phrase, settings=settings)
        except Exception as error:
            msg = f"Error en motor de IA: {error}"
            self.memory.record_execution(phrase, "ai_plan", "", False, msg)
            print(msg, self._emit(...))
            return False

        if not plan_result["ok"]:
            self.memory.record_execution(phrase, "ai_plan", "", False, plan_result["message"])
            print(plan_result["message"], self._emit(...))
            return False

        return self._validate_and_execute_plan(
            steps=plan_result["steps"],
            raw_phrase=phrase,
            settings=settings,
            engine=engine,
            goal=plan_result.get("goal", ""),
            ai_metrics=plan_result.get("metrics"),
        )

    def run_phrase(self, phrase: str) -> bool:
        lower_norm = f" {normalize_text(phrase)} "
        if any(w in lower_norm for w in BLOCKED_PHRASE_WORDS):
            msg = "Bloqueado por seguridad: no está permitido ejecutar comandos del sistema ni borrar archivos."
            self.memory.record_execution(phrase, "security_block", "", False, msg)
            print(msg, self._emit(...))
            return False

        settings, catalog, engine = self._build_runtime()

        # 1. ¿Plan multipaso determinista (sin tocar Ollama)?
        det_steps = self._try_deterministic_plan(phrase, settings, catalog)
        if det_steps:
            return self._validate_and_execute_plan(det_steps, phrase, settings, engine)

        # 2. ¿Instrucción simple determinista (Nivel 1–4)?
        parsed = interpret_instruction(phrase, settings=settings, catalog=catalog)
        if not parsed:
            return self._run_with_ai(phrase, settings=settings, engine=engine)

        resolved = self.context.resolve(parsed, settings=settings)
        if not resolved:
            return self._run_with_ai(phrase, settings=settings, engine=engine)

        intent = resolved["intent"]
        if intent == "response":
            print(resolved["message"], self._emit(...))
            return True

        if intent == "command":
            steps = self._expand_command_to_steps(resolved["command_id"], catalog)
            return self._validate_and_execute_plan(steps, phrase, settings, engine)

        if intent == "step":
            return self._validate_and_execute_plan([resolved["step"]], phrase, settings, engine)

        if intent == "search":
            if resolved["item_type"] == "folder":
                step = {"action": "open_folder", "query": resolved["query"]}
            elif resolved["open_best"]:
                step = {"action": "open_file", "query": resolved["query"], "extension": resolved.get("extension")}
            else:
                step = {"action": "find_file", "query": resolved["query"], "extension": resolved.get("extension")}
            return self._validate_and_execute_plan([step], phrase, settings, engine)

        if intent == "open_any":
            query = resolved["query"]
            try:
                return self._validate_and_execute_plan([{"action": "open_file", "query": query}], phrase, settings, engine)
            except Exception:
                try:
                    return self._validate_and_execute_plan([{"action": "open_folder", "query": query}], phrase, settings, engine)
                except Exception:
                    return self._run_with_ai(phrase, settings=settings, engine=engine)

        return self._run_with_ai(phrase, settings=settings, engine=engine)