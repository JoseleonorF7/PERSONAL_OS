import re
from shared.matching import sequence_score
from tools.browser import BrowserTool
from tools.web_tools import WebTools
from voice.language_engine import LanguageEngine

WEB_VERBS = (
    "busca", "buscame", "consulta", "investiga", "averigua",
    "explicame", "dime", "pregunta", "preguntale", "preguntar",
    "abre", "entra", "cierra",
)


def _fix_leading_typo(text: str) -> str:
    words = text.split()
    if not words:
        return text
    first = words[0]
    if first in WEB_VERBS or first in {"dame", "dale", "haz", "hazme", "pon", "crea"}:
        return text
    best_v, best_s = None, 0.0
    for v in WEB_VERBS:
        s = sequence_score(first, v)
        if s > best_s:
            best_s, best_v = s, v
    if best_v and best_s >= 0.72:
        words[0] = best_v
    return " ".join(words)


def _fuzzy_match_site(candidate: str, web_sites: dict, normalize_fn) -> str | None:
    cand = normalize_fn(candidate)
    if not cand or len(cand) < 2:
        return None
    best_site, best_score = None, 0.0
    for s_key, s_cfg in web_sites.items():
        for raw_name in [s_key, *s_cfg.get("aliases", [])]:
            name_norm = normalize_fn(raw_name)
            if cand == name_norm:
                return s_key
            score = sequence_score(cand, name_norm)
            if len(cand) >= 4 and abs(len(cand) - len(name_norm)) <= 1 and score >= 0.65:
                if sorted(cand) == sorted(name_norm):
                    score = max(score, 0.92)
            if score > best_score:
                best_score, best_site = score, s_key
    return best_site if best_score >= 0.76 else None


def _extract_profile_anywhere(text_seg: str, settings: dict) -> tuple[str, str]:
    m = re.search(
        r"\s*(?:(?:entres|entra|ve|abre|usa)\s+a\s+|(?:desde|con|en|usando)\s+)?(?:el\s+|la\s+|mi\s+)?perfi[a-z]*(?:\s+(?:de|del|para|e))?\s+([a-z0-9._-]+)(?:\s+y\b)?",
        text_seg,
    )
    if not m:
        return text_seg.strip(), ""
    matched = BrowserTool(settings).find_profile(m.group(1).strip())
    if matched:
        cleaned = (text_seg[: m.start()] + " " + text_seg[m.end() :]).strip()
        cleaned = re.sub(r"^(?:y|e)\s+", "", " ".join(cleaned.split())).strip()
        return cleaned, matched["directory"]
    return text_seg.strip(), ""


