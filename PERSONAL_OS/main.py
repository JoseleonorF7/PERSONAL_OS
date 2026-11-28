import json
import sys
import logging
from pathlib import Path
from automation.launcher import Launcher
from database.database import Database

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


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python main.py <command_id>")
        sys.exit(1)

    run_command(sys.argv[1])