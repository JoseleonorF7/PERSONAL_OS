import re
import unicodedata


def _norm(text: str) -> str:
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^\w\s]", " ", text).replace("_", " ")
    return " ".join(text.split())


class ResourceResolver:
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

        # 2. ¿Es una aplicación, proyecto, carpeta o archivo autorizado?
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

        # Si ya viene tipado internamente (ej: desde Python directo), pasarlo tal cual
        return [step]