def parse_web_intent(stripped: str, settings: dict, normalize_fn) -> dict | None:
    lang = LanguageEngine()
    rules = lang.load_rules()
    defaults = rules.get("defaults", {})
    default_search_site = defaults.get("web_search_site", "google")

    # 1. Cierre de SOLO la pestaña abierta por el asistente vs TODO el perfil
    if lang.matches_trigger_group(stripped, "close_tab"):
        return {"intent": "step", "step": {"action": "close_tab"}}

    m_close_prof = re.match(
        r"^(?:cierra|cerrar|termina|mata|quita)\s+(?:(?:la\s+cuenta\s+de\s+google\s+(?:con|de)\s+)|(?:el\s+|la\s+ventan[a-z]*\s+de[l]?\s+)?)(?:el\s+|mi\s+)?perfi[a-z]*(?:\s+(?:de|del))?\s+([a-z0-9._-]+)$",
        stripped,
    )
    if m_close_prof:
        matched = BrowserTool(settings).find_profile(m_close_prof.group(1).strip())
        if matched:
            return {"intent": "step", "step": {"action": "close_profile", "profile": matched["directory"]}}

    # 2. Extraer perfil primero de cualquier parte y corregir verbo inicial
    clean_text, global_prof = _extract_profile_anywhere(stripped, settings)
    clean_text = _fix_leading_typo(clean_text)
    prof_extra = {"profile": global_prof} if global_prof else {}

    web_sites = WebTools(settings).load_sites()
    site_names = sorted(
        {normalize_fn(n) for k, cfg in web_sites.items() for n in [k, *cfg.get("aliases", [])] if normalize_fn(n)},
        key=len,
        reverse=True,
    )

    # 3. Acción sobre página abierta o lectura de página
    m_page_act = re.match(r"^(?:en\s+(?:esta|la)\s+pagina\s+|en\s+la\s+web\s+)(.+)$", clean_text)
    if m_page_act:
        return {"intent": "step", "step": {"action": "web_act", "goal": m_page_act.group(1).strip(), **prof_extra}}
    if clean_text in {"lee esta pagina", "resumeme esta pagina", "que dice esta pagina", "resume la pagina"}:
        return {"intent": "step", "step": {"action": "web_act", "goal": "leer y resumir página", "mode": "read_page", **prof_extra}}

    # 4. Seguimientos de profundización ("no te limites a eso", "profundiza", "busca mas informacion")
    if lang.matches_trigger_group(clean_text, "web_followup"):
        return {"intent": "context", "target_type": "ask_last_site", "prompt": clean_text}

    # 5. "... segun <sitio>"
    m_segun = re.match(
        r"^(?:(?:busca|buscame|consulta|investiga|averigua|explicame|dime|pregunta|preguntale)\s+(?:sobre\s+)?)?(.+?)\s+segun\s+(\S+)$",
        clean_text,
    )
    if m_segun:
        matched_site = _fuzzy_match_site(m_segun.group(2), web_sites, normalize_fn)
        if matched_site:
            return {"intent": "step", "step": {"action": "open_web", "site": matched_site, "prompt": m_segun.group(1).strip(), **prof_extra}}

    # 6. Dominio explícito ("entra a wikipedia.org y busca inteligencia artificial")
    m_domain = re.match(
        r"^(?:abre|entra\s+a|ve\s+a|navega\s+a)\s+([a-z0-9-]+\.[a-z]{2,}(?:/\S*)?)(?:\s+(?:y\s+)?(.+))?$",
        clean_text,
    )
    if m_domain:
        url = f"https://{m_domain.group(1).strip()}"
        tail = (m_domain.group(2) or "").strip()
        if tail:
            return {"intent": "step", "step": {"action": "web_act", "url": url, "goal": tail, "prompt": tail, **prof_extra}}
        return {"intent": "step", "step": {"action": "open_web", "url": url, **prof_extra}}

    if site_names:
        sites_pat = "|".join(re.escape(n) for n in site_names)

        # 7. "preguntale/dile/consulta [a] <ia> <texto>"
        m_ask = re.match(r"^(?:pregunta|preguntale|dile|consulta|preguntar)\s+(?:a\s+)?(\S+)(?:\s+(?:sobre|que))?\s+(.+)$", clean_text)
        if m_ask:
            cand = m_ask.group(1)
            if cand in {"ia", "asistente"}:
                cand = defaults.get("web_ai_site", "chatgpt")
            matched_site = _fuzzy_match_site(cand, web_sites, normalize_fn)
            if matched_site:
                return {"intent": "step", "step": {"action": "open_web", "site": matched_site, "prompt": m_ask.group(2).strip(), **prof_extra}}

        # 8. "busca/consulta/investiga <X> en <sitio>" o "en <sitio> <X>"
        m_ws = re.match(
            rf"^(?:busca|buscame|consulta|investiga|averigua|pon|ponme|ver)\s+(.+?)\s+en\s+({sites_pat})(?:\s+(.+))?$",
            clean_text,
        ) or re.match(
            rf"^(?:busca|buscame|consulta|investiga|averigua)\s+en\s+({sites_pat})\s+(.+)$",
            clean_text,
        )
        if m_ws:
            g1, g2 = m_ws.group(1).strip(), m_ws.group(2).strip()
            site_q, raw_q = (g1, g2) if g1 in site_names else (g2, f"{g1} {m_ws.group(3) or ''}".strip())
            return {"intent": "step", "step": {"action": "open_web", "site": site_q, "query": raw_q, "read_result": True, **prof_extra}}

        # 8.5 Fuzzy sitio ("busca en goglge...", "busca ... en chagpt")
        m_ws_fuzzy = re.match(r"^(?:busca|buscame|consulta|investiga|averigua)\s+en\s+(\S+)\s+(.+)$", clean_text)
        if m_ws_fuzzy:
            matched_site = _fuzzy_match_site(m_ws_fuzzy.group(1), web_sites, normalize_fn)
            if matched_site:
                return {"intent": "step", "step": {"action": "open_web", "site": matched_site, "query": m_ws_fuzzy.group(2).strip(), "read_result": True, **prof_extra}}
        m_ws_fuzzy_tail = re.match(r"^(?:busca|buscame|consulta|investiga|averigua|pon|ponme|ver)\s+(.+?)\s+en\s+(\S+)$", clean_text)
        if m_ws_fuzzy_tail:
            matched_site = _fuzzy_match_site(m_ws_fuzzy_tail.group(2), web_sites, normalize_fn)
            if matched_site:
                return {"intent": "step", "step": {"action": "open_web", "site": matched_site, "query": m_ws_fuzzy_tail.group(1).strip(), "read_result": True, **prof_extra}}

        # 9. "abre <sitio> [y preguntale/busca Y]"
        m_open_site = re.match(rf"^(?:abre|inicia|entra\s+a)\s+({sites_pat})(.*)$", clean_text)
        if m_open_site:
            site_q = m_open_site.group(1)
            rest_s = m_open_site.group(2).strip()
            prompt_txt = ""
            m_tail = re.search(r"^(?:y\s+)?(?:pregunta|preguntale|busca|buscame|dile|escribe)(?:\s+que)?\s+(.+)$", rest_s)
            if m_tail:
                prompt_txt = m_tail.group(1).strip()
            step = {"action": "open_web", "site": site_q, **prof_extra}
            if prompt_txt:
                step["prompt"] = prompt_txt
            return {"intent": "step", "step": step}

    # 10. Seguimiento directo ("preguntale que es docker")
    m_followup = re.match(r"^(?:pregunta|preguntale|dile|busca\s+ahi)(?!\s+a\s+)(?:\s+que)?\s+(.+)$", clean_text)
    if m_followup:
        return {"intent": "context", "target_type": "ask_last_site", "prompt": m_followup.group(1).strip()}
    
    # 11. Pregunta/investigación abierta SIN nombrar sitio -> Google por defecto (si NO habla de archivos locales)
    if not lang.is_local_target(clean_text):
        trig_inv = lang.matches_trigger_group(clean_text, "web_investigate")
        trig_exp = lang.matches_trigger_group(clean_text, "web_explain")
        if trig_inv or trig_exp:
            # Si empezó con "consulta / averigua / investiga", quita solo ese verbo introductorio; si empezó con "que es / como funciona", déjalo entero
            query_q = clean_text
            if trig_inv and trig_inv in {"investiga", "investiga bien", "averigua", "consulta", "comprueba", "verifica", "examina", "analiza", "indaga", "quiero saber"}:
                query_q = clean_text[len(trig_inv):].strip() or clean_text
            elif trig_exp and trig_exp in {"explicame", "dime", "hablame de"}:
                query_q = clean_text[len(trig_exp):].strip() or clean_text
            return {
                "intent": "step",
                "step": {"action": "open_web", "site": default_search_site, "query": query_q, "read_result": True, **prof_extra},
            }

    return None