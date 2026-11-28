import json
import sys
from pathlib import Path
from automation.launcher import Launcher
from tools.file_finder import FileFinder
from voice.voice_listener import interpret_instruction

BASE_DIR = Path(__file__).resolve().parent
CONFIG_DIR = BASE_DIR / "config"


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

        print(result)
        return result

    except Exception as error:
        msg = f"Error: {error}"
        print(msg)
        return msg


def run_natural_phrase(phrase):
    parsed = interpret_instruction(phrase)

    if not parsed:
        msg = f"No se entendió la instrucción: '{phrase}'"
        print(msg)
        return False

    if parsed["intent"] == "command":
        run_command(parsed["command_id"])
        return True

    finder = FileFinder()
    matches = finder.find(
        query=parsed["query"],
        item_type=parsed["item_type"],
        extension=parsed["extension"],
        limit=5,
    )

    if not matches:
        print(f"No se encontraron coincidencias para '{parsed['query']}'")
        return False

    if parsed["open_best"]:
        best = matches[0]
        settings = load_json(CONFIG_DIR / "settings.json")
        launcher = Launcher(settings)
        try:
            result = launcher.open_path(best["path"])
            print(result)
            return True
        except Exception as error:
            print(f"Error: {error}")
            return False

    print(f"Resultados para '{parsed['query']}':")
    for idx, item in enumerate(matches, 1):
        print(f"  {idx}. [{item['type']}] {item['path']} (score: {item['score']})")
    return True


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso:")
        print("  python main.py <command_id>")
        print("  python main.py speak \"<frase>\"")
        sys.exit(1)

    if sys.argv[1] == "speak":
        if len(sys.argv) < 3:
            print("Ejemplo: python main.py speak \"Abrir investigación\"")
            sys.exit(1)
        run_natural_phrase(" ".join(sys.argv[2:]))
    else:
        run_command(sys.argv[1])