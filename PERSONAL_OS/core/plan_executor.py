import re
import time
from pathlib import Path

from core.execution_engine import ExecutionEngine
from shared.json_utils import atomic_write_json, load_json
from voice.voice_listener import normalize_text


def validate_and_execute_plan(
    steps: list[dict],
    raw_phrase: str,
    settings: dict,
    engine: ExecutionEngine,
    access,
    memory,
    confirm_handler,
    emit,
    emit_chat,
    improver=None,
    goal: str = "",
    ai_metrics: dict | None = None,
    trace_out: list[dict] | None = None,
) -> bool:
    for idx, step in enumerate(steps, 1):
        if step.get("action") == "run_tool":
            continue
        ok, reason = access.authorize_step(step, settings)
        if not ok:
            msg = f"Paso {idx} rechazado por seguridad: {reason}"
            memory.record_execution(raw_phrase, step.get("action", "unknown"), "", False, msg)
            emit(msg)
            return False

    sensitive = [s for s in steps if access.requires_confirmation(s)]
    if sensitive and not confirm_handler(sensitive):
        msg = "Ejecución cancelada por el usuario (acción sensible)."
        memory.record_execution(raw_phrase, "confirm_cancel", "", False, msg)
        emit(msg)
        return False

    t_tools_0 = time.perf_counter()
    done: list[str] = []
    failed: list[str] = []

    for step in steps:
        action = step.get("action", "unknown")
        target = str(
            step.get("target")
            or step.get("site")
            or step.get("query")
            or step.get("prompt")
            or step.get("path")
            or step.get("url")
            or ""
        )
        try:
            step_res = engine.execute_step_structured(step)
            result = step_res.message
            memory.record_execution(raw_phrase, action, target, True, result)

            if isinstance(step_res.data, dict) and step_res.data.get("chat_reply"):
                emit_chat("Asistente", step_res.data["chat_reply"])

            done.append(result)
            if action == "open_browser" and step.get("profile"):
                memory.remember("last_profile", step["profile"])
            elif action == "open_web":
                if step.get("site"):
                    memory.remember("last_site", step["site"])
                if step.get("profile"):
                    memory.remember("last_profile", step["profile"])
                else:
                    memory.forget("last_profile")
            elif action == "web_act" and step.get("profile"):
                memory.remember("last_profile", step["profile"])

            if trace_out is not None:
                trace_out.append({"step": f"{action}({target})", "ok": True, "result": str(result)[:550]})
            emit(result)
        except Exception as error:
            err_msg = str(error)
            memory.record_execution(raw_phrase, action, target, False, err_msg)
            failed.append(f"{action}({target}): {err_msg}")
            if trace_out is not None:
                trace_out.append({"step": f"{action}({target})", "ok": False, "result": err_msg[:260]})
            emit(f"Error: {err_msg}")

    tools_s = round(time.perf_counter() - t_tools_0, 2)

    if ai_metrics is not None or len(steps) > 1 or tools_s >= 1.5:
        metrics_txt = (
            f" | IA: {ai_metrics.get('wall_s')}s "
            f"(load={ai_metrics.get('load_s')}s, "
            f"prompt={ai_metrics.get('prompt_eval_s')}s, "
            f"eval={ai_metrics.get('eval_s')}s)"
            if ai_metrics else ""
        )

        emit(
            f"[RESUMEN] {goal or raw_phrase} -> "
            f"OK={len(done)}, Error={len(failed)} | "
            f"Herramientas: {tools_s}s{metrics_txt}"
        )
    if not failed and steps:
        memory.remember("last_steps", steps)

    try:
        if improver is not None:
            improver.observe_execution(
                raw_phrase,
                ok=len(failed) == 0,
            )
    except Exception:
        pass

    return len(failed) == 0


