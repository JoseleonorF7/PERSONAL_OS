import re
import unicodedata
from pathlib import Path


def _norm(text: str) -> str:
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^\w\s]", " ", text).replace("_", " ")
    return " ".join(text.split())


class ResourceResolver:
    def __init__(self):
        from security.path_validator import PathValidator
        from tools.app_discoverer import AppDiscoverer
        from tools.file_finder import FileFinder

        self.app_discoverer = AppDiscoverer()
        self.file_finder = FileFinder()
        self.path_validator = PathValidator(Path(__file__).resolve().parent.parent / "security" / "permissions.json")

    def _find_exact_key(self, name: str, section: dict) -> str | None:
        target_norm = _norm(name)
        if not target_norm:
            return None
        for key in section:
            if _norm(key) == target_norm:
                return key
        return None

    def resolve_open_target(self, target: str, settings: dict) -> list[dict]:
        # 1. ¿Es un workspace configurado?
        ws_key = self._find_exact_key(target, settings.get("workspaces", {}))
        if ws_key:
            expanded: list[dict] = []
            for item in settings["workspaces"][ws_key]:
                expanded.extend(self.resolve_open_target(item, settings))
            return expanded

        # 2. ¿Es una aplicación, proyecto, carpeta o archivo autorizado en settings.json?
        app_key = self._find_exact_key(target, settings.get("applications", {}))
        if app_key:
            return [{"action": "open_app", "target": app_key}]

        proj_key = self._find_exact_key(target, settings.get("projects", {}))
        if proj_key:
            return [{"action": "open_project", "query": proj_key}]

        res_key = self._find_exact_key(target, settings.get("resources", {}))
        if res_key:
            return [{"action": "open_resource", "target": res_key}]

        file_key = self._find_exact_key(target, settings.get("files", {}))
        if file_key:
            return [{"action": "open_file", "target": file_key}]

        # 3. ¿Está en el índice de apps/juegos descubiertos?
        app_matches = self.app_discoverer.find(target, limit=1, min_score=0.82)
        if app_matches:
            m = app_matches[0]
            if m["kind"] == "configured":
                return [{"action": "open_app", "target": m["target"]}]
            return [{
                "action": "open_discovered_app",
                "name": m["name"],
                "kind": m["kind"],
                "target": m["target"],
            }]

        # 4. ¿Está en el índice local de carpetas/archivos autorizados?
        file_matches = self.file_finder.find(target, limit=1)
        if file_matches and file_matches[0]["score"] >= 0.85:
            m = file_matches[0]
            if self.path_validator.is_path_allowed(m["path"])[0]:
                if m["type"] == "folder":
                    return [{"action": "open_folder", "path": m["path"]}]
                return [{"action": "open_file", "path": m["path"]}]

        raise ValueError(f"Recurso autorizado no encontrado para 'open': {target}")

    def resolve_step(self, step: dict, settings: dict) -> list[dict]:
        action = step.get("action")

        if action == "open":
            target = str(step.get("target") or step.get("query") or "").strip()
            if not target:
                raise ValueError("El paso 'open' requiere 'target'.")
            return self.resolve_open_target(target, settings)

        if action == "find":
            query = str(step.get("query") or step.get("target") or "").strip()
            if not query:
                raise ValueError("El paso 'find' requiere 'query'.")
            resolved = {"action": "find_file", "query": query}
            if step.get("extension"):
                resolved["extension"] = step["extension"]
            return [resolved]

        if action == "close":
            target = str(step.get("target") or "").strip()
            proc_key = self._find_exact_key(target, settings.get("processes", {}))
            if not proc_key:
                raise ValueError(f"Proceso no autorizado para cierre: {target}")
            return [{"action": "close_process", "target": proc_key}]

        if action == "run":
            target = str(step.get("target") or "").strip()
            script_key = self._find_exact_key(target, settings.get("scripts", {}))
            if not script_key:
                raise ValueError(f"Script no registrado: {target}")
            return [{"action": "run_script", "target": script_key}]

        return [step]