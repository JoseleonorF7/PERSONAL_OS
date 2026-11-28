import os
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "personal_os.log"

sys.path.insert(0, str(BASE_DIR))
os.chdir(BASE_DIR)

# En pythonw.exe no hay consola (stdout/stderr son None); redirigimos al log antes de importar librerías
if sys.stdout is None or sys.stderr is None:
    log_stream = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = log_stream
    if sys.stderr is None:
        sys.stderr = log_stream

# Opcional: palabras de activación (ej: ["sistema"]). Vacío [] = modo directo.
WAKE_WORDS = []

STOP_PHRASES = {
    "detener personal os",
    "apagar personal os",
    "cerrar asistente",
}


def extract_command_text(text: str, normalize_fn) -> str | None:
    if not WAKE_WORDS:
        return text

    norm = normalize_fn(text)
    for wake in WAKE_WORDS:
        wake_norm = normalize_fn(wake)
        if norm == wake_norm:
            return None
        if norm.startswith(wake_norm + " "):
            return norm[len(wake_norm):].strip()
    return None


def start_background_service():
    print(f"\n=== Inicio PERSONAL_OS: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===", flush=True)

    from main import run_natural_phrase
    from voice.speech_recognition import SpeechRecognizer
    from voice.voice_listener import normalize_text

    recognizer = SpeechRecognizer()
    print("✅ PERSONAL_OS activo en segundo plano.", flush=True)

    while True:
        try:
            text = recognizer.wait_and_listen()
            if not text:
                continue

            print(f"🎙️ Escuchado: \"{text}\"", flush=True)
            norm = normalize_text(text)

            if norm in STOP_PHRASES:
                print("🛑 Deteniendo PERSONAL_OS por comando de voz.", flush=True)
                break

            command_text = extract_command_text(text, normalize_text)
            if not command_text:
                continue

            run_natural_phrase(command_text)
            time.sleep(0.4)

        except KeyboardInterrupt:
            print("🛑 PERSONAL_OS detenido manualmente.", flush=True)
            break
        except Exception as error:
            print(f"Error en ciclo principal: {error}", flush=True)
            time.sleep(1.0)


if __name__ == "__main__":
    try:
        start_background_service()
    except Exception:
        print("❌ Error fatal al iniciar PERSONAL_OS:", flush=True)
        traceback.print_exc()