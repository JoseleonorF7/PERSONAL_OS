import json
from pathlib import Path
from core.command_registry import build_default_registry
from core.context_manager import ContextManager
from core.execution_engine import ExecutionEngine
from core.memory_manager import MemoryManager
from voice.voice_listener import interpret_instruction

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"


def load_json(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


class CommandRouter:
    def __init__(self):
        self.memory = MemoryManager()
        self.context = ContextManager(self.memory)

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

    def run_phrase(self, phrase: str) -> bool:
        settings, catalog, engine = self._build_runtime()
        parsed = interpret_instruction(phrase, settings=settings, catalog=catalog)
        resolved = self.context.resolve(parsed, settings=settings)

        if not resolved:
            msg = f"No se entendió la instrucción: '{phrase}'"
            self.memory.record_execution(phrase, "interpret", "", False, msg)
            print(msg, flush=True)
            return False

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
                return self._execute_and_record(engine, {"action": "open_file", "query": query}, phrase)
            except Exception:
                return self._execute_and_record(engine, {"action": "open_folder", "query": query}, phrase)

        print(f"Intención no soportada: {intent}", flush=True)
        return False