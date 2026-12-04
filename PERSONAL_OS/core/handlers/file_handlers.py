from pathlib import Path
from core.tool_spec import ToolResult


def handle_open_file(step: dict, files, _track_with_window) -> str:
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


def handle_find_file(step: dict, files) -> ToolResult:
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
