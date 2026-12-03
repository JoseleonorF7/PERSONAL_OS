import re
from voice.voice_listener import interpret_instruction, normalize_text

TEACH_SKILL_RE = re.compile(
    r"^(?:aprende(?:\s+que)?|ense[nñ]a(?:\s+que)?|recuerda(?:\s+que)?)\s+(.+?)\s+(?:es|significa|haz)\s+(.+)$",
    flags=re.IGNORECASE,
)
TEACH_WHEN_RE = re.compile(
    r"^(?:aprende|ense[nñ]a|recuerda)?[:\s]*cuando\s+(?:diga|te\s+diga)\s+(.+?)\s+(?:haz|ejecuta|abre)\s+(.+)$",
    flags=re.IGNORECASE,
)
SAVE_LAST_RE = re.compile(
    r"^(?:guarda|recuerda)\s+(?:eso|lo\s+[uú]ltimo|esto)\s+como\s+(.+)$",
    flags=re.IGNORECASE,
)
FORGET_SKILL_RE = re.compile(
    r"^(?:olvida|borra|elimina)\s+(?:la\s+habilidad\s+|el\s+comando\s+|la\s+rutina\s+)?(.+)$",
    flags=re.IGNORECASE,
)


class SkillCommandHandler:
    def __init__(self, router):
        self.router = router

    def resolve_steps(self, actions_text: str, settings: dict, catalog: dict) -> list[dict] | None:
        det_steps = self.router._try_deterministic_plan(actions_text, settings, catalog)
        if det_steps:
            return det_steps

        parsed = interpret_instruction(actions_text, settings=settings, catalog=catalog)
        if parsed:
            resolved = self.router.context.resolve(parsed, settings=settings)
            if resolved:
                intent = resolved["intent"]
                if intent == "command":
                    return self.router._expand_command_to_steps(resolved["command_id"], catalog)
                if intent == "step":
                    return [resolved["step"]]
                if intent == "search" and resolved.get("open_best"):
                    if resolved["item_type"] == "folder":
                        from tools.folders import FolderTool
                        m = FolderTool(settings).finder.find(query=resolved["query"], item_type="folder", limit=1)
                        if m:
                            return [{"action": "open_folder", "path": m[0]["path"]}]
                    else:
                        from tools.files import FileTool
                        m = FileTool(settings).find_files(query=resolved["query"], extension=resolved.get("extension"), limit=1)
                        if m:
                            return [{"action": "open_file", "path": m[0]["path"]}]
                if intent == "open_any":
                    from tools.files import FileTool
                    from tools.folders import FolderTool
                    fm = FileTool(settings).find_files(query=resolved["query"], limit=1)
                    if fm:
                        return [{"action": "open_file", "path": fm[0]["path"]}]
                    dm = FolderTool(settings).finder.find(query=resolved["query"], item_type="folder", limit=1)
                    if dm:
                        return [{"action": "open_folder", "path": dm[0]["path"]}]

        plan_result = self.router.ai_engine.plan_request(actions_text, settings=settings)
        if plan_result["ok"] and plan_result["steps"]:
            return plan_result["steps"]
        return None

    def handle(self, phrase: str, settings: dict, catalog: dict) -> bool | None:
        norm = normalize_text(phrase)
        mem = self.router.memory

        if norm in {"mis habilidades", "habilidades aprendidas", "que sabes hacer", "que has aprendido", "lista habilidades"}:
            skills = mem.list_skills()
            if not skills:
                self.router._emit("Todavía no me has enseñado habilidades nuevas.")
                return True
            lines = ["Habilidades aprendidas:"]
            for s in skills:
                lines.append(f"  - '{s['trigger']}' ({len(s['steps'])} paso(s), usada {s.get('uses', 0)} vez/veces)")
            self.router._emit("\n".join(lines))
            return True

        m_forget = FORGET_SKILL_RE.match(phrase.strip())
        if m_forget and any(norm.startswith(p) for p in ("olvida ", "borra la habilidad ", "elimina la habilidad ")):
            target = m_forget.group(1).strip()
            if mem.delete_skill(target):
                self.router._emit(f"Habilidad olvidada: '{target}'.")
                return True
            return None

        m_save_last = SAVE_LAST_RE.match(phrase.strip())
        if m_save_last:
            trigger = m_save_last.group(1).strip().strip("\"'")
            last_steps = mem.recall("last_steps") or []
            if not last_steps:
                self.router._emit("No tengo pasos exitosos recientes para guardar.")
                return False
            for s in last_steps:
                ok, reason = self.router.access.authorize_step(s, settings)
                if not ok:
                    self.router._emit(f"No puedo guardar esa rutina por seguridad: {reason}")
                    return False
            entry = mem.save_skill(trigger, last_steps, source="saved_last")
            self.router._emit(f"✅ Habilidad guardada: '{entry['trigger']}' ({len(last_steps)} paso(s)).")
            return True

        m_teach = TEACH_WHEN_RE.match(phrase.strip()) or TEACH_SKILL_RE.match(phrase.strip())
        if m_teach:
            trigger = m_teach.group(1).strip().strip("\"'")
            actions_text = m_teach.group(2).strip()
            steps = self.resolve_steps(actions_text, settings, catalog)
            if not steps:
                self.router._emit(f"No pude entender o autorizar los pasos para '{trigger}'.")
                return False
            for s in steps:
                ok, reason = self.router.access.authorize_step(s, settings)
                if not ok:
                    self.router._emit(f"Habilidad rechazada por seguridad: {reason}")
                    return False
            entry = mem.save_skill(trigger, steps, source="user_taught")
            self.router._emit(f"✅ Aprendido '{entry['trigger']}' ({len(steps)} paso(s)). Ya puedes usarlo directo.")
            return True

        return None