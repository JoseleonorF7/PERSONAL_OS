import json
import re
import unicodedata
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
COMMANDS_FILE = BASE_DIR / "config" / "commands.json"

EXTENSION_KEYWORDS = {
    "pdf": ".pdf",
    "word": ".docx",
    "docx": ".docx",
    "doc": ".doc",
    "excel": ".xlsx",
    "xlsx": ".xlsx",
    "python": ".py",
    "py": ".py",
    "texto": ".txt",
    "txt": ".txt",
    "markdown": ".md",
    "md": ".md",
    "powerpoint": ".pptx",
    "pptx": ".pptx",
}

FILLER_WORDS = {
    "el", "la", "los", "las", "un", "una", "de", "del", "por", "favor",
    "programa", "aplicacion", "app", "carpeta", "folder", "archivo", "documento",
}


def normalize_text(text):
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(
        char for char in text
        if unicodedata.category(char) != "Mn"
    )
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def recognize_command(text):
    with open(COMMANDS_FILE, "r", encoding="utf-8") as file:
        catalog = json.load(file)

    normalized_text = normalize_text(text)

    # 1. Coincidencia directa con alias
    for command_id, command in catalog.get("commands", {}).items():
        for alias in command.get("aliases", []):
            if normalized_text == normalize_text(alias):
                return command_id

    # 2. Coincidencia flexible (ej: "abre la carpeta documentos" -> "abrir documentos")
    simplified = re.sub(r"^(abre|abreme|inicia|ejecuta|abrir)\b", "abrir", normalized_text)
    tokens = [t for t in simplified.split() if t not in {"el", "la", "los", "las", "carpeta", "aplicacion", "programa"}]
    simplified_clean = " ".join(tokens)

    for command_id, command in catalog.get("commands", {}).items():
        for alias in command.get("aliases", []):
            if simplified_clean == normalize_text(alias):
                return command_id

    return None


def interpret_instruction(text):
    """
    Devuelve una intención estructurada:
    - {"intent": "command", "command_id": "..."}
    - {"intent": "search", "query": "...", "item_type": "file|folder|None", "extension": ".pdf|None", "open_best": True|False}
    """
    command_id = recognize_command(text)
    if command_id:
        return {"intent": "command", "command_id": command_id}

    normalized = normalize_text(text)
    if not normalized:
        return None

    words = normalized.split()
    first = words[0]

    if first in {"busca", "buscar", "encuentra", "encontrar", "localiza", "localizar"}:
        open_best = False
        remaining = words[1:]
    elif first in {"abre", "abreme", "abrir", "ejecuta", "inicia"}:
        open_best = True
        remaining = words[1:]
    else:
        return None

    item_type = None
    extension = None
    query_words = []

    for word in remaining:
        if word in {"carpeta", "folder", "directorio"}:
            item_type = "folder"
            continue
        if word in {"archivo", "fichero", "documento"}:
            item_type = "file"
            continue
        if word in EXTENSION_KEYWORDS and extension is None:
            extension = EXTENSION_KEYWORDS[word]
            item_type = "file"
            # Si dicen "proyecto python", conservamos "python" como palabra útil si no hay más contexto
            if word == "python":
                query_words.append(word)
            continue
        if word in FILLER_WORDS:
            continue
        query_words.append(word)

    query = " ".join(query_words).strip()
    if not query:
        return None

    return {
        "intent": "search",
        "query": query,
        "item_type": item_type,
        "extension": extension,
        "open_best": open_best,
    }


if __name__ == "__main__":
    user_text = input("Escribe una frase de comando: ")
    print(interpret_instruction(user_text))