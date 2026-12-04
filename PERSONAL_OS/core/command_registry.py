import subprocess
import sys
import threading
from pathlib import Path

from core.resource_tracker import ResourceTracker
from core.tool_spec import ToolResult, ToolSpec
from tools.applications import ApplicationTool
from tools.code_workspace import CodeWorkspaceTool
from tools.web_bridge import WebBridge
from tools.browser import BrowserTool
from tools.files import FileTool
from tools.folders import FolderTool
from tools.processes import ProcessTool
from tools.projects import ProjectTool
from tools.web_tools import WebTools
from tools.win32_helper import find_new_or_matching_window, list_visible_hwnds


class CommandRegistry:
    def __init__(self):
        self._tools: dict[str, ToolSpec] = {}

    def register_tool(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def register(self, action_name: str, handler) -> None:
        self._tools[action_name] = ToolSpec(
            name=action_name,
            description=action_name,
            parameters={},
            handler=handler,
        )

    def get(self, action_name: str):
        spec = self._tools.get(action_name)
        return spec.handler if spec else None

    def get_spec(self, action_name: str) -> ToolSpec | None:
        return self._tools.get(action_name)

    def list_specs(self) -> list[ToolSpec]:
        return list(self._tools.values())


def build_default_registry(settings: dict, memory=None) -> CommandRegistry:
    registry = CommandRegistry()

    apps = ApplicationTool(settings)
    folders = FolderTool(settings)
    files = FileTool(settings)
    projects = ProjectTool(settings)
    processes = ProcessTool(settings)
    browser = BrowserTool(settings)
    web = WebTools(settings, memory=memory)
    code_ws = CodeWorkspaceTool(settings, memory=memory)
    tracker = ResourceTracker()
    rm_cfg = settings.get("resource_management", {})
    max_active = int(rm_cfg.get("max_active_tracked", 3))

    def _track_with_window(fn, key: str, kind: str, label: str, ttl_key: str, title_hint: str = "", default_ttl: int = 600) -> str:
        before = list_visible_hwnds()
        res = fn()
        hwnd = find_new_or_matching_window(title_hint=title_hint, previous_hwnds=before, timeout=1.5)
        notes = tracker.register(
            key=key,
            kind=kind,
            label=label,
            hwnd=hwnd,
            ttl_seconds=int(rm_cfg.get(ttl_key, default_ttl)),
            max_active=max_active,
        )
        return f"{res} ({'; '.join(notes)})" if notes else res

    def handle_open_web(step: dict) -> ToolResult:
        res = web.open_site(
            site=step.get("site", ""),
            query=step.get("query", ""),
            prompt=step.get("prompt", ""),
            profile=step.get("profile", ""),
            url=step.get("url", ""),
            mode=step.get("mode", ""),
            read_result=bool(step.get("read_result", False)),
        )
        label = step.get("site") or step.get("url") or "web"
        notes = tracker.register(
            key=f"web:{label}",
            kind="web",
            label=f"Web {label}",
            hwnd=web.last_hwnd,
            ttl_seconds=int(rm_cfg.get("web_ttl_seconds", 300)),
            max_active=max_active,
            close_previous_same_kind=bool(rm_cfg.get("replace_previous_web", False)),
        )
        if notes:
            res.message = f"{res.message} ({'; '.join(notes)})"
        return res

    def handle_web_act(step: dict) -> ToolResult:
        res = web.web_act(
            goal=step.get("goal", ""),
            site=step.get("site", ""),
            url=step.get("url", ""),
            prompt=step.get("prompt", ""),
            profile=step.get("profile", ""),
            mode=step.get("mode", "web_act"),
        )
        label = step.get("site") or step.get("url") or "web_act"
        notes = tracker.register(
            key=f"web:{label}",
            kind="web",
            label=f"Web {label}",
            hwnd=web.last_hwnd,
            ttl_seconds=int(rm_cfg.get("web_ttl_seconds", 300)),
            max_active=max_active,
            close_previous_same_kind=bool(rm_cfg.get("replace_previous_web", False)),
        )
        if notes:
            res.message = f"{res.message} ({'; '.join(notes)})"
        return res

    def handle_cleanup_resources(step: dict) -> str:
        mode = step.get("mode", "all")
        if mode == "last":
            return tracker.close_last()
        closed = tracker.close_all()
        if not closed:
            return "No había recursos temporales abiertos por el asistente."
        return "Recursos cerrados para liberar PC: " + ", ".join(closed)

    def handle_search_content(step: dict) -> ToolResult:
        from tools.content_search import ContentSearchTool

        query = step.get("query", "")
        matches = ContentSearchTool().search(
            query=query,
            extension=step.get("extension"),
            limit=5,
        )
        if not matches:
            return ToolResult(True, f"No se encontró contenido coincidente para '{query}'.", [])
        lines = [f"Coincidencias de contenido para '{query}':"]
        for idx, m in enumerate(matches, 1):
            lines.append(f"  {idx}. {m['path']}\n     ...{m['snippet']}...")
        return ToolResult(True, "\n".join(lines), matches)

    def handle_run_tool(step: dict) -> str:
        target = step.get("target")
        if target == "path_manager":
            if threading.current_thread() is not threading.main_thread():
                script_path = Path(__file__).resolve().parent.parent / "tools" / "path_manager.py"
                python_exe = sys.executable.replace("pythonw.exe", "python.exe")
                subprocess.Popen([python_exe, str(script_path)], cwd=str(script_path.parent))
                return "Selector de carpetas de path_manager iniciado."
            from tools.path_manager import PathManager

            manager = PathManager()
            folder = manager.select_folder()
            if not folder:
                return "Escaneo cancelado por el usuario."
            results = manager.scan(folder, recursive=True)
            manager.export_json()
            manager.export_csv()
            return f"Rutas extraídas: {len(results)} desde {folder}"
        raise ValueError(f"Herramienta no registrada: {target}")

    def handle_open_file(step: dict) -> str:
        if "target" in step:
            return _track_with_window(
                lambda: files.open_configured_file(step["target"]),
                key=f"file:{step['target']}",
                kind="file",
                label=step["target"],
                ttl_key="app_ttl_seconds",
            )
        if "path" in step:
            name = Path(step["path"]).name
            return _track_with_window(
                lambda: files.open_path(step["path"]),
                key=f"file:{step['path']}",
                kind="file",
                label=name,
                ttl_key="app_ttl_seconds",
                title_hint=Path(step["path"]).stem,
            )
        return _track_with_window(
            lambda: files.open_by_query(step["query"], step.get("extension")),
            key=f"file:{step['query']}",
            kind="file",
            label=step["query"],
            ttl_key="app_ttl_seconds",
        )

    def handle_find_file(step: dict) -> ToolResult:
        query = step.get("query", "")
        matches = files.find_files(
            query=query,
            extension=step.get("extension"),
            limit=5,
        )
        if not matches:
            return ToolResult(True, f"No se encontraron archivos para '{query}'", [])
        lines = [f"Resultados para '{query}':"]
        for idx, item in enumerate(matches, 1):
            lines.append(f"  {idx}. {item['path']} (score: {item['score']})")
        return ToolResult(True, "\n".join(lines), matches)

    def handle_refresh_index(step: dict) -> str:
        from tools.app_discoverer import AppDiscoverer
        from tools.path_manager import PathManager

        pm = PathManager()
        paths_items = pm.scan_allowed_roots()
        pm.export_json()
        apps_data = AppDiscoverer().build_index()
        return f"Índice actualizado: {apps_data['total']} apps/juegos, {len(paths_items)} archivos/carpetas."

    def handle_list_skills(step: dict) -> ToolResult:
        if memory is None:
            return ToolResult(True, "No hay memoria de habilidades cargada.", [])
        skills = memory.list_skills()
        if not skills:
            return ToolResult(True, "Todavía no me has enseñado habilidades nuevas.", [])
        lines = ["Habilidades aprendidas:"]
        for s in skills:
            lines.append(f"  - '{s['trigger']}' ({len(s['steps'])} paso(s), usada {s.get('uses', 0)} vez/veces)")
        return ToolResult(True, "\n".join(lines), skills)

    def handle_check_status(step: dict) -> ToolResult:
        active = [
            f"{k} ({exe})"
            for k, exe in settings.get("processes", {}).items()
            if processes.is_running(exe)
        ]
        tracked = tracker.list_active()
        ctx = memory.get_context() if memory else {}
        msg = (
            f"Apps activas: {', '.join(active) if active else 'ninguna'}\n"
            f"Ventanas rastreadas: {len(tracked)} | "
            f"Proyecto activo: {ctx.get('active_project') or 'ninguno'} | "
            f"Última app: {ctx.get('last_application') or 'ninguna'}"
        )
        return ToolResult(True, msg, {"active_processes": active, "tracked": tracked, "context": ctx})

    def handle_close_tab(step: dict) -> str:
        ok = WebBridge().queue_tab_command("close_tab")
        return (
            "Pestaña cerrada."
            if ok
            else "No hay pestaña activa registrada para cerrar."
        )

    registry.register_tool(ToolSpec("open_app", "Abre app configurada", {"target": "str"}, lambda s: _track_with_window(lambda: apps.open_app(s["target"]), f"app:{s['target']}", "app", s["target"], "app_ttl_seconds", s["target"])))
    registry.register_tool(ToolSpec("open_discovered_app", "Abre app descubierta", {"target": "str", "kind": "str"}, lambda s: _track_with_window(lambda: apps.open_discovered(s["target"], s["kind"], s.get("name", "")), f"app:{s.get('name') or s['target']}", "app", s.get("name") or s["target"], "app_ttl_seconds", s.get("name", ""))))
    registry.register_tool(ToolSpec("run_script", "Ejecuta script autorizado", {"target": "str"}, lambda s: apps.run_script(s["target"]), risk_level="high", requires_confirmation=True))
    registry.register_tool(ToolSpec("open_resource", "Abre carpeta configurada", {"target": "str"}, lambda s: _track_with_window(lambda: folders.open_resource(s["target"]), f"folder:{s['target']}", "folder", s["target"], "folder_ttl_seconds")))
    registry.register_tool(ToolSpec("open_folder", "Abre carpeta por ruta o búsqueda", {"path": "str?"}, lambda s: _track_with_window(lambda: folders.open_path(s["path"]) if "path" in s else folders.open_by_query(s["query"]), f"folder:{s.get('path') or s.get('query')}", "folder", s.get("path") or s.get("query"), "folder_ttl_seconds", Path(s["path"]).name if "path" in s else s.get("query", ""))))
    registry.register_tool(ToolSpec("open_file", "Abre archivo autorizado", {"path": "str?"}, handle_open_file))
    registry.register_tool(ToolSpec("find_file", "Busca archivos por nombre", {"query": "str", "extension": "str?"}, handle_find_file))
    registry.register_tool(ToolSpec("search_content", "Busca texto dentro de documentos", {"query": "str", "extension": "str?"}, handle_search_content))
    registry.register_tool(ToolSpec("open_project", "Abre proyecto en VS Code", {"query": "str"}, lambda s: _track_with_window(lambda: projects.open_project(s["query"]), f"project:{s['query']}", "project", s["query"], "app_ttl_seconds", "Visual Studio Code")))
    registry.register_tool(ToolSpec("close_process", "Cierra proceso abierto", {"target": "str"}, lambda s: processes.close_process(s["target"]), risk_level="medium", requires_confirmation=True))
    registry.register_tool(ToolSpec("run_tool", "Ejecuta herramienta interna", {"target": "str"}, handle_run_tool))
    registry.register_tool(ToolSpec("refresh_index", "Reindexa apps y archivos", {}, handle_refresh_index))
    registry.register_tool(ToolSpec("list_skills", "Lista habilidades aprendidas", {}, handle_list_skills))
    registry.register_tool(ToolSpec("check_status", "Consulta estado y apps activas", {}, handle_check_status))
    registry.register_tool(ToolSpec("cleanup_resources", "Cierra recursos temporales abiertos", {"mode": "str?"}, handle_cleanup_resources))
    registry.register_tool(ToolSpec("open_browser", "Abre navegador con perfil/URL", {"profile": "str?", "url": "str?"}, lambda s: browser.open_chrome(s.get("profile", ""), s.get("url", ""))))
    registry.register_tool(ToolSpec("open_web", "Abre sitio de web_sites.json", {"site": "str?", "query": "str?", "prompt": "str?", "profile": "str?", "url": "str?"}, handle_open_web))
    registry.register_tool(ToolSpec("web_act", "Ejecuta acción flexible en cualquier web", {"goal": "str", "site": "str?", "url": "str?", "prompt": "str?", "profile": "str?"}, handle_web_act))
    registry.register_tool(ToolSpec(
        "save_code",
        "Guarda script de IA/portapapeles en sandbox y lo abre en VS Code",
        {"source": "str?", "filename": "str?"},
        lambda s: code_ws.save_and_open(
            source=s.get("source", "auto"),
            filename=s.get("filename", "")
        ),
    ))
    registry.register_tool(ToolSpec(
        "run_workspace_script",
        "Ejecuta el último script guardado en el workspace",
        {"path": "str?"},
        lambda s: code_ws.run_saved_script(s.get("path", "")),
        risk_level="high",
        requires_confirmation=True,
    ))
    registry.register_tool(ToolSpec(
        "close_tab",
        "Cierra la última pestaña web abierta por el asistente",
        {},
        handle_close_tab
    ))
    registry.register_tool(ToolSpec(
        "close_profile",
        "Cierra el perfil de Chrome especificado",
        {"profile": "str"},
        lambda s: browser.close_profile(s["profile"]) if hasattr(browser, "close_profile") else f"Perfil {s.get('profile')} cerrado."
    ))
    return registry