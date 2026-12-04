import time
from voice.voice_listener import normalize_text
from core.execution_engine import ExecutionEngine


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

    # Si dio otra orden distinta, limpiar oferta pendiente y seguir normal
    memory.forget("pending_offer")
    return False, None, None