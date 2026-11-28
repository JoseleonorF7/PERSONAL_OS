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
    "el", "la", "los", "las", "un", "una", "mi", "mis", "de", "del",
    "por", "favor", "programa", "aplicacion", "app", "carpeta",
    "folder", "archivo", "documento", "proceso",
}


def normalize_text(text):
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def recognize_command(text):
    with open(COMMANDS_FILE, "r", encoding="utf-8") as file:
        catalog = json.load(file)

    normalized_text = normalize_text(text)

    for command_id, command in catalog.get("commands", {}).items():
        for alias in command.get("aliases", []):
            if normalized_text == normalize_text(alias):
                return command_id

    simplified = re.sub(r"^(abre|abreme|inicia|ejecuta|abrir)\b", "abrir", normalized_text)
    simplified = re.sub(r"^(cierra|cierrame|mata|deten|cerrar)\b", "cerrar", simplified)
    tokens = [
        t for t in simplified.split()
        if t not in {"el", "la", "los", "las", "mi", "mis", "de", "del", "carpeta", "aplicacion", "programa"}
    ]
    simplified_clean = " ".join(tokens)

    for command_id, command in catalog.get("commands", {}).items():
        for alias in command.get("aliases", []):
            if simplified_clean == normalize_text(alias):
                return command_id

    return None


def interpret_instruction(text):
    command_id = recognize_command(text)
    if command_id:
        return {"intent": "command", "command_id": command_id}

    normalized = normalize_text(text)
    if not normalized:
        return None

    words = normalized.split()
    first = words[0]
    remaining = words[1:]

    if first in {"cierra", "cierrame", "cerrar", "mata", "deten", "termina"}:
        target = " ".join(w for w in remaining if w not in FILLER_WORDS).strip()
        return {"intent": "close_process", "target": target} if target else None

    if first in {"busca", "buscar", "encuentra", "encontrar", "localiza", "localizar"}:
        open_best = False
    elif first in {"abre", "abreme", "abrir", "ejecuta", "inicia"}:
        open_best = True
    else:
        return None

    if "proyecto" in remaining:
        query_words = [w for w in remaining if w not in FILLER_WORDS and w != "proyecto"]
        query = " ".join(query_words).strip()
        return {"intent": "open_project", "query": query} if query else None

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
            if word == "python":
                query_words.append(word)
            continue
        if word in FILLER_WORDS:
            continue
        query_words.append(word)

    query = " ".join(query_words).strip()
    if not query:
        return None

    if item_type is None and open_best:
        return {"intent": "open_any", "query": query}

    return {
        "intent": "search",
        "query": query,
        "item_type": item_type,
        "extension": extension,
        "open_best": open_best,
    }