from pathlib import Path

from core.resource_tracker import ResourceTracker
from core.tool_spec import ToolSpec
from tools.applications import ApplicationTool
from tools.browser import BrowserTool
from tools.code_workspace import CodeWorkspaceTool
from tools.files import FileTool
from tools.folders import FolderTool
from tools.processes import ProcessTool
from tools.projects import ProjectTool
from tools.web_tools import WebTools
from tools.win32_helper import close_window_gracefully, find_new_or_matching_window, list_visible_hwnds

from core.handlers.file_handlers import (
    handle_find_file as _h_find_file,
    handle_open_file as _h_open_file,
    handle_search_content as _h_search_content,
)
from core.handlers.system_handlers import (
    handle_check_status as _h_check_status,
    handle_cleanup_resources as _h_cleanup_resources,
    handle_list_skills as _h_list_skills,
    handle_refresh_index as _h_refresh_index,
    handle_run_tool as _h_run_tool,
)
from core.handlers.web_handlers import (
    handle_close_tab as _h_close_tab,
    handle_open_web as _h_open_web,
    handle_web_act as _h_web_act,
)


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

    def _track_with_window(
        fn,
        key: str,
        kind: str,
        label: str,
        ttl_key: str,
        title_hint: str = "",
        process_name: str = "",
    ) -> str:
        before = list_visible_hwnds()
        msg = fn()
        hwnd = find_new_or_matching_window(
            title_hint=title_hint or label,
            previous_hwnds=before,
            timeout=2.0,
        )
        ttl = int(rm_cfg.get(ttl_key, 600))
        notes = tracker.register(
            key=key,
            kind=kind,
            label=label,
            hwnd=hwnd,
            process_name=process_name,
            ttl_seconds=ttl,
            max_active=max_active,
        )
        return f"{msg} ({'; '.join(notes)})" if notes else msg

    def _handle_open_folder(step: dict) -> str:
        if "path" in step:
            name = Path(step["path"]).name or step["path"]
            return _track_with_window(
                lambda: folders.open_path(step["path"]),
                key=f"folder:{step['path']}",
                kind="folder",
                label=name,
                ttl_key="folder_ttl_seconds",
                title_hint=name,
            )
        return _track_with_window(
            lambda: folders.open_by_query(step["query"]),
            key=f"folder:{step['query']}",
            kind="folder",
            label=step["query"],
            ttl_key="folder_ttl_seconds",
        )

    def _handle_open_browser(step: dict) -> str:
        prof = step.get("profile", "")
        url = step.get("url", "")
        msg, hwnd = browser.open_chrome_tracked(profile=prof, url=url, new_window=True)
        notes = tracker.register(
            key=f"web:browser:{prof or 'default'}",
            kind="web",
            label=f"Chrome ({prof or 'default'})",
            hwnd=hwnd,
            ttl_seconds=int(rm_cfg.get("web_ttl_seconds", 300)),
            max_active=max_active,
        )
        return f"{msg} ({'; '.join(notes)})" if notes else msg

    def _handle_close_profile(step: dict) -> str:
        prof = str(step.get("profile", "")).strip()
        target_key = f"web:browser:{prof or 'default'}"
        with tracker._lock:
            res = tracker._resources.pop(target_key, None)
        if res and res.hwnd and close_window_gracefully(res.hwnd):
            return f"Perfil cerrado: {prof or 'default'}"
        return f"No hay ventana rastreada para el perfil '{prof or 'default'}'."

    registry.register_tool(ToolSpec(
        name="open_app",
        description="Abre una aplicación configurada en settings.json",
        parameters={"target": "Nombre clave de la app"},
        handler=lambda step: _track_with_window(
            lambda: apps.open_app(step["target"]),
            key=f"app:{step['target']}",
            kind="app",
            label=step["target"],
            ttl_key="app_ttl_seconds",
            process_name=settings.get("processes", {}).get(step["target"], ""),
        ),
    ))
    registry.register_tool(ToolSpec(
        name="open_discovered_app",
        description="Abre una aplicación o juego descubierto en el índice",
        parameters={"target": "Ruta o URI", "kind": "Tipo", "name": "Nombre visible"},
        handler=lambda step: _track_with_window(
            lambda: apps.open_discovered(step["target"], step["kind"], step.get("name", "")),
            key=f"dapp:{step.get('name') or step['target']}",
            kind="app",
            label=step.get("name") or step["target"],
            ttl_key="app_ttl_seconds",
        ),
    ))
    registry.register_tool(ToolSpec(
        name="open_resource",
        description="Abre una carpeta configurada en settings.json",
        parameters={"target": "Nombre clave de la carpeta"},
        handler=lambda step: _track_with_window(
            lambda: folders.open_resource(step["target"]),
            key=f"folder:{step['target']}",
            kind="folder",
            label=step["target"],
            ttl_key="folder_ttl_seconds",
        ),
    ))
    registry.register_tool(ToolSpec(
        name="open_folder",
        description="Abre una carpeta por ruta o búsqueda",
        parameters={"path": "Ruta opcional", "query": "Consulta opcional"},
        handler=_handle_open_folder,
    ))
    registry.register_tool(ToolSpec(
        name="open_file",
        description="Abre un archivo configurado, por ruta o por consulta",
        parameters={"target": "Clave opcional", "path": "Ruta opcional", "query": "Consulta opcional"},
        handler=lambda step: _h_open_file(step, files, _track_with_window),
    ))
    registry.register_tool(ToolSpec(
        name="find_file",
        description="Busca archivos en el índice local",
        parameters={"query": "Texto a buscar", "extension": "Extensión opcional"},
        handler=lambda step: _h_find_file(step, files),
    ))
    registry.register_tool(ToolSpec(
        name="search_content",
        description="Busca texto dentro de archivos indexados",
        parameters={"query": "Texto a buscar"},
        handler=_h_search_content,
    ))
    registry.register_tool(ToolSpec(
        name="open_project",
        description="Abre un proyecto en VS Code",
        parameters={"query": "Nombre del proyecto"},
        handler=lambda step: _track_with_window(
            lambda: projects.open_project(step["query"]),
            key=f"project:{step['query']}",
            kind="project",
            label=step["query"],
            ttl_key="app_ttl_seconds",
        ),
    ))
    registry.register_tool(ToolSpec(
        name="run_script",
        description="Ejecuta un script registrado",
        parameters={"target": "Nombre del script"},
        handler=lambda step: apps.run_script(step["target"]),
        risk_level="high",
        requires_confirmation=True,
    ))
    registry.register_tool(ToolSpec(
        name="close_process",
        description="Cierra un proceso permitido",
        parameters={"target": "Nombre del proceso o alias"},
        handler=lambda step: processes.close_process(step["target"]),
        risk_level="high",
        requires_confirmation=True,
    ))
    registry.register_tool(ToolSpec(
        name="run_tool",
        description="Ejecuta una herramienta interna registrada",
        parameters={"target": "Nombre de la herramienta"},
        handler=_h_run_tool,
    ))
    registry.register_tool(ToolSpec(
        name="refresh_index",
        description="Reindexa aplicaciones y archivos permitidos",
        parameters={},
        handler=_h_refresh_index,
    ))
    registry.register_tool(ToolSpec(
        name="list_skills",
        description="Lista las habilidades aprendidas",
        parameters={},
        handler=lambda step: _h_list_skills(step, memory),
    ))
    registry.register_tool(ToolSpec(
        name="check_status",
        description="Muestra procesos activos y contexto actual",
        parameters={},
        handler=lambda step: _h_check_status(step, settings, processes, tracker, memory),
    ))
    registry.register_tool(ToolSpec(
        name="cleanup_resources",
        description="Cierra recursos temporales rastreados",
        parameters={"mode": "all | last"},
        handler=lambda step: _h_cleanup_resources(step, tracker),
    ))
    registry.register_tool(ToolSpec(
        name="open_browser",
        description="Abre Google Chrome con perfil y URL opcionales",
        parameters={"profile": "Perfil opcional", "url": "URL opcional"},
        handler=_handle_open_browser,
    ))
    registry.register_tool(ToolSpec(
        name="open_web",
        description="Abre un sitio web o consulta una IA web",
        parameters={"site": "Sitio", "query": "Búsqueda", "prompt": "Prompt", "profile": "Perfil"},
        handler=lambda step: _h_open_web(step, web, tracker, rm_cfg, max_active),
    ))
    registry.register_tool(ToolSpec(
        name="web_act",
        description="Ejecuta una acción sobre una página web mediante la extensión",
        parameters={"goal": "Objetivo", "site": "Sitio", "url": "URL"},
        handler=lambda step: _h_web_act(step, web, tracker, rm_cfg, max_active),
    ))
    registry.register_tool(ToolSpec(
        name="close_tab",
        description="Cierra la última pestaña registrada por la extensión",
        parameters={},
        handler=_h_close_tab,
    ))
    registry.register_tool(ToolSpec(
        name="close_profile",
        description="Cierra la ventana rastreada de un perfil de Chrome",
        parameters={"profile": "Directorio del perfil"},
        handler=_handle_close_profile,
    ))
    registry.register_tool(ToolSpec(
        name="save_code",
        description="Guarda el código reciente en el sandbox y lo abre en VS Code",
        parameters={"source": "auto | last_web | clipboard", "filename": "Nombre opcional"},
        handler=lambda step: code_ws.save_and_open(
            source=step.get("source", "auto"),
            filename=step.get("filename", ""),
            raw_code=step.get("raw_code", ""),
            open_vscode=bool(step.get("open_vscode", True)),
        ),
    ))
    registry.register_tool(ToolSpec(
        name="run_workspace_script",
        description="Ejecuta el último script guardado en el sandbox",
        parameters={"path": "Ruta opcional"},
        handler=lambda step: code_ws.run_saved_script(path=step.get("path", "")),
        risk_level="high",
        requires_confirmation=True,
    ))

    return registry