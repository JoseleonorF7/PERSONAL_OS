from shared.matching import find_best_key, sequence_score
from shared.normalization import normalize_text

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