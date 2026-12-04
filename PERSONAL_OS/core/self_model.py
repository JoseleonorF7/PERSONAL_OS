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
            "identity": "PERSONAL_OS / núcleo cognitivo local sobre Qwen3 en Windows.",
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
        snap = self.build_snapshot(settings, memory, registry)
        return json.dumps(snap, ensure_ascii=False)