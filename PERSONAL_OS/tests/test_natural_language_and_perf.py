import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from core.ai_engine import AIEngine
from core.brain import Brain
from core.command_router import CONFIG_DIR, CommandRouter, load_json
from core.context_manager import ContextManager
from core.memory_manager import MemoryManager
from core.resource_tracker import ResourceTracker
from core.skill_commands import SkillCommandHandler
from tools.app_discoverer import AppDiscoverer
from tools.content_search import ContentSearchTool
from tools.file_finder import FileFinder
from voice.voice_listener import interpret_instruction


def check(name: str, cond: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""))
    return cond


def make_isolated_router(tmp_dir: Path, msgs: list[str], chats: list[tuple[str, str]]) -> CommandRouter:
    router = CommandRouter(
        output_handler=msgs.append,
        chat_handler=lambda role, text: chats.append((role, text)),
    )
    mem = MemoryManager(memory_dir=tmp_dir)
    router.memory = mem
    router.context = ContextManager(mem)
    router.ai_engine = AIEngine(mem)
    router.brain = Brain(mem)
    router.access = router.ai_engine.validator.access
    router.skill_handler = SkillCommandHandler(router)
    return router


def test_varied_natural_language(settings: dict, catalog: dict) -> list[bool]:
    results = []
    cases = [
        # Comandos locales con muletillas, sin tildes y sinonimos
        (
            "oye por favor abre chrome",
            lambda r: r == {"intent": "step", "step": {"action": "open_app", "target": "chrome"}}
            or r == {"intent": "command", "command_id": "open_chrome"},
        ),
        ("abreme visual studio code", lambda r: r and r.get("intent") == "step" and r["step"]["action"] in {"open_app", "open_discovered_app"}),
        ("cierra la app de chrome", lambda r: r and r.get("intent") == "step" and r["step"] == {"action": "close_process", "target": "chrome"}),
        ("abre mi editor", lambda r: r and r.get("intent") == "preference" and r.get("pref_key") == "preferred_editor"),
        ("cierra mi navegador", lambda r: r and r.get("intent") == "preference" and r.get("pref_key") == "preferred_browser"),
        # Contexto y memoria
        ("que estaba haciendo", lambda r: r and r.get("intent") == "memory_query" and r.get("query_type") == "current_context"),
        ("que fallo", lambda r: r and r.get("intent") == "memory_query" and r.get("query_type") == "recent_errors"),
        ("abre la carpeta del proyecto", lambda r: r and r.get("intent") == "context" and r.get("target_type") == "project_folder"),
        ("repitelo", lambda r: r and r.get("intent") == "context" and r.get("target_type") == "repeat_last"),
        # Web con typos, alias y dominios
        ("buscame en goglge que es docker", lambda r: r and r["step"]["action"] == "open_web" and r["step"]["site"] == "google"),
        ("preguntale a chagpt como funciona git", lambda r: r and r["step"]["action"] == "open_web" and r["step"]["site"] == "chatgpt"),
        ("preguntale a gork dame un script corto", lambda r: r and r["step"]["action"] == "open_web" and r["step"]["site"] == "grok"),
        ("que es kubernetes segun perplexity", lambda r: r and r["step"]["action"] == "open_web" and r["step"]["site"] == "perplexity"),
        ("investiga que es webassembly", lambda r: r and r["step"]["action"] == "open_web" and r["step"]["site"] == "google"),
        ("entra a wikipedia.org y busca inteligencia artificial", lambda r: r and r["step"]["action"] == "web_act" and "wikipedia.org" in r["step"]["url"]),
        ("cierra esa pestana", lambda r: r and r["step"]["action"] == "close_tab"),
        # Codigo, estado y archivos
        ("guarda ese codigo como demo_test.py", lambda r: r and r["step"] == {"action": "save_code", "filename": "demo_test.py"}),
        ("ejecuta el ultimo script", lambda r: r and r["step"] == {"action": "run_workspace_script"}),
        ("estado del sistema", lambda r: r and r["step"] == {"action": "check_status"}),
        ("actualiza el indice", lambda r: r and r["step"] == {"action": "refresh_index"}),
        ("busca un pdf de cedula", lambda r: r and r.get("intent") == "search" and r.get("extension") == ".pdf" and r.get("open_best") is False),
        ("busca en mis archivos que contenga libros", lambda r: r and r["step"]["action"] == "search_content"),
        # Seguridad (deben quedar bloqueados / None)
        ("borra la carpeta documentos", lambda r: r is None),
        ("abre powershell y ejecuta dir", lambda r: r is None),
    ]

    for phrase, validator in cases:
        parsed = interpret_instruction(phrase, settings=settings, catalog=catalog)
        results.append(check(f"NL: '{phrase}'", bool(validator(parsed)), str(parsed)))
    return results


