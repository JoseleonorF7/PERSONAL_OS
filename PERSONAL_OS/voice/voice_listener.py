import json
import re
from pathlib import Path
from tools.browser import BrowserTool
from voice.web_intent_parser import parse_web_intent
from voice.language_engine import LanguageEngine
from shared.normalization import normalize_text
from shared.matching import find_best_key, sequence_score
from shared.json_utils import load_json

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
COMMANDS_FILE = CONFIG_DIR / "commands.json"
SETTINGS_FILE = CONFIG_DIR / "settings.json"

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
    "trabajar", "programa", "programar", "vuelve", "volver", "regresa","abra"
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

CONCEPT_SYNONYMS = {
    "google": "chrome",
    "google chrome": "chrome",
    "internet": "chrome",
    "visual studio": "vscode",
    "visual studio code": "vscode",
    "vs code": "vscode",
    "entorno de desarrollo": "vscode",
    "boveda": "obsidian",
    "segundo cerebro": "obsidian",
    "escritorio": "desktop",
    "documentos": "documents",
    "descargas": "downloads",
    "imagenes": "pictures",
    "fotos": "pictures",
    "videos": "videos",
    "musica": "music",
    "biblioteca de musica": "music_library",
    "after university": "after_university",
    "extractor de rutas": "extraer_rutas",
    "rutas": "extraer_rutas",
    "modo trabajo": "work_mode",
    "entorno de trabajo": "work_mode",
    "jornada": "work_mode",
    "trabajar": "work_mode",
    "calculadora": "calculator",
    "reloj": "clock",
    "bloc de notas": "notepad",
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

REPEAT_PHRASES = {
    "repitelo", "repite eso", "hazlo otra vez", "otra vez", "de nuevo", "repite la orden",
}


def _strip_lead_ins(norm_text: str) -> str:
    changed = True
    while changed:
        changed = False
        for phrase in LEAD_IN_PHRASES:
            if norm_text.startswith(phrase + " "):
                norm_text = norm_text[len(phrase):].strip()
                changed = True
    return norm_text


def _apply_synonym(phrase: str) -> str:
    norm = normalize_text(phrase)
    if norm in CONCEPT_SYNONYMS:
        return CONCEPT_SYNONYMS[norm]
    best_k = None
    best_r = 0.0
    for k in CONCEPT_SYNONYMS:
        if abs(len(norm) - len(k)) <= 2 and len(norm) >= 5:
            r = sequence_score(norm, k)
            if r > best_r:
                best_r = r
                best_k = k
    return CONCEPT_SYNONYMS[best_k] if best_k and best_r >= 0.88 else norm

def _match_key(target_phrase: str, section: dict, strip_suffixes: tuple = ()) -> str | None:
    """Wrapper using shared.find_best_key for consistency."""
    return find_best_key(target_phrase, section, normalize_text, strip_suffixes, 0.80)


def recognize_command(text: str, catalog: dict | None = None) -> str | None:
    catalog = catalog or load_json(COMMANDS_FILE)
    normalized_text = _strip_lead_ins(normalize_text(text))
    commands = catalog.get("commands", {})

    for command_id, command in commands.items():
        for alias in command.get("aliases", []):
            if normalized_text == normalize_text(alias):
                return command_id

    synonym_mapped = _apply_synonym(normalized_text)
    if synonym_mapped in commands:
        return synonym_mapped

    return None


def _detect_intent_and_rest(norm_text: str) -> tuple[str, list[str]]:
    cleaned = _strip_lead_ins(norm_text)
    cleaned = re.sub(r"^(abre|busca|cierra)(?:la|lo|las|los)\b", r"\1", cleaned)
    words = cleaned.split()
    if not words:
        return "unknown", []

    first = words[0]
    if first not in (CLOSE_VERBS | SEARCH_VERBS | OPEN_VERBS):
        # Tolerar pequeñas transcripciones erróneas de Whisper (ej: "bucala" ~ "buscala")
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

import unicodedata

def _normalize_for_web(text: str) -> str:
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    # Conserva puntos en dominios/URLs (ej. wikipedia.org) y barras
    text = re.sub(r"[^\w\s./:-]", " ", text)
    return " ".join(text.split())

def interpret_instruction(
    text: str,
    settings: dict | None = None,
    catalog: dict | None = None,
) -> dict | None:
    settings = settings or load_json(SETTINGS_FILE)
    catalog = catalog or load_json(COMMANDS_FILE)

    lang = LanguageEngine()
    web_stripped, stripped = lang.preprocess(text)

    if not stripped:
        return None

    if set(stripped.split()) & UNSAFE_OR_SYSTEM_TERMS:
        return None

    path_match = RAW_PATH_RE.search(text)
    if path_match:
        raw_p = path_match.group(1)
        p_obj = Path(raw_p)
        if p_obj.is_file() or (p_obj.suffix and not p_obj.is_dir()):
            return {"intent": "step", "step": {"action": "open_file", "path": raw_p}}
        return {"intent": "step", "step": {"action": "open_folder", "path": raw_p}}

    if lang.matches_trigger_group(stripped, "repeat"):
        return {"intent": "context", "target_type": "repeat_last"}

    if re.search(
        r"^(?:guarda|pasa|copia|manda|abre)\s+(?:ese|el|este)?\s*(?:codigo|script|bloque)\b"
        r"|^(?:guarda|pasa)\b.*\b(?:visual studio|vscode|vs code)\b",
        stripped,
    ):
        m_name = re.search(r"\bcomo\s+([a-z0-9_.-]+\.[a-z0-9]+)\b", stripped)
        step_save = {"action": "save_code"}
        if m_name:
            step_save["filename"] = m_name.group(1)
        return {"intent": "step", "step": step_save}

    if re.search(
        r"^(?:ejecuta|corre|lanza|prueba)\s+(?:el\s+)?(?:ultimo\s+)?(?:script|codigo)(?:\s+(?:guardado|anterior|de\s+python))?$",
        stripped,
    ):
        return {"intent": "step", "step": {"action": "run_workspace_script"}}
    padded = f" {stripped} "

    web_intent = parse_web_intent(web_stripped, settings, normalize_text)
    if web_intent:
        return web_intent

    
    
    if any(conn in padded for conn in MULTI_STEP_CONNECTORS) and len(stripped.split()) >= 4:
        return None
    if stripped in {"cierra lo que abriste", "libera recursos", "limpia memoria", "modo ligero", "cierra todo lo abierto"}:
        return {"intent": "step", "step": {"action": "cleanup_resources", "mode": "all"}}

    if stripped in {"cierra la ultima ventana", "cierra lo anterior", "ya termine"}:
        return {"intent": "step", "step": {"action": "cleanup_resources", "mode": "last"}}

    # 1. Consultas de memoria y repetición (Nivel 4)
    if stripped in CONTEXT_QUERIES:
        return {"intent": "memory_query", "query_type": CONTEXT_QUERIES[stripped]}

    if stripped in {
    "que aplicaciones tengo abiertas", "que apps tengo abiertas",
    "que esta abierto", "apps activas", "procesos activos", "estado del sistema",
                    }:
        return {"intent": "step", "step": {"action": "check_status"}}
    
    if stripped in {"actualiza el indice", "actualizar indice", "reindexar", "reindexar pc", "escanea aplicaciones"}:
        return {"intent": "step", "step": {"action": "refresh_index"}}
    
    m_prof = re.match(
        r"^(?:abre|inicia|pon)\s+(?:mi\s+|el\s+)?(?:(?:(?:google\s+)?chrome|google|navegador|browser)\s+(?:(?:con|en)\s+(?:el\s+)?perfi[a-z]*(?:\s+(?:de|del|para|e))?\s+|de\s+|para\s+)|perfi[a-z]*(?:\s+(?:de\s+)?(?:google\s+|chrome\s+|navegador\s+)?)?(?:\s+(?:de|del|para|e))?\s+)(.+)$",
        stripped,
    )
    if m_prof:
        prof_q = re.sub(r"\s+en\s+(?:(?:google\s+)?chrome|google|navegador|browser)$", "", m_prof.group(1)).strip()
        matched_prof = BrowserTool(settings).find_profile(prof_q)
        if matched_prof:
            return {
                "intent": "step",
                "step": {"action": "open_browser", "profile": matched_prof["directory"]},
            }
    

    # 2. Comandos exactos en commands.json
    command_id = recognize_command(text, catalog=catalog)
    if command_id:
        return {"intent": "command", "command_id": command_id}

    if stripped in CONCEPT_SYNONYMS:
        mapped = CONCEPT_SYNONYMS[stripped]
        if mapped in catalog.get("commands", {}):
            return {"intent": "command", "command_id": mapped}

    normalized = normalize_text(text)
    mode, remaining = _detect_intent_and_rest(normalized)
    if not remaining:
        return None
    if mode == "unknown":
        # Solo asumir "open" sin verbo si coincide claramente con una app, carpeta o recurso conocido
        bare = " ".join(w for w in remaining if w not in FILLER_WORDS).strip()
        if not bare:
            return None
        mapped_bare = _apply_synonym(bare)
        if mapped_bare in catalog.get("commands", {}):
            return {"intent": "command", "command_id": mapped_bare}
        if (
            _match_key(bare, settings.get("applications", {}))
            or _match_key(bare, settings.get("resources", {}))
            or _match_key(bare, settings.get("projects", {}))
            or _match_key(bare, settings.get("files", {}), strip_suffixes=("pdf", "txt", "docx", "doc", "xlsx"))
        ):
            mode = "open"
        else:
            from tools.app_discoverer import AppDiscoverer
            if AppDiscoverer().find(mapped_bare, limit=1, min_score=0.85):
                mode = "open"
            else:
                return None

    raw_entity = " ".join(w for w in remaining if w not in FILLER_WORDS).strip()

    # 3. Referencias de contexto previo (Nivel 4)
    if mode == "open" and any(w in remaining for w in {"carpeta", "carpetas"}) and not raw_entity:
        if any(w in remaining for w in {"su", "sus", "esa", "proyecto"}):
            return {"intent": "context", "target_type": "project_folder"}

    if mode == "open" and "carpeta" in remaining and "proyecto" in remaining:
        return {"intent": "context", "target_type": "project_folder"}

    if mode == "open" and "ultimo" in remaining and "archivo" in remaining:
        return {"intent": "context", "target_type": "last_file"}

    if mode == "open" and "proyecto" in remaining:
        proj_query = " ".join(
            w for w in remaining if w not in FILLER_WORDS and w not in {"proyecto", "ultimo", "ultima"}
        ).strip()
        if not proj_query:
            return {"intent": "context", "target_type": "last_project"}
        proj_key = _match_key(proj_query, settings.get("projects", {})) or proj_query
        return {"intent": "step", "step": {"action": "open_project", "query": proj_key}}

    if mode == "close" and (
        raw_entity in {"eso", "ultima", "ultimo"}
        or set(remaining) <= {"la", "el", "ultima", "ultimo", "aplicacion", "app", "eso"}
    ):
        return {"intent": "context", "target_type": "last_app_close"}

    if not raw_entity:
        return None

    # 4. Preferencias del usuario (Nivel 4)
    if raw_entity in {"editor", "editor de codigo"}:
        action = "close_process" if mode == "close" else "open_app"
        return {"intent": "preference", "pref_key": "preferred_editor", "action": action}

    if raw_entity in {"navegador", "browser"}:
        action = "close_process" if mode == "close" else "open_app"
        return {"intent": "preference", "pref_key": "preferred_browser", "action": action}

    mapped_entity = _apply_synonym(raw_entity)

    # 5. Cierre de procesos
    if mode == "close":
        proc_target = _match_key(raw_entity, settings.get("processes", {})) or mapped_entity
        return {"intent": "step", "step": {"action": "close_process", "target": proc_target}}

    # 6. Resolución contra commands.json y settings.json
    if mode == "open":
        if mapped_entity in catalog.get("commands", {}):
            return {"intent": "command", "command_id": mapped_entity}

        app_key = _match_key(raw_entity, settings.get("applications", {}))
        if app_key:
            return {"intent": "step", "step": {"action": "open_app", "target": app_key}}

        res_key = _match_key(raw_entity, settings.get("resources", {}))
        if res_key:
            return {"intent": "step", "step": {"action": "open_resource", "target": res_key}}

        proj_key = _match_key(raw_entity, settings.get("projects", {}))
        if proj_key:
            return {"intent": "step", "step": {"action": "open_project", "query": proj_key}}

        file_key = _match_key(
            raw_entity,
            settings.get("files", {}),
            strip_suffixes=("pdf", "txt", "docx", "doc", "xlsx"),
        )
        if file_key:
            return {"intent": "step", "step": {"action": "open_file", "target": file_key}}

        script_key = _match_key(raw_entity, settings.get("scripts", {}))
        if script_key:
            return {"intent": "step", "step": {"action": "run_script", "target": script_key}}
        from tools.app_discoverer import AppDiscoverer
        discovered = AppDiscoverer().find(mapped_entity, limit=1, min_score=0.85)
        if discovered:
            m = discovered[0]
            if m["kind"] == "configured":
                return {"intent": "step", "step": {"action": "open_app", "target": m["target"]}}
            return {
                "intent": "step",
                "step": {
                    "action": "open_discovered_app",
                    "name": m["name"],
                    "kind": m["kind"],
                    "target": m["target"],
                },
            }
    content_triggers = (
        "en mis archivos", "por contenido", "que hable de", "que diga",
        "que contenga", "que tenga", "con el texto", "con el numero", "donde dice",
    )
    if mode == "search" and any(k in stripped for k in content_triggers):
        stop_content = {
            "que", "contenido", "contenga", "tenga", "hable", "diga", "donde", "dice",
            "sobre", "archivos", "con", "numero", "texto", "palabra",
        }
        content_q = " ".join(
            w for w in remaining if w not in FILLER_WORDS and w not in stop_content
        ).strip()
        if content_q:
            return {"intent": "step", "step": {"action": "search_content", "query": content_q}}
    # 7. Búsqueda dinámica en FileFinder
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

    open_best = mode != "search"
    if item_type is None and open_best:
        words_list = query.split()
        if len(words_list) > 5 or len(set(words_list)) <= max(1, len(words_list) // 3):
            return None
        return {"intent": "open_any", "query": query}

    return {
        "intent": "search",
        "query": query,
        "item_type": item_type,
        "extension": extension,
        "open_best": open_best,
    }