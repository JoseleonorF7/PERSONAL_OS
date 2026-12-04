from shared.matching import find_best_key, sequence_score
from shared.normalization import normalize_text
from voice.lexicon import EXTENSION_KEYWORDS, FILLER_WORDS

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


def apply_synonym(phrase: str) -> str:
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


def match_key(target_phrase: str, section: dict, strip_suffixes: tuple = ()) -> str | None:
    """Wrapper using shared.find_best_key for consistency."""
    return find_best_key(target_phrase, section, normalize_text, strip_suffixes, 0.80)


def resolve_unknown_bare_mode(remaining: list[str], settings: dict, catalog: dict) -> tuple[str, dict | None]:
    bare = " ".join(w for w in remaining if w not in FILLER_WORDS).strip()
    if not bare:
        return "unknown", None
    mapped_bare = apply_synonym(bare)
    if mapped_bare in catalog.get("commands", {}):
        return "unknown", {"intent": "command", "command_id": mapped_bare}
    if (
        match_key(bare, settings.get("applications", {}))
        or match_key(bare, settings.get("resources", {}))
        or match_key(bare, settings.get("projects", {}))
        or match_key(bare, settings.get("files", {}), strip_suffixes=("pdf", "txt", "docx", "doc", "xlsx"))
    ):
        return "open", None

    from tools.app_discoverer import AppDiscoverer
    if AppDiscoverer().find(mapped_bare, limit=1, min_score=0.85):
        return "open", None
    return "unknown", None


def resolve_context_or_preference(
    mode: str,
    remaining: list[str],
    raw_entity: str,
    settings: dict,
) -> dict | None:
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
        proj_key = match_key(proj_query, settings.get("projects", {})) or proj_query
        return {"intent": "step", "step": {"action": "open_project", "query": proj_key}}

    if mode == "close" and (
        raw_entity in {"eso", "ultima", "ultimo"}
        or set(remaining) <= {"la", "el", "ultima", "ultimo", "aplicacion", "app", "eso"}
    ):
        return {"intent": "context", "target_type": "last_app_close"}

    if not raw_entity:
        return None

    if raw_entity in {"editor", "editor de codigo"}:
        action = "close_process" if mode == "close" else "open_app"
        return {"intent": "preference", "pref_key": "preferred_editor", "action": action}

    if raw_entity in {"navegador", "browser"}:
        action = "close_process" if mode == "close" else "open_app"
        return {"intent": "preference", "pref_key": "preferred_browser", "action": action}

    return None


def resolve_open_entity(
    raw_entity: str,
    mapped_entity: str,
    settings: dict,
    catalog: dict,
) -> dict | None:
    if mapped_entity in catalog.get("commands", {}):
        return {"intent": "command", "command_id": mapped_entity}

    app_key = match_key(raw_entity, settings.get("applications", {}))
    if app_key:
        return {"intent": "step", "step": {"action": "open_app", "target": app_key}}

    res_key = match_key(raw_entity, settings.get("resources", {}))
    if res_key:
        return {"intent": "step", "step": {"action": "open_resource", "target": res_key}}

    proj_key = match_key(raw_entity, settings.get("projects", {}))
    if proj_key:
        return {"intent": "step", "step": {"action": "open_project", "query": proj_key}}

    file_key = match_key(
        raw_entity,
        settings.get("files", {}),
        strip_suffixes=("pdf", "txt", "docx", "doc", "xlsx"),
    )
    if file_key:
        return {"intent": "step", "step": {"action": "open_file", "target": file_key}}

    script_key = match_key(raw_entity, settings.get("scripts", {}))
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
    return None


def resolve_file_or_folder_search(mode: str, remaining: list[str], stripped: str) -> dict | None:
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