def resolve_pending_offer(phrase: str, memory) -> tuple[bool, list[dict] | None, str | None]:
    """
    Resuelve una oferta de código pendiente en memoria.
    Devuelve (handled, steps_to_execute, direct_message).
    """
    pending_offer = memory.recall("pending_offer")
    if not pending_offer or pending_offer.get("kind") != "code_actions":
        return False, None, None

    norm_offer = normalize_text(phrase)
    if norm_offer in {"ambos", "los dos", "haz ambos", "guardalo y ejecutalo", "guarda y ejecuta", "si", "dale", "hazlo"}:
        memory.forget("pending_offer")
        return True, [{"action": "save_code"}, {"action": "run_workspace_script"}], None

    if norm_offer in {"guardalo", "guarda", "solo guardalo", "guardalo en visual studio code", "guardalo en vscode"}:
        memory.forget("pending_offer")
        return True, [{"action": "save_code"}], None

    if norm_offer in {"ejecutalo", "correlo", "pruebalo", "solo ejecutalo", "ejecuta"}:
        memory.forget("pending_offer")
        steps_offer = (
            [{"action": "run_workspace_script"}]
            if pending_offer.get("saved")
            else [{"action": "save_code"}, {"action": "run_workspace_script"}]
        )
        return True, steps_offer, None

    if norm_offer in {"no", "ninguno", "dejalo", "nada", "omitir"}:
        memory.forget("pending_offer")
        return True, None, "Entendido, lo dejo solo en memoria."

    memory.forget("pending_offer")
    return False, None, None


def is_explicit_action(phrase: str, parsed_preview: dict | None) -> bool:
    return bool(
        parsed_preview
        and (
            parsed_preview.get("intent") in {"command", "memory_query", "preference"}
            or (
                parsed_preview.get("intent") == "step"
                and (
                    parsed_preview.get("step", {}).get("action") != "open_web"
                    or bool(re.search(r"\b(google|chatgpt|gemini|claude|grok|youtube|perplexity|github)\b", normalize_text(phrase)))
                    or bool(parsed_preview.get("step", {}).get("url"))
                )
            )
            or (
                parsed_preview.get("intent") == "context"
                and parsed_preview.get("target_type") != "ask_last_site"
            )
        )
    )


def is_web_query(parsed_preview: dict | None) -> bool:
    return bool(
        parsed_preview
        and (
            (parsed_preview.get("intent") == "step" and parsed_preview.get("step", {}).get("action") == "open_web")
            or (parsed_preview.get("intent") == "context" and parsed_preview.get("target_type") == "ask_last_site")
        )
    )
PC_ACTION_VERBS = {
    "abre", "abreme", "abrir", "cierra", "cierrame", "cerrar",
    "ejecuta", "corre", "lanza", "pon", "ponme", "busca", "buscame",
    "encuentra", "localiza", "guarda", "pasa", "manda", "entra",
    "navega", "reindexa", "actualiza", "apaga", "mata", "termina",
    "muestra", "muestrame",
}

PC_ACTION_TARGETS = {
    "archivo", "archivos", "carpeta", "carpetas", "folder", "directorio",
    "documento", "documentos", "fichero", "pdf", "docx", "txt", "script",
    "programa", "aplicacion", "aplicaciones", "app", "apps", "juego", "juegos",
    "proyecto", "boveda", "editor", "navegador", "chrome", "vscode",
    "visual studio", "obsidian", "pestana", "ventana", "perfil", "procesos",
    "indice", "escritorio", "descargas", "fotos", "imagenes", "videos",
    "musica", "notas", "certificado", "horario", "web", "internet",
    "pagina", "sitio", "google", "chatgpt", "gemini", "claude", "grok",
    "perplexity", "youtube", "github",
}


def has_pc_action_intent(phrase: str) -> bool:
    norm = normalize_text(phrase)
    if not norm:
        return False
    if re.search(r"[a-zA-Z]:[/\\]", phrase) or re.search(r"\b[a-z0-9-]+\.[a-z]{2,}\b", phrase.lower()):
        return True
    words = set(norm.split())
    has_verb = bool(words & PC_ACTION_VERBS)
    has_target = bool(words & PC_ACTION_TARGETS) or any(t in norm for t in ("visual studio", "after university", "personal os"))
    return has_verb and has_target


