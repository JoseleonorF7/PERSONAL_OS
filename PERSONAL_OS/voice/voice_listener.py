import json
import re
import unicodedata
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
COMMANDS_FILE = BASE_DIR / "config" / "commands.json"


def normalize_text(text):
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(
        char for char in text
        if unicodedata.category(char) != "Mn"
    )
    text = re.sub(r"[^\w\s]", "", text)
    return " ".join(text.split())


def recognize_command(text):
    with open(COMMANDS_FILE, "r", encoding="utf-8") as file:
        catalog = json.load(file)

    normalized_text = normalize_text(text)

    for command_id, command in catalog.get("commands", {}).items():
        for alias in command.get("aliases", []):
            if normalized_text == normalize_text(alias):
                return command_id

    return None


if __name__ == "__main__":
    user_text = input("Escribe una frase de comando: ")
    matched = recognize_command(user_text)
    if matched:
        print(f"Comando reconocido: {matched}")
    else:
        print("No se reconoció ningún comando.")