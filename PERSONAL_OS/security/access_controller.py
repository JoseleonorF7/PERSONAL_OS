import json
from pathlib import Path
from security.path_validator import PathValidator

BASE_DIR = Path(__file__).resolve().parent.parent
PERMISSIONS_FILE = BASE_DIR / "security" / "permissions.json"


class AccessController:
    def __init__(self, permissions_file: Path | None = None):
        self.permissions_file = permissions_file or PERMISSIONS_FILE
        with open(self.permissions_file, "r", encoding="utf-8") as file:
            self.rules = json.load(file)

        self.allowed_actions = set(self.rules.get("allowed_actions", []))
        self.blocked_actions = set(self.rules.get("blocked_actions", []))
        self.confirm_actions = set(self.rules.get("confirm_actions", []))
        self.max_steps = int(self.rules.get("max_plan_steps", 3))
        self.path_validator = PathValidator(self.permissions_file)

    def requires_confirmation(self, step: dict) -> bool:
        return step.get("action") in self.confirm_actions

    def authorize_step(self, step: dict, settings: dict) -> tuple[bool, str]:
        action = step.get("action")
        if not action or action in self.blocked_actions or action not in self.allowed_actions:
            return False, f"Acción no autorizada: {action}"

        if action == "open_app":
            target = step.get("target", "")
            if target not in settings.get("applications", {}):
                return False, f"Aplicación no registrada en settings.json: {target}"

        elif action == "open_resource":
            target = step.get("target", "")
            if target not in settings.get("resources", {}):
                return False, f"Carpeta no registrada en settings.json: {target}"
            return self.path_validator.is_path_allowed(settings["resources"][target])

        elif action == "open_file":
            target = step.get("target", "")
            files = settings.get("files", {})
            if not target or target not in files:
                return False, "La IA solo puede abrir archivos registrados en settings.json (use find_file para buscar)."
            return self.path_validator.is_path_allowed(files[target])

        elif action == "find_file":
            query = str(step.get("query", "")).strip()
            if not query:
                return False, "find_file requiere una consulta 'query' no vacía."

        elif action == "open_project":
            query = step.get("query", "")
            projects = settings.get("projects", {})
            if query not in projects:
                return False, f"Proyecto no registrado en settings.json: {query}"
            return self.path_validator.is_path_allowed(projects[query])

        elif action == "run_script":
            target = step.get("target", "")
            scripts = settings.get("scripts", {})
            if target not in scripts:
                return False, f"Solo se permiten scripts registrados: {target}"
            return self.path_validator.is_path_allowed(scripts[target])

        elif action == "close_process":
            target = step.get("target", "")
            if target not in settings.get("processes", {}):
                return False, f"Proceso no autorizado para cierre por IA: {target}"

        elif action == "open_folder":
            if "path" in step:
                return self.path_validator.is_path_allowed(step["path"])
            query = str(step.get("query", "")).strip()
            if not query:
                return False, "open_folder requiere 'path' o 'query'."

        return True, "OK"