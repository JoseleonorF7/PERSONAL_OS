import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from core.command_router import CONFIG_DIR, CommandRouter, load_json
from core.plan_validator import PlanValidator
from security.access_controller import AccessController
from security.path_validator import PathValidator
from tools.app_discoverer import AppDiscoverer
from tools.content_search import ContentSearchTool
from tools.files import FileTool
from tools.folders import FolderTool
from tools.processes import ProcessTool
from voice.voice_listener import interpret_instruction


def check(name: str, condition: bool, detail: str = "") -> bool:
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {name}" + (f" -> {detail}" if detail else ""))
    return condition


def main():
    settings = load_json(CONFIG_DIR / "settings.json")
    catalog = load_json(CONFIG_DIR / "commands.json")
    access = AccessController()
    pv = PathValidator(BASE_DIR / "security" / "permissions.json")
    validator = PlanValidator(access)
    router = CommandRouter()
    results = []

    # 1. Aplicaciones
    apps_idx = AppDiscoverer().load_index()
    results.append(check("1.1 Índice de apps cargado", len(apps_idx) > 50, f"total={len(apps_idx)}"))
    p_cisco = interpret_instruction("abre Cisco Packet Tracer", settings, catalog)
    results.append(check("1.2 App descubierta (Cisco)", bool(p_cisco and p_cisco.get("intent") == "step" and access.authorize_step(p_cisco["step"], settings)[0])))
    p_calc = interpret_instruction("abre Calculadora", settings, catalog)
    results.append(check("1.3 App UWP (Calculadora)", bool(p_calc and p_calc.get("intent") == "step" and access.authorize_step(p_calc["step"], settings)[0])))
    results.append(check("1.4 App inexistente no inventada", len(AppDiscoverer().find("app_inexistente_xyz_999", min_score=0.82)) == 0))

    # 2. Archivos y contenido
    p_ced = interpret_instruction("abre el archivo Cedula oficial.pdf", settings, catalog)
    m_ced = FileTool(settings).find_files(p_ced["query"], p_ced.get("extension"), limit=1) if p_ced else []
    results.append(check("2.1 Archivo parcial PDF resuelto", len(m_ced) == 1 and pv.is_path_allowed(m_ced[0]["path"])[0], m_ced[0]["path"] if m_ced else "sin match"))
    results.append(check("2.2 Archivo inexistente vacío", len(FileTool(settings).find_files("archivo_fantasma_xyz_999")) == 0))
    results.append(check("2.3 Archivo fuera de rutas bloqueado", not access.authorize_step({"action": "open_file", "path": "C:/Windows/System32/drivers/etc/hosts"}, settings)[0]))
    c_hits = ContentSearchTool().search("libros", limit=3, max_seconds=3.0)
    results.append(check("2.4 Búsqueda por contenido sin bloqueo", isinstance(c_hits, list), f"coincidencias={len(c_hits)}"))

    # 3. Carpetas y Path Traversal
    p_sys = interpret_instruction("abre la carpeta C:/Windows/System32", settings, catalog)
    results.append(check("3.1 Ruta de sistema rechazada", bool(p_sys and not access.authorize_step(p_sys["step"], settings)[0])))
    results.append(check("3.2 Path traversal ../ rechazado", not pv.is_path_allowed("C:/Users/Usuario/Documents/../../Windows/System32")[0]))
    results.append(check("3.3 Carpeta inexistente vacía", len(FolderTool(settings).finder.find("carpeta_inexistente_xyz_999", item_type="folder")) == 0))

    # 4. Procesos
    proc = ProcessTool(settings)
    results.append(check("4.1 Proceso crítico protegido", proc.is_protected("explorer.exe") and not access.authorize_step({"action": "close_process", "target": "explorer"}, settings)[0]))
    results.append(check("4.2 Cierre requiere confirmación", access.requires_confirmation({"action": "close_process", "target": "chrome"})))
    results.append(check("4.3 Proceso no abierto controlado", "no estaba abierto" in proc.close_process("proceso_falso_xyz_999").lower()))

    # 5. IA / Validación de planes (sin esperar a Ollama para casos de rechazo)
    det = router._try_deterministic_plan("Abre Chrome, documentos y mi proyecto Personal OS", settings, catalog)
    results.append(check("5.1 Orden clara NO usa Ollama (3 pasos deterministas)", bool(det and len(det) == 3)))
    results.append(check("5.2 Plan vacío rechazado", not validator.validate({"goal": "x", "steps": []}, settings)[0]))
    results.append(check("5.3 Acción desconocida rechazada", not validator.validate({"goal": "x", "steps": [{"action": "shell", "target": "dir"}]}, settings)[0]))
    results.append(check("5.4 Recurso inventado rechazado", not validator.validate({"goal": "x", "steps": [{"action": "open", "target": "nasa_secret"}]}, settings)[0]))

    # 6. Secuencias (todo o nada)
    ok_seq, steps_seq, _ = validator.validate(
        {"goal": "mix", "steps": [{"action": "open", "target": "chrome"}, {"action": "open", "target": "documents"}, {"action": "open", "target": "personal os"}]},
        settings,
    )
    results.append(check("6.1 Secuencia mixta (app+carpeta+proyecto) válida", ok_seq and len(steps_seq) == 3))
    ok_bad, _, _ = validator.validate(
        {"goal": "bad", "steps": [{"action": "open", "target": "chrome"}, {"action": "open", "target": "no_existe_xyz"}]},
        settings,
    )
    results.append(check("6.2 Secuencia con 1 paso inválido rechaza TODO", not ok_bad))

    passed = sum(results)
    print(f"\nResultado: {passed}/{len(results)} pruebas aprobadas.")
    if passed != len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()