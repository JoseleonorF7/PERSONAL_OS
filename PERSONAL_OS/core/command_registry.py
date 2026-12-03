from core.tool_spec import ToolResult, ToolSpec
from tools.applications import ApplicationTool
from tools.files import FileTool
from tools.folders import FolderTool
from tools.processes import ProcessTool
from tools.projects import ProjectTool
from tools.browser import BrowserTool
from tools.web_tools import WebTools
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
    web = WebTools(settings)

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
            return files.open_configured_file(step["target"])
        if "path" in step:
            return files.open_path(step["path"])
        return files.open_by_query(step["query"], step.get("extension"))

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
        ctx = memory.get_context() if memory else {}
        msg = (
            f"Apps activas: {', '.join(active) if active else 'ninguna'}\n"
            f"Proyecto activo: {ctx.get('active_project') or 'ninguno'} | "
            f"Última app: {ctx.get('last_application') or 'ninguna'}"
        )
        return ToolResult(True, msg, {"active_processes": active, "context": ctx})

    registry.register_tool(ToolSpec("open_app", "Abre app configurada", {"target": "str"}, lambda s: apps.open_app(s["target"])))
    registry.register_tool(ToolSpec("open_discovered_app", "Abre app descubierta", {"target": "str", "kind": "str"}, lambda s: apps.open_discovered(s["target"], s["kind"], s.get("name", ""))))
    registry.register_tool(ToolSpec("run_script", "Ejecuta script autorizado", {"target": "str"}, lambda s: apps.run_script(s["target"]), risk_level="high", requires_confirmation=True))
    registry.register_tool(ToolSpec("open_resource", "Abre carpeta configurada", {"target": "str"}, lambda s: folders.open_resource(s["target"])))
    registry.register_tool(ToolSpec("open_folder", "Abre carpeta por ruta o búsqueda", {"path": "str?"}, lambda s: folders.open_path(s["path"]) if "path" in s else folders.open_by_query(s["query"])))
    registry.register_tool(ToolSpec("open_file", "Abre archivo autorizado", {"path": "str?"}, handle_open_file))
    registry.register_tool(ToolSpec("find_file", "Busca archivos por nombre", {"query": "str", "extension": "str?"}, handle_find_file))
    registry.register_tool(ToolSpec("search_content", "Busca texto dentro de documentos", {"query": "str", "extension": "str?"}, handle_search_content))
    registry.register_tool(ToolSpec("open_project", "Abre proyecto en VS Code", {"query": "str"}, lambda s: projects.open_project(s["query"])))
    registry.register_tool(ToolSpec("close_process", "Cierra proceso abierto", {"target": "str"}, lambda s: processes.close_process(s["target"]), risk_level="medium", requires_confirmation=True))
    registry.register_tool(ToolSpec("run_tool", "Ejecuta herramienta interna", {"target": "str"}, handle_run_tool))
    registry.register_tool(ToolSpec("refresh_index", "Reindexa apps y archivos", {}, handle_refresh_index))
    registry.register_tool(ToolSpec("list_skills", "Lista habilidades aprendidas", {}, handle_list_skills))
    registry.register_tool(ToolSpec("check_status", "Consulta estado y apps activas", {}, handle_check_status))
    registry.register_tool(
        ToolSpec(
            "open_browser",
            "Abre navegador con un perfil y/o URL opcional",
            {"profile": "str?", "url": "str?"},
            lambda s: browser.open_chrome(s.get("profile", ""), s.get("url", "")),
        )
    )
    registry.register_tool(
        ToolSpec(
            "open_web",
            "Abre cualquier sitio de web_sites.json con búsqueda/prompt y perfil",
            {"site": "str?", "query": "str?", "prompt": "str?", "profile": "str?", "url": "str?"},
            lambda s: web.open_site(
                site=s.get("site", ""),
                query=s.get("query", ""),
                prompt=s.get("prompt", ""),
                profile=s.get("profile", ""),
                url=s.get("url", ""),
            ),
        )
    )

    return registry