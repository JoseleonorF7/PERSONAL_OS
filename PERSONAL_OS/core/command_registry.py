from tools.applications import ApplicationTool
from tools.files import FileTool
from tools.folders import FolderTool
from tools.processes import ProcessTool
from tools.projects import ProjectTool


class CommandRegistry:
    def __init__(self):
        self._handlers = {}

    def register(self, action_name: str, handler) -> None:
        self._handlers[action_name] = handler

    def get(self, action_name: str):
        return self._handlers.get(action_name)


def build_default_registry(settings: dict) -> CommandRegistry:
    registry = CommandRegistry()

    apps = ApplicationTool(settings)
    folders = FolderTool(settings)
    files = FileTool(settings)
    projects = ProjectTool(settings)
    processes = ProcessTool(settings)
    
    def handle_search_content(step: dict) -> str:
        from tools.content_search import ContentSearchTool

        query = step.get("query", "")
        matches = ContentSearchTool().search(
            query=query,
            extension=step.get("extension"),
            limit=5,
        )
        matches = ContentSearchTool().search(query=query, limit=5)
        if not matches:
            return f"No se encontró contenido coincidente para '{query}'."
        lines = [f"Coincidencias de contenido para '{query}':"]
        for idx, m in enumerate(matches, 1):
            lines.append(f"  {idx}. {m['path']}\n     ...{m['snippet']}...")
        return "\n".join(lines)

    registry.register("search_content", handle_search_content)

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

    def handle_find_file(step: dict) -> str:
        query = step.get("query", "")
        matches = files.find_files(
            query=query,
            extension=step.get("extension"),
            limit=5,
        )
        if not matches:
            return f"No se encontraron archivos para '{query}'"
        lines = [f"Resultados para '{query}':"]
        for idx, item in enumerate(matches, 1):
            lines.append(f"  {idx}. {item['path']} (score: {item['score']})")
        return "\n".join(lines)

    def handle_refresh_index(step: dict) -> str:
        from tools.app_discoverer import AppDiscoverer
        from tools.path_manager import PathManager

        apps_data = AppDiscoverer().build_index()
        pm = PathManager()
        paths_items = pm.scan_allowed_roots()
        pm.export_json()
        return f"Índice actualizado: {apps_data['total']} apps/juegos, {len(paths_items)} archivos/carpetas."

    registry.register("open_app", lambda s: apps.open_app(s["target"]))
    registry.register("open_discovered_app", lambda s: apps.open_discovered(s["target"], s["kind"], s.get("name", "")))
    registry.register("run_script", lambda s: apps.run_script(s["target"]))
    registry.register("open_resource", lambda s: folders.open_resource(s["target"]))
    registry.register(
        "open_folder",
        lambda s: folders.open_path(s["path"]) if "path" in s else folders.open_by_query(s["query"]),
    )
    registry.register("open_file", handle_open_file)
    registry.register("find_file", handle_find_file)
    registry.register("open_project", lambda s: projects.open_project(s["query"]))
    registry.register("close_process", lambda s: processes.close_process(s["target"]))
    registry.register("run_tool", handle_run_tool)
    registry.register("refresh_index", handle_refresh_index)

    return registry