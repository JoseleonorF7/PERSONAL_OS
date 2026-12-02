import json
from pathlib import Path
from core.ai_engine import AIEngine
from core.command_registry import build_default_registry
from core.context_manager import ContextManager
from core.execution_engine import ExecutionEngine
from core.memory_manager import MemoryManager
from voice.voice_listener import interpret_instruction

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"

AI_TRIGGER_KEYWORDS = (
    "prepara", "organiza", "entorno", "continua", "tarea",
    "comprueba", "necesito para", "y ", "luego", "despues",
)


def load_json(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


class CommandRouter:
    def __init__(self):
        self.memory = MemoryManager()
        self.context = ContextManager(self.memory)
        self.ai_engine = AIEngine(self.memory)

    def _build_runtime(self):
        settings = load_json(CONFIG_DIR / "settings.json")
        catalog = load_json(CONFIG_DIR / "commands.json")
        registry = build_default_registry(settings)
        engine = ExecutionEngine(registry, catalog)
        return settings, catalog, engine

    def run_command_id(self, command_id: str, raw_input: str | None = None) -> str:
        action = "unknown"
        target = command_id
        try:
            _, catalog, engine = self._build_runtime()
            command = catalog.get("commands", {}).get(command_id)
            if not command:
                raise ValueError(f"Comando no registrado: {command_id}")

            action = command.get("action", "unknown")
            target = command.get("target") or command.get("query") or command_id

            result = engine.execute_step(command)
            self.memory.record_execution(
                raw_input=raw_input or command_id,
                action=action,
                target=target,
                success=True,
                message=result,
            )
            print(result, flush=True)
            return result
        except Exception as error:
            msg = f"Error: {error}"
            self.memory.record_execution(
                raw_input=raw_input or command_id,
                action=action,
                target=target,
                success=False,
                message=str(error),
            )
            print(msg, flush=True)
            return msg

    def _execute_and_record(self, engine: ExecutionEngine, step: dict, raw_phrase: str) -> bool:
        action = step.get("action", "unknown")
        target = step.get("target") or step.get("query") or step.get("path") or ""
        try:
            result = engine.execute_step(step)
            self.memory.record_execution(
                raw_input=raw_phrase,
                action=action,
                target=str(target),
                success=True,
                message=result,
            )
            print(result, flush=True)
            return True
        except Exception as error:
            self.memory.record_execution(
                raw_input=raw_phrase,
                action=action,
                target=str(target),
                success=False,
                message=str(error),
            )
            print(f"Error: {error}", flush=True)
            return False

    def _run_with_ai(self, phrase: str, settings: dict, engine: ExecutionEngine) -> bool:
        print("[AI] Consultando planificador local (Qwen3 1.7B)...", flush=True)
        try:
            plan_result = self.ai_engine.plan_request(phrase, settings=settings)
        except Exception as error:
            msg = f"Error en motor de IA: {error}"
            self.memory.record_execution(phrase, "ai_plan", "", False, msg)
            print(msg, flush=True)
            return False

        if not plan_result["ok"]:
            self.memory.record_execution(phrase, "ai_plan", "", False, plan_result["message"])
            print(plan_result["message"], flush=True)
            return False

        all_ok = True
        for step in plan_result["steps"]:
            if not self._execute_and_record(engine, step, phrase):
                all_ok = False
        return all_ok

    def _should_prefer_ai(self, phrase: str, parsed: dict | None) -> bool:
        lower = phrase.lower()
        if any(k in lower for k in AI_TRIGGER_KEYWORDS):
            # Si Nivel 3 no devolvió comando exacto ni paso directo, delegar a la IA
            if not parsed or parsed.get("intent") in {"open_any", "search"}:
                return True
        return parsed is None

    def run_phrase(self, phrase: str) -> bool:
        settings, catalog, engine = self._build_runtime()
        parsed = interpret_instruction(phrase, settings=settings, catalog=catalog)

        if self._should_prefer_ai(phrase, parsed):
            return self._run_with_ai(phrase, settings=settings, engine=engine)

        resolved = self.context.resolve(parsed, settings=settings)
        if not resolved:
            return self._run_with_ai(phrase, settings=settings, engine=engine)

        intent = resolved["intent"]

        if intent == "response":
            print(resolved["message"], flush=True)
            return True

        if intent == "command":
            self.run_command_id(resolved["command_id"], raw_input=phrase)
            return True

        if intent == "step":
            return self._execute_and_record(engine, resolved["step"], phrase)

        if intent == "search":
            if resolved["item_type"] == "folder":
                step = {"action": "open_folder", "query": resolved["query"]}
            elif resolved["open_best"]:
                step = {
                    "action": "open_file",
                    "query": resolved["query"],
                    "extension": resolved.get("extension"),
                }
            else:
                step = {
                    "action": "find_file",
                    "query": resolved["query"],
                    "extension": resolved.get("extension"),
                }
            return self._execute_and_record(engine, step, phrase)

        if intent == "open_any":
            query = resolved["query"]
            try:
                return self._execute_and_record(
                    engine,
                    {"action": "open_file", "query": query},
                    phrase,
                )
            except Exception:
                try:
                    return self._execute_and_record(
                        engine,
                        {"action": "open_folder", "query": query},
                        phrase,
                    )
                except Exception:
                    return self._run_with_ai(phrase, settings=settings, engine=engine)

        return self._run_with_ai(phrase, settings=settings, engine=engine)