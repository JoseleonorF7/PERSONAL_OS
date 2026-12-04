import re

from shared.matching import sequence_score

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

LEAD_IN_PHRASES = [
    "por favor", "oye", "hey", "ahora", "entonces", "luego",
    "me puedes", "puedes", "podrias", "quisiera", "necesito que",
    "quiero que", "vamos a",
]

OPEN_VERBS = {
    "abre", "abreme", "abrir", "quiero", "necesito", "pon", "ponme", "poner",
    "ejecuta", "ejecutar", "inicia", "iniciar", "lanza", "lanzar",
    "corre", "correr", "muestra", "muestrame", "mostrar", "ensena", "ensename",
    "ensenar", "ver", "ve", "llevame", "entra", "entrar", "activa", "activar",
    "trabajar", "programa", "programar", "vuelve", "volver", "regresa", "abra",
}

CLOSE_VERBS = {
    "cierra", "cierrame", "cerrar", "mata", "matar", "termina", "terminar",
    "deten", "detener", "quita", "quitar", "apaga", "apagar",
}

UNSAFE_OR_SYSTEM_TERMS = {
    "borra", "borrar", "elimina", "eliminar",
    "formatea", "formatear",
    "powershell", "cmd", "terminal", "consola",
    "regedit", "registro", "comando", "disco",
}

SEARCH_VERBS = {
    "busca", "buscame", "buscar", "encuentra", "encontrar", "localiza", "localizar",
}

FILLER_WORDS = {
    "el", "la", "los", "las", "un", "una", "lo", "mi", "mis", "su", "sus", "en", "a", "al",
    "de", "del", "por", "favor", "programa", "aplicacion", "app", "juego", "juegos",
    "carpeta", "carpetas", "folder", "directorio", "archivo", "fichero", "documento",
    "proceso", "script",
}

CONTEXT_QUERIES = {
    "que estaba haciendo": "current_context",
    "en que estaba": "current_context",
    "que hacia": "current_context",
    "cual es mi proyecto activo": "current_context",
    "proyecto activo": "current_context",
    "estado actual": "current_context",
    "que hice": "recent_history",
    "ultimas acciones": "recent_history",
    "historial": "recent_history",
    "acciones recientes": "recent_history",
    "que abri recientemente": "recent_history",
    "ultimos errores": "recent_errors",
    "errores recientes": "recent_errors",
    "que fallo": "recent_errors",
}

RAW_PATH_RE = re.compile(r"([a-zA-Z]:[/\\][^\s\"']+)")
MULTI_STEP_CONNECTORS = (" luego ", " despues ", " y ", " e ", " tambien ")


def strip_lead_ins(norm_text: str) -> str:
    changed = True
    while changed:
        changed = False
        for phrase in LEAD_IN_PHRASES:
            if norm_text.startswith(phrase + " "):
                norm_text = norm_text[len(phrase):].strip()
                changed = True
    return norm_text


def detect_intent_and_rest(norm_text: str) -> tuple[str, list[str]]:
    cleaned = strip_lead_ins(norm_text)
    cleaned = re.sub(r"^(abre|busca|cierra)(?:la|lo|las|los)\b", r"\1", cleaned)
    words = cleaned.split()
    if not words:
        return "unknown", []

    first = words[0]
    if first not in (CLOSE_VERBS | SEARCH_VERBS | OPEN_VERBS):
        for verb_set, fallback in ((SEARCH_VERBS, "busca"), (OPEN_VERBS, "abre"), (CLOSE_VERBS, "cierra")):
            if any(sequence_score(first, v) >= 0.82 for v in verb_set):
                first = fallback
                break

    if first in CLOSE_VERBS:
        rest = words[1:]
        while rest and rest[0] in CLOSE_VERBS:
            rest = rest[1:]
        return "close", rest

    if first in SEARCH_VERBS:
        rest = words[1:]
        while rest and rest[0] in SEARCH_VERBS:
            rest = rest[1:]
        return "search", rest

    if first in OPEN_VERBS:
        rest = words[1:]
        while rest and (rest[0] in OPEN_VERBS or rest[0] in {"a", "en"}):
            rest = rest[1:]
        return "open", rest

    return "unknown", words