def record_unknown_phrase(phrase: str, config_dir: Path) -> None:
    unknown_file = config_dir / "unknown_phrases.json"
    try:
        phrases_data = load_json(unknown_file, {"unknown_phrases": []})
        phrases_data.setdefault("unknown_phrases", [])
        if not any(p.get("phrase") == phrase for p in phrases_data["unknown_phrases"]):
            phrases_data["unknown_phrases"].append({
                "phrase": phrase,
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            })
            atomic_write_json(unknown_file, phrases_data, indent=2, ensure_ascii=False)
    except Exception:
        pass


def run_with_ai(
    phrase: str,
    settings: dict,
    engine: ExecutionEngine,
    ai_engine,
    memory,
    emit,
    validate_plan_fn,
) -> bool:
    observations: list[dict] = []
    executed_ok_keys: set[str] = set()
    last_ok = False

    for round_idx in range(1, 4):
        emit(f"[AI] Consultando planificador local (ronda {round_idx}/3)...")
        try:
            plan_result = ai_engine.plan_request(
                phrase,
                settings=settings,
                observations=observations or None,
            )
        except Exception as error:
            msg = f"Error en motor de IA: {error}"
            memory.record_execution(phrase, "ai_plan", "", False, msg)
            emit(msg)
            return False

        if not plan_result["ok"]:
            memory.record_execution(phrase, "ai_plan", "", False, plan_result["message"])
            emit(plan_result["message"])
            return False

        steps = [
            s for s in plan_result["steps"]
            if f"{s.get('action')}({s.get('target') or s.get('site') or s.get('query') or s.get('prompt') or s.get('path') or ''})"
            not in executed_ok_keys
        ]
        if not steps:
            emit(plan_result["message"])
            return True

        round_trace: list[dict] = []
        last_ok = validate_plan_fn(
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


def execute_resolved_intent(
    resolved: dict,
    phrase: str,
    settings: dict,
    catalog: dict,
    engine: ExecutionEngine,
    emit,
    validate_plan_fn,
    expand_command_fn,
    on_unknown_fn,
) -> bool:
    intent = resolved["intent"]
    if intent == "response":
        emit(resolved["message"])
        return True

    if intent == "command":
        steps = expand_command_fn(resolved["command_id"], catalog)
        return validate_plan_fn(steps, phrase, settings, engine)

    if intent == "step":
        return validate_plan_fn([resolved["step"]], phrase, settings, engine)

    if intent == "search":
        if resolved["item_type"] == "folder":
            if resolved["open_best"]:
                from tools.folders import FolderTool
                matches = FolderTool(settings).finder.find(query=resolved["query"], item_type="folder", limit=1)
                if not matches:
                    emit(f"No se encontró la carpeta: {resolved['query']}")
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
                emit(f"No se encontró el archivo: {resolved['query']}")
                return False
            step = {"action": "open_file", "path": matches[0]["path"]}
        else:
            step = {"action": "find_file", "query": resolved["query"], "extension": resolved.get("extension")}
        return validate_plan_fn([step], phrase, settings, engine)

    if intent == "open_any":
        query = resolved["query"]
        from tools.files import FileTool
        from tools.folders import FolderTool

        file_matches = FileTool(settings).find_files(query=query, limit=1)
        if file_matches:
            return validate_plan_fn(
                [{"action": "open_file", "path": file_matches[0]["path"]}],
                phrase,
                settings,
                engine,
            )
        folder_matches = FolderTool(settings).finder.find(query=query, item_type="folder", limit=1)
        if folder_matches:
            return validate_plan_fn(
                [{"action": "open_folder", "path": folder_matches[0]["path"]}],
                phrase,
                settings,
                engine,
            )
        return on_unknown_fn()

    return on_unknown_fn()