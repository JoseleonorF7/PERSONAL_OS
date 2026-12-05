import subprocess
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

SUITES = [
    "acceptance_6_4.py",
    "test_brain_and_tools.py",
    "test_regression_fixes.py",
    "test_natural_language_and_perf.py",
]

def run_phase4_smoke() -> bool:
    from core.memory_manager import MemoryManager
    from voice.voice_listener import interpret_instruction, normalize_text, recognize_command

    with tempfile.TemporaryDirectory() as tmp:
        mem = MemoryManager(memory_dir=Path(tmp))
        mem.remember("last_site", "chatgpt")
        mem.set_preference("response_detail", "short")
        mem.add_history({"input": "test", "intent": "check_status", "target": "", "success": True})
        mem.save_skill("prueba rapida", [{"action": "check_status"}])
        assert mem.recall("last_site") == "chatgpt"
        assert mem.get_preference("response_detail") == "short"
        assert len(mem.get_history(limit=1)) == 1
        assert mem.find_skill("prueba rapida") is not None

    assert normalize_text("Ábré Chrome!") == "abre chrome"
    assert recognize_command("abrir chrome") == "open_chrome"
    assert interpret_instruction("abre Calculadora") is not None
    print("[PASS] Phase 4 smoke (memory atomic JSON + voice resolver)")
    return True


def main() -> None:
    tests_dir = Path(__file__).resolve().parent
    all_ok = True

    for name in SUITES:
        print(f"\n=== Ejecutando {name} ===")
        res = subprocess.run([sys.executable, str(tests_dir / name)], check=False)
        ok = res.returncode == 0
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
        if not ok:
            all_ok = False

    print("\n=== Ejecutando verificación Fase 4 ===")
    if not run_phase4_smoke():
        all_ok = False

    if not all_ok:
        print("\n❌ Algunas pruebas fallaron.")
        sys.exit(1)

    print("\n✅ Todas las suites y la verificación de Fase 4 aprobaron.")


if __name__ == "__main__":
    main()