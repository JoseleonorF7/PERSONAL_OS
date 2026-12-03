import re
import unicodedata
from pathlib import Path

WINDOWS_PATH_RE = re.compile(r"^[a-zA-Z]:[/\\]")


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

        # 2b. ¿Es una ruta directa de Windows (ej. devuelta por find en una observación)?
        if WINDOWS_PATH_RE.match(target) or target.startswith(("\\\\", "~")):
            ok, reason = self.path_validator.is_path_allowed(target)
            if not ok:
                raise ValueError(reason)
            resolved_path = Path(target).expanduser().resolve()
            if resolved_path.is_dir():
                return [{"action": "open_folder", "path": str(resolved_path)}]
            if resolved_path.is_file():
                return [{"action": "open_file", "path": str(resolved_path)}]
            raise ValueError(f"Ruta no encontrada: {resolved_path}")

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

        
        if action == "open_browser":
            resolved = {"action": "open_browser"}
            prof = str(step.get("profile") or "").strip()
            if prof and _norm(prof) not in {"chrome", "google", "navegador", "browser", "perfil", "predeterminado", "default"}:
                resolved["profile"] = prof
            url = str(step.get("url") or "").strip()
            if url:
                from tools.web_tools import WebTools
                found_site = WebTools(settings).find_site(url)
                if found_site and "://" not in url:
                    web_step = {"action": "open_web", "site": found_site[0]}
                    if "profile" in resolved:
                        web_step["profile"] = resolved["profile"]
                    return [web_step]
                resolved["url"] = url
            return [resolved]

        if action == "open_web":
            resolved = {"action": "open_web"}
            for field in ("site", "query", "prompt", "profile", "url", "mode"):
                if step.get(field):
                    resolved[field] = str(step[field]).strip()
            return [resolved]

        if action == "web_act":
            resolved = {"action": "web_act"}
            for field in ("goal", "site", "url", "prompt", "profile", "mode"):
                if step.get(field):
                    resolved[field] = str(step[field]).strip()
            return [resolved]
     
    
        
        if action == "open":
            raw_target = str(step.get("target") or "").strip()
            raw_query = str(step.get("query") or "").strip()
            if raw_target.lower() in {"file", "files", "folder", "folders", "archivo", "archivos", "carpeta", "carpetas"} and raw_query:
                resolved = {"action": "find_file", "query": raw_query}
                if step.get("extension"):
                    resolved["extension"] = step["extension"]
                return [resolved]

            target = raw_target or raw_query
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

        if action == "search_content":
            query = str(step.get("query") or step.get("target") or "").strip()
            if not query:
                raise ValueError("El paso 'search_content' requiere 'query'.")
            return [{"action": "search_content", "query": query}]

        if action == "close":
            target = str(step.get("target") or "").strip()
            if not target:
                raise ValueError("El paso 'close' requiere 'target'.")
            proc_key = self._find_exact_key(target, settings.get("processes", {}))
            return [{"action": "close_process", "target": proc_key or target}]

        if action == "run":
            target = str(step.get("target") or "").strip()
            script_key = self._find_exact_key(target, settings.get("scripts", {}))
            if not script_key:
                raise ValueError(f"Script no registrado: {target}")
            return [{"action": "run_script", "target": script_key}]

        if action in {"list_skills", "check_status"}:
          return [{"action": action}]
      
      
        return [step]