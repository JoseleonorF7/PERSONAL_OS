import json
import sys
import logging
from pathlib import Path
from automation.launcher import Launcher
from database.database import Database
from tools.file_finder import FileFinder
from voice.voice_listener import interpret_instruction

BASE_DIR = Path(__file__).resolve().parent
CONFIG_DIR = BASE_DIR / "config"
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    filename=LOG_DIR / "personal_os.log",
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    encoding="utf-8",
)


def load_json(path):
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def run_tool(target):
    if target == "path_manager":
        from tools.path_manager import PathManager

        manager = PathManager()
        folder = manager.select_folder()
        if not folder:
            return "Escaneo cancelado por el usuario."

        results = manager.scan(folder, recursive=True)
        manager.export_json()
        manager.export_csv()
        return f"Rutas extraídas: {len(results)} desde {folder}"

    raise ValueError(f"Herramienta no registrada: {target}")


def run_command(command_id):
    database = Database()
    action = "unknown"
    target = ""

    try:
        settings = load_json(CONFIG_DIR / "settings.json")
        catalog = load_json(CONFIG_DIR / "commands.json")

        command = catalog.get("commands", {}).get(command_id)
        if not command:
            raise ValueError(f"Comando no registrado: {command_id}")

        action = command.get("action")
        target = command.get("target")
        launcher = Launcher(settings)

        if action == "open_resource":
            result = launcher.open_resource(target)
        elif action == "open_app":
            result = launcher.open_app(target)
        elif action == "run_tool":
            result = run_tool(target)
        else:
            raise ValueError(f"Acción no soportada: {action}")

        logging.info("Comando '%s' ejecutado: %s", command_id, result)
        database.register_activity(command_id, action, target, "success", result)
        print(result)

    except Exception as error:
        logging.error("Error en '%s': %s", command_id, error)
        database.register_activity(command_id, action, target, "error", str(error))
        print(f"Error: {error}")


def run_natural_phrase(phrase):
    database = Database()
    parsed = interpret_instruction(phrase)

    if not parsed:
        msg = f"No se entendió la instrucción: '{phrase}'"
        logging.warning(msg)
        database.register_activity(phrase, "voice_interpret", "", "error", msg)
        print(msg)
        return

    if parsed["intent"] == "command":
        run_command(parsed["command_id"])
        return

    finder = FileFinder()
    matches = finder.find(
        query=parsed["query"],
        item_type=parsed["item_type"],
        extension=parsed["extension"],
        limit=5,
    )

    if not matches:
        msg = f"No se encontraron coincidencias para '{parsed['query']}'"
        logging.info(msg)
        database.register_activity(phrase, "find_path", parsed["query"], "error", msg)
        print(msg)
        return

    if parsed["open_best"]:
        best = matches[0]
        settings = load_json(CONFIG_DIR / "settings.json")
        launcher = Launcher(settings)
        try:
            result = launcher.open_path(best["path"])
            logging.info("Voz '%s' -> %s", phrase, result)
            database.register_activity(phrase, "open_path", best["path"], "success", result)
            print(result)
        except Exception as error:
            logging.error("Error abriendo '%s': %s", best["path"], error)
            database.register_activity(phrase, "open_path", best["path"], "error", str(error))
            print(f"Error: {error}")
    else:
        print(f"Resultados para '{parsed['query']}':")
        for idx, item in enumerate(matches, 1):
            print(f"  {idx}. [{item['type']}] {item['path']} (score: {item['score']})")
        database.register_activity(phrase, "find_path", parsed["query"], "success", f"{len(matches)} coincidencias")


def start_voice_mode():
    from voice.speech_recognition import SpeechRecognizer

    recognizer = SpeechRecognizer()
    print("Modo voz activo. Di una orden (Ctrl+C para salir).")

    while True:
        try:
            input("\nPresiona ENTER para hablar...")
            text = recognizer.listen_once()
            if not text:
                print("No se detectó voz clara.")
                continue

            print(f"Escuchado: \"{text}\"")
            run_natural_phrase(text)
        except KeyboardInterrupt:
            print("\nModo voz finalizado.")
            break


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso:")
        print("  python main.py <command_id>          -> Ejecuta un comando directo")
        print("  python main.py speak \"<frase>\"       -> Prueba una frase sin micrófono")
        print("  python main.py listen                -> Activa control por voz con Whisper")
        sys.exit(1)

    arg = sys.argv[1]
    if arg == "listen":
        start_voice_mode()
    elif arg == "speak":
        if len(sys.argv) < 3:
            print("Ejemplo: python main.py speak \"Abre el PDF de arquitectura\"")
            sys.exit(1)
        run_natural_phrase(" ".join(sys.argv[2:]))
    else:
        run_command(arg)