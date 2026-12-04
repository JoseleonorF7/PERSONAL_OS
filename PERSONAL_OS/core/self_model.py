import json
from pathlib import Path


class SelfModel:
    def __init__(self, base_dir: Path):
        self.base_dir = base_dir

    def build_snapshot(self, settings: dict, memory, registry=None) -> dict:
        ctx = memory.get_context()
        prefs = memory.preferences.get_all()
        skills = [s["trigger"] for s in memory.list_skills()[:12]]
        errors = memory.get_errors(limit=3)
        knowledge = memory.recall("active_knowledge") or {}

        tools_summary = []
        if registry is not None:
            for spec in registry.list_specs():
                tools_summary.append(f"{spec.name}: {spec.description}")

        return {
            "identity": "Eithan (PERSONAL_OS / núcleo cognitivo local sobre Qwen3 en Windows).",
            "capabilities": tools_summary,
            "configured": {
                "workspaces": list(settings.get("workspaces", {}).keys()),
                "apps": list(settings.get("applications", {}).keys()),
                "projects": list(settings.get("projects", {}).keys()),
                "learned_skills": skills,
            },
            "preferences": prefs,
            "state": {
                "active_project": ctx.get("active_project"),
                "last_application": ctx.get("last_application"),
                "last_site": ctx.get("last_site"),
                "last_command": ctx.get("last_command"),
                "active_topic": knowledge.get("topic"),
            },
            "recent_errors": [e.get("message", "")[:120] for e in errors],
            "limits": [
                "No borra archivos ni ejecuta shell libre sin herramienta autorizada.",
                "Pide confirmación antes de ejecutar scripts o cerrar procesos.",
            ],
        }

    def to_compact_text(self, settings: dict, memory, registry=None) -> str:
        ctx = memory.get_context()
        apps = ", ".join(settings.get("applications", {}).keys()) or "ninguna"
        workspaces = ", ".join(settings.get("workspaces", {}).keys()) or "ninguno"
        projects = ", ".join(settings.get("projects", {}).keys()) or "ninguno"
        skills = ", ".join(s["trigger"] for s in memory.list_skills()[:6]) or "ninguna"
        tools = ", ".join(s.name for s in registry.list_specs()) if registry else ""
        return (
            f"Apps configuradas: {apps}. Workspaces: {workspaces}. Proyectos: {projects}. "
            f"Habilidades aprendidas: {skills}. "
            f"Estado: proyecto={ctx.get('active_project') or 'ninguno'}, "
            f"ultima_app={ctx.get('last_application') or 'ninguna'}, "
            f"ultimo_sitio={ctx.get('last_site') or 'ninguno'}. "
            f"Herramientas internas: {tools}."
        )

    def to_human_summary(self, settings: dict, memory, registry=None) -> str:
        ctx = memory.get_context()
        apps = ", ".join(settings.get("applications", {}).keys()) or "ninguna"
        projects = ", ".join(settings.get("projects", {}).keys()) or "ninguno"
        n_tools = len(registry.list_specs()) if registry else 0
        return (
            f"Puedo controlar tu PC con {n_tools} herramientas locales y web: "
            f"abrir apps ({apps}), proyectos ({projects}), buscar archivos por nombre o contenido, "
            f"consultar Google/ChatGPT/Gemini y guardar o ejecutar scripts en VS Code con tu confirmación. "
            f"Ahora mismo tu proyecto activo es '{ctx.get('active_project') or 'ninguno'}' "
            f"y la última web usada fue '{ctx.get('last_site') or 'ninguna'}'."
        )