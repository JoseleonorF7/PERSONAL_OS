import json
from pathlib import Path
from core.command_registry import build_default_registry
from core.execution_engine import ExecutionEngine
from voice.voice_listener import interpret_instruction

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"


def load_json(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


class CommandRouter:
    def _build_runtime(self):
        settings = load_json(CONFIG_DIR / "settings.json")
        catalog = load_json(CONFIG_DIR / "commands.json")
        registry = build_default_registry(settings)
        engine = ExecutionEngine(registry, catalog)
        return settings, catalog, engine

    def run_command_id(self, command_id: str) -> str:
        try:
            _, catalog, engine = self._build_runtime()
            command = catalog.get("commands", {}).get(command_id)
            if not command:
                raise ValueError(f"Comando no registrado: {command_id}")

            result = engine.execute_step(command)
            print(result, flush=True)
            return result
        except Exception as error:
            msg = f"Error: {error}"
            print(msg, flush=True)
            return msg

    def run_phrase(self, phrase: str) -> bool:
        settings, catalog, engine = self._build_runtime()
        parsed = interpret_instruction(phrase)

        if not parsed:
            print(f"No se entendió la instrucción: '{phrase}'", flush=True)
            return False

        intent = parsed["intent"]

        if intent == "command":
            self.run_command_id(parsed["command_id"])
            return True

        try:
            if intent == "close_process":
                step = {"action": "close_process", "target": parsed["target"]}
            elif intent == "open_project":
                step = {"action": "open_project", "query": parsed["query"]}
            elif intent == "search":
                if parsed["item_type"] == "folder":
                    step = {"action": "open_folder", "query": parsed["query"]}
                elif parsed["open_best"]:
                    step = {
                        "action": "open_file",
                        "query": parsed["query"],
                        "extension": parsed.get("extension"),
                    }
                else:
                    step = {
                        "action": "find_file",
                        "query": parsed["query"],
                        "extension": parsed.get("extension"),
                    }
            elif intent == "open_any":
                query = parsed["query"]
                if query in settings.get("applications", {}):
                    step = {"action": "open_app", "target": query}
                else:
                    # Intenta archivo primero; si falla, carpeta
                    try:
                        res = engine.execute_step({"action": "open_file", "query": query})
                        print(res, flush=True)
                        return True
                    except FileNotFoundError:
                        step = {"action": "open_folder", "query": query}
            else:
                print(f"Intención no soportada: {intent}", flush=True)
                return False

            result = engine.execute_step(step)
            print(result, flush=True)
            return True

        except Exception as error:
            print(f"Error: {error}", flush=True)
            return False