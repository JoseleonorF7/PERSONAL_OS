import re
from pathlib import Path

from shared.json_utils import load_json
from shared.normalization import normalize_text
from tools.browser import BrowserTool
from voice.entity_resolver import (
    CONCEPT_SYNONYMS,
    apply_synonym as _apply_synonym,
    match_key as _match_key,
    resolve_context_or_preference,
    resolve_file_or_folder_search,
    resolve_open_entity,
    resolve_unknown_bare_mode,
)
from voice.language_engine import LanguageEngine
from voice.lexicon import (
    CLOSE_VERBS,
    CONTEXT_QUERIES,
    EXTENSION_KEYWORDS,
    FILLER_WORDS,
    LEAD_IN_PHRASES,
    MULTI_STEP_CONNECTORS,
    OPEN_VERBS,
    RAW_PATH_RE,
    SEARCH_VERBS,
    UNSAFE_OR_SYSTEM_TERMS,
    detect_intent_and_rest as _detect_intent_and_rest,
    strip_lead_ins as _strip_lead_ins,
)
from voice.web_intent_parser import parse_web_intent

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
COMMANDS_FILE = CONFIG_DIR / "commands.json"
SETTINGS_FILE = CONFIG_DIR / "settings.json"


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


def interpret_instruction(
    text: str,
    settings: dict | None = None,
    catalog: dict | None = None,
) -> dict | None:
    settings = settings or load_json(SETTINGS_FILE)
    catalog = catalog or load_json(COMMANDS_FILE)

    lang = LanguageEngine()
    web_stripped, stripped = lang.preprocess(text)

    if not stripped or (set(stripped.split()) & UNSAFE_OR_SYSTEM_TERMS):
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
        m_name = re.search(r"\bcomo\s+([a-z0-9_.-]+\.[a-z0-9]+)\b", web_stripped)
        step_save = {"action": "save_code"}
        if m_name:
            step_save["filename"] = m_name.group(1)
        return {"intent": "step", "step": step_save}

    if re.search(
        r"^(?:ejecuta|corre|lanza|prueba)\s+(?:el\s+)?(?:ultimo\s+)?(?:script|codigo)(?:\s+(?:guardado|anterior|de\s+python))?$",
        stripped,
    ):
        return {"intent": "step", "step": {"action": "run_workspace_script"}}

    web_intent = parse_web_intent(web_stripped, settings, normalize_text)
    if web_intent:
        return web_intent

    padded = f" {stripped} "
    if any(conn in padded for conn in MULTI_STEP_CONNECTORS) and len(stripped.split()) >= 4:
        return None

    if stripped in {"cierra lo que abriste", "libera recursos", "limpia memoria", "modo ligero", "cierra todo lo abierto"}:
        return {"intent": "step", "step": {"action": "cleanup_resources", "mode": "all"}}

    if stripped in {"cierra la ultima ventana", "cierra lo anterior", "ya termine"}:
        return {"intent": "step", "step": {"action": "cleanup_resources", "mode": "last"}}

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
            return {"intent": "step", "step": {"action": "open_browser", "profile": matched_prof["directory"]}}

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
        mode, direct_cmd = resolve_unknown_bare_mode(remaining, settings, catalog)
        if direct_cmd:
            return direct_cmd
        if mode == "unknown":
            return None

    raw_entity = " ".join(w for w in remaining if w not in FILLER_WORDS).strip()

    ctx_or_pref = resolve_context_or_preference(mode, remaining, raw_entity, settings)
    if ctx_or_pref:
        return ctx_or_pref

    if not raw_entity:
        return None

    mapped_entity = _apply_synonym(raw_entity)

    if mode == "close":
        proc_target = _match_key(raw_entity, settings.get("processes", {})) or mapped_entity
        return {"intent": "step", "step": {"action": "close_process", "target": proc_target}}

    if mode == "open":
        resolved_open = resolve_open_entity(raw_entity, mapped_entity, settings, catalog)
        if resolved_open:
            return resolved_open

    return resolve_file_or_folder_search(mode, remaining, stripped)