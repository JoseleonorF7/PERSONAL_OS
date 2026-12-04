from core.tool_spec import ToolResult
from tools.web_bridge import WebBridge


def handle_open_web(step: dict, web, tracker, rm_cfg: dict, max_active: int) -> ToolResult:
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
         hwnd=None,
         ttl_seconds=int(rm_cfg.get("web_ttl_seconds", 300)),
         max_active=max_active,
         close_previous_same_kind=bool(rm_cfg.get("replace_previous_web", False)),
     )
    if notes:
        res.message = f"{res.message} ({'; '.join(notes)})"
    return res


def handle_web_act(step: dict, web, tracker, rm_cfg: dict, max_active: int) -> ToolResult:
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
        hwnd=None,
        ttl_seconds=int(rm_cfg.get("web_ttl_seconds", 300)),
        max_active=max_active,
        close_previous_same_kind=bool(rm_cfg.get("replace_previous_web", False)),
    )
    if notes:
        res.message = f"{res.message} ({'; '.join(notes)})"
    return res


def handle_close_tab(step: dict) -> str:
    ok = WebBridge().queue_tab_command("close_tab")
    return (
        "Pestaña cerrada."
        if ok
        else "No hay pestaña activa registrada para cerrar."
    )