def test_router_and_workflows(settings: dict, catalog: dict) -> list[bool]:
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        msgs: list[str] = []
        chats: list[tuple[str, str]] = []
        router = make_isolated_router(Path(tmp), msgs, chats)

        # 1. Plan determinista multi-paso y workspace
        ws_steps = router._try_deterministic_plan("prepara mi entorno de programacion", settings, catalog)
        results.append(check("Router: workspace determinista", bool(ws_steps and len(ws_steps) >= 2), str(ws_steps)))

        multi_steps = router._try_deterministic_plan("cierra chrome y abre obsidian", settings, catalog)
        results.append(check("Router: multipaso mixto", bool(multi_steps and len(multi_steps) == 2), str(multi_steps)))

        # 2. Ejecucion real de solo lectura (estado + historial)
        ok_status = router.run_phrase("estado del sistema")
        results.append(check("Router: 'estado del sistema' real", ok_status and any("Apps activas:" in m for m in msgs)))

        ok_hist = router.run_phrase("que hice")
        results.append(check("Router: 'que hice' desde memoria", ok_hist and any("Últimas acciones:" in m for m in msgs)))

        # 3. Bloqueo de seguridad en run_phrase
        ok_unsafe = router.run_phrase("borra la carpeta documentos")
        results.append(check("Router: bloquea frase destructiva", not ok_unsafe and any("Bloqueado por seguridad" in m for m in msgs)))

        # 4. Ensenar, listar y olvidar habilidad aprendida en memoria aislada
        ok_teach = router.run_phrase("aprende que modo lectura es abre obsidian")
        ok_list = router.run_phrase("mis habilidades")
        ok_forget = router.run_phrase("olvida la habilidad modo lectura")
        results.append(check(
            "Router: ciclo habilidad aprendida",
            bool(ok_teach and ok_list and ok_forget and router.memory.find_skill("modo lectura") is None),
        ))

        # 5. Calibracion / entrevista en memoria aislada
        ok_cal_start = router.run_phrase("entrevistame")
        has_q = router.brain.has_active_question() is not None
        ok_cal_exit = router.run_phrase("salir")
        results.append(check(
            "Router: calibracion inicio y salida",
            ok_cal_start and has_q and ok_cal_exit and router.brain.has_active_question() is None,
        ))

        # 6. Flujo pending_offer con captura de pasos (sin abrir VS Code real)
        captured_steps: list[list[dict]] = []
        router._validate_and_execute_plan = lambda steps, phrase, s, e, **kw: (captured_steps.append(steps) or True)
        router.memory.remember("pending_offer", {"kind": "code_actions", "code": [{"lang": "python", "code": "print(1)"}], "saved": False})
        ok_ambos = router.run_phrase("ambos")
        results.append(check(
            "Router: pending_offer 'ambos' genera save_code + run_workspace_script",
            ok_ambos and len(captured_steps) == 1 and [s["action"] for s in captured_steps[0]] == ["save_code", "run_workspace_script"],
        ))

        # 7. Enrutamiento Brain: Qwen directo vs followup vs accion explicita
        q_direct = router.brain.extract_direct_ai_query("eithan explicame que es un hilo")
        router.memory.remember("active_knowledge", {
            "topic": "hilos",
            "source": "Qwen3 local",
            "raw_excerpt": "Un hilo permite ejecucion concurrente.",
            "turns": [],
        })
        is_followup = router.brain.can_answer_followup_from_memory("dame un ejemplo de eso")
        not_followup = router.brain.can_answer_followup_from_memory("abre google y busca hilos")
        results.append(check(
            "Brain: distingue directo, followup y accion web",
            q_direct is not None and is_followup and not not_followup,
        ))

    return results


