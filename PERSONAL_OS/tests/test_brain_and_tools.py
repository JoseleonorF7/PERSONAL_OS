import json
import sys
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from core.brain import Brain
from core.command_router import CONFIG_DIR, CommandRouter, load_json
from core.memory_manager import MemoryManager
from tools.code_workspace import CodeWorkspaceTool, extract_clean_code
from tools.web_bridge import WebBridge


def check(name: str, cond: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""))
    return cond


def main():
    settings = load_json(CONFIG_DIR / "settings.json")
    perms = load_json(BASE_DIR / "security" / "permissions.json")
    schema = load_json(BASE_DIR / "ai" / "schemas" / "plan_schema.json")
    results = []

    # 1. Schema y permisos alineados
    enum_actions = set(schema["properties"]["steps"]["items"]["properties"]["action"]["enum"])
    results.append(check("1.1 Schema incluye save_code y web_act", {"save_code", "web_act", "close_tab"}.issubset(enum_actions)))
    results.append(check("1.2 Permisos confirman run_workspace_script", "run_workspace_script" in perms["confirm_actions"]))

    # 2. Extracción limpia de código y sandbox + AST
    sample = "Aquí tienes:\n```python\nprint('hola personal os')\n```\nFin."
    code, ext = extract_clean_code(sample)
    results.append(check("2.1 Extractor limpia markdown", code == "print('hola personal os')" and ext == ".py"))

    mem = MemoryManager()
    mem.remember("active_knowledge", {
        "topic": "script prueba",
        "source": "chatgpt",
        "raw_excerpt": sample,
        "code_blocks": [{"lang": "python", "code": "print('ok desde sandbox')"}],
        "turns": [],
    })
    cw = CodeWorkspaceTool(settings, memory=mem)
    res_save = cw.save_and_open(source="last_web", filename="test_sandbox.py", open_vscode=False)
    results.append(check("2.2 Guardado en sandbox sin errores", res_save.ok and Path(res_save.data["path"]).is_file(), res_save.message))

    res_run = cw.run_saved_script(res_save.data["path"])
    results.append(check("2.3 Ejecución controlada Python OK", res_run.ok and "ok desde sandbox" in res_run.message))

    # 3. Cerebro: detección de repregunta vs orden explícita
    brain = Brain(mem)
    results.append(check("3.1 Detecta repregunta en memoria", brain.can_answer_followup_from_memory("y como funciona eso?")))
    results.append(check("3.2 NO intercepta orden explícita web", not brain.can_answer_followup_from_memory("busca en google que es python")))
    results.append(check("3.3 Detecta auto-reflexión", brain.is_self_reflection_query("que sabes hacer en mi pc")))

    # 4. WebBridge sin crash ante cierre abrupto de cliente
    bridge = WebBridge()
    req = urllib.request.Request(f"http://127.0.0.1:{bridge.port}/pending?url=https://chatgpt.com")
    with urllib.request.urlopen(req, timeout=3) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    results.append(check("4.1 WebBridge /pending responde JSON", "task" in data))

    # Limpieza de archivo temporal de prueba
    Path(res_save.data["path"]).unlink(missing_ok=True)

    passed = sum(results)
    print(f"\nResultado: {passed}/{len(results)} pruebas aprobadas.")
    if passed != len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()