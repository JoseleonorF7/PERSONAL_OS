from core.memory_manager import MemoryManager


class ContextManager:
    def __init__(self, memory: MemoryManager):
        self.memory = memory

    def _format_current_context(self) -> str:
        ctx = self.memory.get_context()
        active_project = ctx.get("active_project") or "ninguno"
        last_app = ctx.get("last_application") or "ninguna"
        last_resource = ctx.get("last_resource") or "ninguna"
        last_cmd = ctx.get("last_command") or "ninguna"
        return (
            f"Contexto actual:\n"
            f"  - Proyecto activo: {active_project}\n"
            f"  - Última aplicación: {last_app}\n"
            f"  - Última carpeta/recurso: {last_resource}\n"
            f"  - Última orden: {last_cmd}"
        )

    def _format_recent_history(self) -> str:
        events = self.memory.get_history(limit=5)
        if not events:
            return "Todavía no hay historial de acciones."
        lines = ["Últimas acciones:"]
        for ev in events:
            icon = "OK" if ev.get("success") else "ERROR"
            lines.append(f"  - [{icon}] {ev.get('input')} -> {ev.get('intent')} ({ev.get('target')})")
        return "\n".join(lines)

    def _format_recent_errors(self) -> str:
        errors = self.memory.get_errors(limit=5)
        if not errors:
            return "No hay errores registrados recientemente."
        lines = ["Últimos errores:"]
        for err in errors:
            lines.append(f"  - {err.get('timestamp')}: {err.get('input')} -> {err.get('message')}")
        return "\n".join(lines)

    def resolve(self, parsed: dict | None, settings: dict) -> dict | None:
        if not parsed:
            return None

        intent = parsed["intent"]

        # 1. Consultas directas a la memoria
        if intent == "memory_query":
            qtype = parsed.get("query_type")
            if qtype == "recent_history":
                return {"intent": "response", "message": self._format_recent_history()}
            if qtype == "recent_errors":
                return {"intent": "response", "message": self._format_recent_errors()}
            return {"intent": "response", "message": self._format_current_context()}

        # 2. Preferencias (ej: "abre mi editor", "cierra mi navegador")
        if intent == "preference":
            pref_key = parsed["pref_key"]
            target = self.memory.get_preference(pref_key)
            if not target:
                return {"intent": "response", "message": f"No hay preferencia configurada para {pref_key}."}
            return {
                "intent": "step",
                "step": {"action": parsed["action"], "target": target},
            }

        # 3. Órdenes dependientes de contexto previo
        if intent == "context":
            target_type = parsed.get("target_type")
            
            if target_type == "ask_last_site":
             last_site = self.memory.recall("last_site")
             if not last_site:
                 return {"intent": "response", "message": "Primero abre una página o IA (ej: 'abre gemini' o 'abre chatgpt')."}
             step = {"action": "open_web", "site": last_site, "prompt": parsed.get("prompt", "")}
             last_prof = self.memory.recall("last_profile")
             if last_prof:
                 step["profile"] = last_prof
             return {"intent": "step", "step": step}

            if target_type == "last_project":
                project = self.memory.recall("last_project") or self.memory.get_preference("default_project")
                if not project:
                    return {"intent": "response", "message": "No recuerdo ningún proyecto reciente."}
                return {"intent": "step", "step": {"action": "open_project", "query": project}}

            if target_type == "project_folder":
                project = self.memory.recall("active_project") or self.memory.recall("last_project")
                if not project:
                    return {"intent": "response", "message": "No hay ningún proyecto activo para abrir su carpeta."}
                projects_cfg = settings.get("projects", {})
                if project in projects_cfg:
                    return {"intent": "step", "step": {"action": "open_folder", "path": projects_cfg[project]}}
                return {"intent": "step", "step": {"action": "open_folder", "query": project}}

            if target_type == "last_file":
                last_file = self.memory.recall("last_file")
                if not last_file:
                    return {"intent": "response", "message": "No recuerdo ningún archivo abierto recientemente."}
                if last_file in settings.get("files", {}):
                    return {"intent": "step", "step": {"action": "open_file", "target": last_file}}
                return {"intent": "step", "step": {"action": "open_file", "query": last_file}}

            if target_type == "last_app_close":
                last_app = self.memory.recall("last_application")
                if not last_app:
                    return {"intent": "response", "message": "No recuerdo ninguna aplicación abierta recientemente."}
                return {"intent": "step", "step": {"action": "close_process", "target": last_app}}

            if target_type == "repeat_last":
                last_steps = self.memory.recall("last_steps")
                if isinstance(last_steps, list) and last_steps:
                    return {"intent": "step", "step": last_steps[0]}
                last_action = self.memory.recall("last_action")
                last_target = self.memory.recall("last_target")
                if not last_action or not last_target:
                    return {"intent": "response", "message": "No hay una acción anterior para repetir."}
                if last_action == "open_project":
                    return {"intent": "step", "step": {"action": "open_project", "query": last_target}}
                return {"intent": "step", "step": {"action": last_action, "target": last_target}}

        return parsed