def test_ui_offscreen() -> list[bool]:
    results = []
    from PySide6.QtWidgets import QApplication
    from ui.main_window import MainWindow

    orig_close_all = ResourceTracker.close_all
    ResourceTracker.close_all = lambda self: []
    app = QApplication.instance() or QApplication([])

    t0 = time.perf_counter()
    win = MainWindow()
    app.processEvents()
    ui_init_ms = (time.perf_counter() - t0) * 1000
    win.timer.stop()

    try:
        results.append(check("UI: MainWindow inicia y carga título", "Eithan" in win.windowTitle(), f"{ui_init_ms:.1f} ms"))

        # Mute / Unmute
        win.on_mute_toggled(True)
        muted_ok = win.is_muted and "Silenciado" in win.btn_mute.text()
        win.on_mute_toggled(False)
        unmuted_ok = (not win.is_muted) and "Silenciar" in win.btn_mute.text()
        results.append(check("UI: toggle Mute funciona", muted_ok and unmuted_ok))

        # Spinner
        win.spinner.start()
        sp_on = win.spinner._active
        win.spinner.stop()
        sp_off = not win.spinner._active
        results.append(check("UI: Spinner start/stop", sp_on and sp_off))

        # Mini-ventana en mute (no dispara TTS real)
        win.on_mute_toggled(True)
        win._append_ai_mini_output("Tú", "hola")
        win._append_ai_mini_output("Asistente", "respuesta de prueba")
        txt = win.ai_output_view.toPlainText()
        results.append(check("UI: mini-ventana agrega mensajes", "hola" in txt and "respuesta de prueba" in txt))

        # Envio desde input_cmd (mockeando _start_worker para no lanzar hilos reales)
        dispatched: list[str] = []
        win._start_worker = lambda header, worker: dispatched.append(header)
        win.input_cmd.setText("estado del sistema")
        win.on_send_command()
        results.append(check("UI: on_send_command limpia input y despacha", win.input_cmd.text() == "" and dispatched == ["estado del sistema"]))

        # Doble clic en explorador
        step_calls: list[tuple[dict, str]] = []
        win.run_step = lambda step, label="": step_calls.append((step, label))
        win.on_explorer_results([{"label": "[FILE] demo.py", "action": "file", "data": {"path": "C:/demo.py"}}])
        win.list_explorer.setCurrentRow(0)
        win.on_explorer_double_click()
        results.append(check("UI: explorador doble clic arma open_file", bool(step_calls and step_calls[0][0]["action"] == "open_file")))

    finally:
        win.close()
        app.processEvents()
        ResourceTracker.close_all = orig_close_all

    return results


def run_benchmarks(settings: dict, catalog: dict) -> list[bool]:
    print("\n=== Benchmark de Velocidad ===")

    t0 = time.perf_counter()
    router = CommandRouter()
    router._build_runtime()
    runtime_ms = (time.perf_counter() - t0) * 1000
    print(f"  [PERF] CommandRouter + build_runtime: {runtime_ms:.1f} ms")

    sample_phrases = [
        "abre chrome",
        "cierra chrome",
        "buscame en google que es python",
        "preguntale a chatgpt que es docker",
        "prepara mi entorno de programacion",
        "abre documentos y mi proyecto personal os",
        "busca un pdf de cedula",
        "estado del sistema",
        "que estaba haciendo",
        "guarda ese codigo como test.py",
        "cierra esa pestana",
        "abre Calculadora",
    ]
    # Warmup de caches (indices / reglas)
    for p in sample_phrases:
        interpret_instruction(p, settings=settings, catalog=catalog)

    latencies_ms: list[float] = []
    for _ in range(5):
        for p in sample_phrases:
            ts = time.perf_counter()
            interpret_instruction(p, settings=settings, catalog=catalog)
            latencies_ms.append((time.perf_counter() - ts) * 1000)

    avg_nl = sum(latencies_ms) / len(latencies_ms)
    max_nl = max(latencies_ms)
    print(f"  [PERF] interpret_instruction ({len(latencies_ms)} frases): avg={avg_nl:.2f} ms | max={max_nl:.2f} ms")

    t_app = time.perf_counter()
    AppDiscoverer().find("chrome", limit=5)
    print(f"  [PERF] AppDiscoverer.find (cache): {(time.perf_counter() - t_app) * 1000:.2f} ms")

    ff = FileFinder()
    t_ff_cold0 = time.perf_counter()
    ff.find("cedula", limit=5)
    t_ff_cold = (time.perf_counter() - t_ff_cold0) * 1000

    t_ff_warm0 = time.perf_counter()
    for _ in range(10):
        ff.find("cedula", limit=5)
    t_ff_warm = ((time.perf_counter() - t_ff_warm0) * 1000) / 10
    print(f"  [PERF] FileFinder.find (frío): {t_ff_cold:.2f} ms | (caliente prom.): {t_ff_warm:.2f} ms")

    t_cont = time.perf_counter()
    ContentSearchTool().search("libros", limit=3, max_seconds=2.0)
    print(f"  [PERF] ContentSearchTool.search: {(time.perf_counter() - t_cont) * 1000:.2f} ms")

    return [
        check("Perf: interpret_instruction promedio < 25 ms", avg_nl < 25.0, f"{avg_nl:.2f} ms"),
    ]


def main() -> None:
    settings = load_json(CONFIG_DIR / "settings.json")
    catalog = load_json(CONFIG_DIR / "commands.json")

    results: list[bool] = []
    print("\n--- 1. Lenguaje natural variado ---")
    results.extend(test_varied_natural_language(settings, catalog))

    print("\n--- 2. CommandRouter, habilidades, calibración y ofertas ---")
    results.extend(test_router_and_workflows(settings, catalog))

    print("\n--- 3. Interfaz UI (MainWindow headless/offscreen) ---")
    results.extend(test_ui_offscreen())

    print("\n--- 4. Tiempos y rendimiento ---")
    results.extend(run_benchmarks(settings, catalog))

    passed = sum(results)
    print(f"\nResultado NL/UI/Perf: {passed}/{len(results)} pruebas aprobadas.")
    if passed != len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()