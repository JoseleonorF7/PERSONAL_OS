import json
import re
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
            if "path" in step:
                return self.path_validator.is_path_allowed(step["path"])
            target = step.get("target", "")
            files = settings.get("files", {})
            if not target or target not in files:
                return False, "Archivo no autorizado."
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
            from tools.processes import ProcessTool

            target = str(step.get("target", "")).strip()
            if not target:
                return False, "close_process requiere 'target'."
            proc_tool = ProcessTool(settings)
            image_name = proc_tool.resolve_image_name(target)
            if proc_tool.is_protected(image_name):
                return False, f"Proceso crítico protegido por seguridad: {image_name}"

        elif action == "open_folder":
            if "path" in step:
                return self.path_validator.is_path_allowed(step["path"])
            query = str(step.get("query", "")).strip()
            if not query:
                return False, "open_folder requiere 'path' o 'query'."

        elif action == "open_discovered_app":
            
            kind = step.get("kind", "")
            target = step.get("target", "")
            if kind == "portable_exe":
                from tools.app_discoverer import get_portable_exe_roots

                p = Path(target).resolve()
                ok_path = self.path_validator.is_path_allowed(str(p))[0]
                ok = (
                    ok_path
                    and p.is_file()
                    and p.suffix.lower() == ".exe"
                    and any(p.is_relative_to(r) for r in get_portable_exe_roots(self.permissions_file))
                )
                return ok, "OK" if ok else f"Ejecutable fuera de carpetas portables permitidas: {p}"
            
            if kind == "configured":
                ok = target in settings.get("applications", {})
                return ok, "OK" if ok else f"App no registrada: {target}"
            if kind == "steam":
                ok = bool(re.fullmatch(r"steam://rungameid/\d+", target))
                return ok, "OK" if ok else "URI Steam inválida"
            if kind == "shortcut":
                from tools.app_discoverer import get_allowed_shortcut_roots

                p = Path(target).resolve()
                ok = p.is_file() and p.suffix.lower() in {".lnk", ".url"} and any(
                    p.is_relative_to(r) for r in get_allowed_shortcut_roots()
                )
                return ok, "OK" if ok else f"Acceso directo fuera de rutas permitidas: {p}"
            if kind == "uwp":
                ok = bool(re.fullmatch(r"[A-Za-z0-9._!\\-]+", target))
                return ok, "OK" if ok else f"AppID UWP inválido: {target}"
            return False, f"Tipo de app no autorizado: {kind}"

        elif action == "open_browser":
         url = str(step.get("url", "")).strip()
         if url:
             from urllib.parse import urlparse
             parsed = urlparse(url)
             if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                 return False, f"URL no permitida: {url}"
             
        elif action == "open_web":
            site = str(step.get("site", "")).strip()
            url = str(step.get("url", "")).strip()
            if not site and not url:
                return False, "open_web requiere 'site' o 'url'."
            if url:
                from urllib.parse import urlparse
                parsed = urlparse(url)
                if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                    return False, f"URL no permitida: {url}"
        elif action == "web_act":
            goal = str(step.get("goal", "")).strip()
            prompt = str(step.get("prompt", "")).strip()
            url = str(step.get("url", "")).strip()
            site = str(step.get("site", "")).strip()
            if not (goal or prompt or url or site):
                return False, "web_act requiere 'goal', 'prompt', 'site' o 'url'."
            if url:
                from urllib.parse import urlparse
                parsed = urlparse(url)
                if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                    return False, f"URL no permitida: {url}"
                
        return True, "OK"