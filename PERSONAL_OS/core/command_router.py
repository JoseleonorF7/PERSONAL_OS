import json
import re
import time
from pathlib import Path
from core.ai_engine import AIEngine
from core.command_registry import build_default_registry
from core.context_manager import ContextManager
from core.execution_engine import ExecutionEngine
from core.memory_manager import MemoryManager
from core.resource_resolver import ResourceResolver
from voice.voice_listener import CLOSE_VERBS, OPEN_VERBS, SEARCH_VERBS, interpret_instruction, normalize_text
from core.skill_commands import SkillCommandHandler
from tools.web_tools import WebTools

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"

SPLIT_CONNECTOR_RE = re.compile(
    r"\s*(?:,|(?:\s+y\s+(?:despu[eé]s|luego)\s+)|(?:\s+(?:despu[eé]s|luego)\s+)|(?:\s+y\s+))\s*",
    flags=re.IGNORECASE,
)

BLOCKED_PHRASE_WORDS = ("powershell", "cmd ", "formatea", "borra ", "elimina ", "regedit")


def load_json(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


class CommandRouter:
    def __init__(self, confirm_handler=None, output_handler=None):
        self.memory = MemoryManager()
        self.context = ContextManager(self.memory)
        self.ai_engine = AIEngine(self.memory)
        self.access = self.ai_engine.validator.access
        self.resolver = ResourceResolver()
        self.confirm_handler = confirm_handler or self._default_confirm
        self.output_handler = output_handler or (lambda msg: print(msg, flush=True))
        self.skill_handler = SkillCommandHandler(self)


    def _resolve_steps_for_skill(self, actions_text: str, settings: dict, catalog: dict) -> list[dict] | None:
        det_steps = self._try_deterministic_plan(actions_text, settings, catalog)
        if det_steps:
            return det_steps

        parsed = interpret_instruction(actions_text, settings=settings, catalog=catalog)
        if parsed:
            resolved = self.context.resolve(parsed, settings=settings)
            if resolved:
                intent = resolved["intent"]
                if intent == "command":
                    return self._expand_command_to_steps(resolved["command_id"], catalog)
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

        plan_result = self.ai_engine.plan_request(actions_text, settings=settings)
        if plan_result["ok"] and plan_result["steps"]:
            return plan_result["steps"]
        return None

    def _handle_skill_commands(self, phrase: str, settings: dict, catalog: dict) -> bool | None:
        norm = normalize_text(phrase)

        if norm in {"mis habilidades", "habilidades aprendidas", "que sabes hacer", "que has aprendido", "lista habilidades"}:
            skills = self.memory.list_skills()
            if not skills:
                self._emit("Todavía no me has enseñado habilidades nuevas.")
                return True
            lines = ["Habilidades aprendidas:"]
            for s in skills:
                lines.append(f"  - '{s['trigger']}' ({len(s['steps'])} paso(s), usada {s.get('uses', 0)} vez/veces)")
            self._emit("\n".join(lines))
            return True

        m_forget = FORGET_SKILL_RE.match(phrase.strip())
        if m_forget and any(norm.startswith(p) for p in ("olvida ", "borra la habilidad ", "elimina la habilidad ")):
            target = m_forget.group(1).strip()
            if self.memory.delete_skill(target):
                self._emit(f"Habilidad olvidada: '{target}'.")
                return True
            return None

        m_save_last = SAVE_LAST_RE.match(phrase.strip())
        if m_save_last:
            trigger = m_save_last.group(1).strip().strip("\"'")
            last_steps = self.memory.recall("last_steps") or []
            if not last_steps:
                self._emit("No tengo pasos exitosos recientes para guardar.")
                return False
            for s in last_steps:
                ok, reason = self.access.authorize_step(s, settings)
                if not ok:
                    self._emit(f"No puedo guardar esa rutina por seguridad: {reason}")
                    return False
            entry = self.memory.save_skill(trigger, last_steps, source="saved_last")
            self._emit(f"✅ Habilidad guardada: '{entry['trigger']}' ({len(last_steps)} paso(s)).")
            return True

        m_teach = TEACH_WHEN_RE.match(phrase.strip()) or TEACH_SKILL_RE.match(phrase.strip())
        if m_teach:
            trigger = m_teach.group(1).strip().strip("\"'")
            actions_text = m_teach.group(2).strip()
            steps = self._resolve_steps_for_skill(actions_text, settings, catalog)
            if not steps:
                self._emit(f"No pude entender o autorizar los pasos para '{trigger}'.")
                return False
            for s in steps:
                ok, reason = self.access.authorize_step(s, settings)
                if not ok:
                    self._emit(f"Habilidad rechazada por seguridad: {reason}")
                    return False
            entry = self.memory.save_skill(trigger, steps, source="user_taught")
            self._emit(f"✅ Aprendido '{entry['trigger']}' ({len(steps)} paso(s)). Ya puedes usarlo directo.")
            return True

        return None
    
    def _emit(self, msg: str) -> None:
        if msg is not None:
            self.output_handler(str(msg))

    def _default_confirm(self, steps: list[dict]) -> bool:
        desc = ", ".join(
            f"{s.get('action')}({s.get('target') or s.get('query') or ''})"
            for s in steps
        )
        try:
            ans = input(f"[CONFIRMACIÓN] ¿Ejecutar acción sensible [{desc}]? [s/N]: ").strip().lower()
            return ans in {"s", "si", "sí", "y", "yes"}
        except Exception:
            return False

    def _build_runtime(self):
        settings = load_json(CONFIG_DIR / "settings.json")
        catalog = load_json(CONFIG_DIR / "commands.json")
        registry = build_default_registry(settings, memory=self.memory)
        engine = ExecutionEngine(registry, catalog)
        return settings, catalog, engine

    def _expand_command_to_steps(self, command_id: str, catalog: dict) -> list[dict]:
        command = catalog.get("commands", {}).get(command_id)
        if not command:
            raise ValueError(f"Comando no registrado: {command_id}")
        if command.get("action") == "sequence":
            steps = []
            for sub_id in command.get("steps", []):
                steps.extend(self._expand_command_to_steps(sub_id, catalog) if isinstance(sub_id, str) else [sub_id])
            return steps
        return [command]

    def _try_deterministic_plan(self, phrase: str, settings: dict, catalog: dict) -> list[dict] | None:
        norm_full = normalize_text(phrase)
        if not norm_full:
            return None

        for ws_key in settings.get("workspaces", {}):
            ws_norm = normalize_text(ws_key)
            if norm_full == ws_norm or norm_full.endswith(f" {ws_norm}"):
                if any(w in norm_full.split() for w in ("prepara", "abre", "inicia", "activa", "entorno", "modo")):
                    return self.resolver.resolve_open_target(ws_key, settings)

        raw_parts = [p.strip() for p in SPLIT_CONNECTOR_RE.split(phrase) if p.strip()]
        parts = [normalize_text(p) for p in raw_parts if normalize_text(p)]
        if len(parts) <= 1:
            return None

        first_words = parts[0].split()
        inherited_verb = first_words[0] if first_words and first_words[0] in (OPEN_VERBS | CLOSE_VERBS | SEARCH_VERBS) else ""

        steps: list[dict] = []
        for idx, part in enumerate(parts):
            parsed = interpret_instruction(part, settings=settings, catalog=catalog)
            if (not parsed or parsed.get("intent") in {"open_any", "search"}) and idx > 0 and inherited_verb:
                part_first = part.split()[0]
                if part_first not in (OPEN_VERBS | CLOSE_VERBS | SEARCH_VERBS):
                    parsed = interpret_instruction(f"{inherited_verb} {part}", settings=settings, catalog=catalog)

            if not parsed or parsed.get("intent") not in {"command", "step", "preference"}:
                return None

            resolved = self.context.resolve(parsed, settings=settings)
            if not resolved:
                return None
            if resolved["intent"] == "command":
                steps.extend(self._expand_command_to_steps(resolved["command_id"], catalog))
            elif resolved["intent"] == "step":
                steps.append(resolved["step"])
            else:
                return None

        return steps

    def _validate_and_execute_plan(
        self,
        steps: list[dict],
        raw_phrase: str,
        settings: dict,
        engine: ExecutionEngine,
        goal: str = "",
        ai_metrics: dict | None = None,
        trace_out: list[dict] | None = None,
    ) -> bool:
        for idx, step in enumerate(steps, 1):
            if step.get("action") == "run_tool":
                continue
            ok, reason = self.access.authorize_step(step, settings)
            if not ok:
                msg = f"Paso {idx} rechazado por seguridad: {reason}"
                self.memory.record_execution(raw_phrase, step.get("action", "unknown"), "", False, msg)
                self._emit(msg)
                return False

        sensitive = [s for s in steps if self.access.requires_confirmation(s)]
        if sensitive and not self.confirm_handler(sensitive):
            msg = "Ejecución cancelada por el usuario (acción sensible)."
            self.memory.record_execution(raw_phrase, "confirm_cancel", "", False, msg)
            self._emit(msg)
            return False

        t_tools_0 = time.perf_counter()
        done: list[str] = []
        failed: list[str] = []

        for step in steps:
            action = step.get("action", "unknown")
            target = str(step.get("target") or step.get("query") or step.get("path") or "")
            try:
                if action == "open_web" and not step.get("profile"):
                    found_site = WebTools(settings).find_site(step.get("site", ""))
                    site_def_prof = found_site[1].get("default_profile") if found_site else ""
                    if not site_def_prof and self.memory.recall("last_profile"):
                        step = {**step, "profile": self.memory.recall("last_profile")}
                result = engine.execute_step(step)
                self.memory.record_execution(raw_phrase, action, target, True, result)
                
                done.append(result)
                if action == "open_browser" and step.get("profile"):
                 self.memory.remember("last_profile", step["profile"])
                elif action == "open_web":
                 if step.get("site"):
                     self.memory.remember("last_site", step["site"])
                 if step.get("profile"):
                     self.memory.remember("last_profile", step["profile"])
                if trace_out is not None:
                    trace_out.append({"step": f"{action}({target})", "ok": True, "result": str(result)[:550]})
                self._emit(result)
            except Exception as error:
                err_msg = str(error)
                self.memory.record_execution(raw_phrase, action, target, False, err_msg)
                failed.append(f"{action}({target}): {err_msg}")
                if trace_out is not None:
                    trace_out.append({"step": f"{action}({target})", "ok": False, "result": err_msg[:260]})
                self._emit(f"Error: {err_msg}")

        tools_s = round(time.perf_counter() - t_tools_0, 2)
        if ai_metrics is not None or len(steps) > 1:
            metrics_txt = (
                f" | IA: {ai_metrics.get('wall_s')}s (load={ai_metrics.get('load_s')}s, "
                f"prompt={ai_metrics.get('prompt_eval_s')}s, eval={ai_metrics.get('eval_s')}s)"
                if ai_metrics else ""
            )
            self._emit(f"[RESUMEN] {goal or raw_phrase} -> OK={len(done)}, Error={len(failed)} | Herramientas: {tools_s}s{metrics_txt}")
        if not failed and steps:
          self.memory.remember("last_steps", steps)
        return len(failed) == 0

    def run_command_id(self, command_id: str, raw_input: str | None = None) -> str:
        try:
            settings, catalog, engine = self._build_runtime()
            steps = self._expand_command_to_steps(command_id, catalog)
            ok = self._validate_and_execute_plan(steps, raw_input or command_id, settings, engine)
            return "OK" if ok else "Error"
        except Exception as error:
            msg = f"Error: {error}"
            self.memory.record_execution(raw_input or command_id, "unknown", command_id, False, str(error))
            self._emit(msg)
            return msg

    def _run_with_ai(self, phrase: str, settings: dict, engine: ExecutionEngine) -> bool:
        observations: list[dict] = []
        executed_ok_keys: set[str] = set()
        last_ok = False

        for round_idx in range(1, 4):
            self._emit(f"[AI] Consultando planificador local (ronda {round_idx}/3)...")
            try:
                plan_result = self.ai_engine.plan_request(
                    phrase,
                    settings=settings,
                    observations=observations or None,
                )
            except Exception as error:
                msg = f"Error en motor de IA: {error}"
                self.memory.record_execution(phrase, "ai_plan", "", False, msg)
                self._emit(msg)
                return False

            if not plan_result["ok"]:
                self.memory.record_execution(phrase, "ai_plan", "", False, plan_result["message"])
                self._emit(plan_result["message"])
                return False

            steps = [
                s for s in plan_result["steps"]
                if f"{s.get('action')}({s.get('target') or s.get('query') or s.get('path') or ''})" not in executed_ok_keys
            ]
            if not steps:
                self._emit(plan_result["message"])
                return True

            round_trace: list[dict] = []
            last_ok = self._validate_and_execute_plan(
                steps=steps,
                raw_phrase=phrase,
                settings=settings,
                engine=engine,
                goal=plan_result.get("goal", ""),
                ai_metrics=plan_result.get("metrics"),
                trace_out=round_trace,
            )
            observations.extend(round_trace)
            for item in round_trace:
                if item["ok"]:
                    executed_ok_keys.add(item["step"])

            exploratory = any(s.get("action") in {"find_file", "search_content"} for s in steps)
            if last_ok and (plan_result.get("done", True) or not exploratory):
             return True
            if not round_trace:
                return False

        return last_ok

    def run_phrase(self, phrase: str) -> bool:
        phrase = phrase.strip()
        if len(phrase) >= 2 and phrase[0] == phrase[-1] and phrase[0] in {'"', "'"}:
            phrase = phrase[1:-1].strip()

        settings, catalog, engine = self._build_runtime()
        parsed_preview = interpret_instruction(phrase, settings=settings, catalog=catalog)
        is_web_query = bool(
            parsed_preview
            and (
                (parsed_preview.get("intent") == "step" and parsed_preview.get("step", {}).get("action") == "open_web")
                or (parsed_preview.get("intent") == "context" and parsed_preview.get("target_type") == "ask_last_site")
            )
        )

        lower_norm = f" {normalize_text(phrase)} "
        if not is_web_query and any(w in lower_norm for w in BLOCKED_PHRASE_WORDS):
            msg = "Bloqueado por seguridad: no está permitido ejecutar comandos del sistema ni borrar archivos."
            self.memory.record_execution(phrase, "security_block", "", False, msg)
            self._emit(msg)
            return False

        skill_cmd = self.skill_handler.handle(phrase, settings, catalog)
        if skill_cmd is not None:
            return skill_cmd

        learned = self.memory.find_skill(phrase)
        if learned:
            self._emit(f"[SKILL] Ejecutando '{learned['trigger']}'...")
            ok = self._validate_and_execute_plan(learned["steps"], phrase, settings, engine)
            if ok:
                self.memory.mark_skill_used(learned["key"])
            return ok

        det_steps = self._try_deterministic_plan(phrase, settings, catalog)
        if det_steps:
            return self._validate_and_execute_plan(det_steps, phrase, settings, engine)

        parsed = interpret_instruction(phrase, settings=settings, catalog=catalog)
        if not parsed:
            return self._run_with_ai(phrase, settings=settings, engine=engine)

        resolved = self.context.resolve(parsed, settings=settings)
        if not resolved:
            return self._run_with_ai(phrase, settings=settings, engine=engine)

        intent = resolved["intent"]
        if intent == "response":
            self._emit(resolved["message"])
            return True

        if intent == "command":
            steps = self._expand_command_to_steps(resolved["command_id"], catalog)
            return self._validate_and_execute_plan(steps, phrase, settings, engine)

        if intent == "step":
            return self._validate_and_execute_plan([resolved["step"]], phrase, settings, engine)

        if intent == "search":
            if resolved["item_type"] == "folder":
                if resolved["open_best"]:
                    from tools.folders import FolderTool
                    matches = FolderTool(settings).finder.find(query=resolved["query"], item_type="folder", limit=1)
                    if not matches:
                        self._emit(f"No se encontró la carpeta: {resolved['query']}")
                        return False
                    step = {"action": "open_folder", "path": matches[0]["path"]}
                else:
                    step = {"action": "open_folder", "query": resolved["query"]}
            elif resolved["open_best"]:
                from tools.files import FileTool
                matches = FileTool(settings).find_files(
                    query=resolved["query"],
                    extension=resolved.get("extension"),
                    limit=1,
                )
                if not matches:
                    self._emit(f"No se encontró el archivo: {resolved['query']}")
                    return False
                step = {"action": "open_file", "path": matches[0]["path"]}
            else:
                step = {"action": "find_file", "query": resolved["query"], "extension": resolved.get("extension")}
            return self._validate_and_execute_plan([step], phrase, settings, engine)

        if intent == "open_any":
            query = resolved["query"]
            from tools.files import FileTool
            from tools.folders import FolderTool

            file_matches = FileTool(settings).find_files(query=query, limit=1)
            if file_matches:
                return self._validate_and_execute_plan(
                    [{"action": "open_file", "path": file_matches[0]["path"]}],
                    phrase,
                    settings,
                    engine,
                )
            folder_matches = FolderTool(settings).finder.find(query=query, item_type="folder", limit=1)
            if folder_matches:
                return self._validate_and_execute_plan(
                    [{"action": "open_folder", "path": folder_matches[0]["path"]}],
                    phrase,
                    settings,
                    engine,
                )
            return self._run_with_ai(phrase, settings=settings, engine=engine)

        return self._run_with_ai(phrase, settings=settings, engine=engine)
    
    def run_step(self, step: dict, raw_input: str = "") -> bool:
        settings, _, engine = self._build_runtime()
        label = raw_input or f"{step.get('action')}({step.get('path') or step.get('target') or ''})"
        return self._validate_and_execute_plan([step], label, settings, engine)