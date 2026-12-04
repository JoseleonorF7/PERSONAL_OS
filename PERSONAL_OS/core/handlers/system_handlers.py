import sys
import threading
from pathlib import Path
from core.tool_spec import ToolResult


def handle_run_tool(step: dict) -> str:
    target = step.get("target")
    if target == "path_manager":
        if threading.current_thread() is not threading.main_thread():
            script_path = Path(__file__).resolve().parent.parent.parent / "tools" / "path_manager.py"
            python_exe = sys.executable.replace("pythonw.exe", "python.exe")
            subprocess_popen = __import__("subprocess").Popen
            subprocess_popen([python_exe, str(script_path)], cwd=str(script_path.parent))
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


def handle_refresh_index(step: dict) -> str:
    from tools.app_discoverer import AppDiscoverer
    from tools.path_manager import PathManager

    pm = PathManager()
    paths_items = pm.scan_allowed_roots()
    pm.export_json()
    apps_data = AppDiscoverer().build_index()
    return f"Índice actualizado: {apps_data['total']} apps/juegos, {len(paths_items)} archivos/carpetas."


def handle_list_skills(step: dict, memory) -> ToolResult:
    if memory is None:
        return ToolResult(True, "No hay memoria de habilidades cargada.", [])
    skills = memory.list_skills()
    if not skills:
        return ToolResult(True, "Todavía no me has enseñado habilidades nuevas.", [])
    lines = ["Habilidades aprendidas:"]
    for s in skills:
        lines.append(f"  - '{s['trigger']}' ({len(s['steps'])} paso(s), usada {s.get('uses', 0)} vez/veces)")
    return ToolResult(True, "\n".join(lines), skills)


def handle_check_status(step: dict, settings: dict, processes, tracker, memory) -> ToolResult:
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


def handle_cleanup_resources(step: dict, tracker) -> str:
    mode = step.get("mode", "all")
    if mode == "last":
        return tracker.close_last()
    closed = tracker.close_all()
    if not closed:
        return "No había recursos temporales abiertos por el asistente."
    return "Recursos cerrados para liberar PC: " + ", ".join(closed)
