import re
from shared.matching import sequence_score
from tools.browser import BrowserTool
from tools.web_tools import WebTools

WEB_VERBS = (
    "busca", "buscame", "busques", "busces", "consulta", "investiga", "averigua",
    "explicame", "dime", "pregunta", "preguntale", "preguntar", "preguntes",
    "abre", "entra", "entres",
)


def _fix_leading_typo(text: str) -> str:
    words = text.split()
    if not words:
        return text
    first = words[0]
    if first in WEB_VERBS:
        return text
    best_v = None
    best_s = 0.0
    for v in WEB_VERBS:
        s = sequence_score(first, v)
        if s > best_s:
            best_s = s
            best_v = v
    if best_v and best_s >= 0.70:
        words[0] = best_v
    return " ".join(words)


def _fuzzy_match_site(candidate: str, web_sites: dict, normalize_fn) -> str | None:
    cand = normalize_fn(candidate)
    if not cand or len(cand) < 2:
        return None
    best_site = None
    best_score = 0.0
    for s_key, s_cfg in web_sites.items():
        names = [s_key, *s_cfg.get("aliases", [])]
        for raw_name in names:
            name_norm = normalize_fn(raw_name)
            if cand == name_norm:
                return s_key
            score = sequence_score(cand, name_norm)
            if score > best_score:
                best_score = score
                best_site = s_key
    return best_site if best_score >= 0.78 else None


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
    # 0. Extraer perfil primero de cualquier parte de la frase + limpiar typos iniciales
    clean_text, global_prof = _extract_profile_anywhere(stripped, settings)
    clean_text = _fix_leading_typo(clean_text)

    web_sites = WebTools(settings).load_sites()
    site_names = []
    for s_key, s_cfg in web_sites.items():
        site_names.append(normalize_fn(s_key))
        site_names.extend(normalize_fn(a) for a in s_cfg.get("aliases", []))
    site_names = sorted({n for n in site_names if n}, key=len, reverse=True)
    prof_extra = {"profile": global_prof} if global_prof else {}

    # 1. Acción sobre página abierta actual (sin reglas fijas)
    m_page_act = re.match(
        r"^(?:en\s+(?:esta|la)\s+pagina\s+|en\s+la\s+web\s+)(.+)$",
        clean_text,
    )
    if m_page_act:
        return {
            "intent": "step",
            "step": {"action": "web_act", "goal": m_page_act.group(1).strip(), **prof_extra},
        }
    if clean_text in {"lee esta pagina", "resumeme esta pagina", "que dice esta pagina", "resume la pagina"}:
        return {
            "intent": "step",
            "step": {"action": "web_act", "goal": "leer y resumir página", "mode": "read_page", **prof_extra},
        }

    # 2. Patrón "... segun <sitio>" (ej: "bucar en el perfil de studen que es Dios segun chatgpt")
    m_segun = re.match(
        r"^(?:(?:busca|buscame|consulta|investiga|averigua|explicame|dime|pregunta|preguntale)\s+(?:sobre\s+)?)?(.+?)\s+segun\s+(\S+)$",
        clean_text,
    )
    if m_segun:
        matched_site = _fuzzy_match_site(m_segun.group(2), web_sites, normalize_fn)
        if matched_site:
            return {
                "intent": "step",
                "step": {"action": "open_web", "site": matched_site, "prompt": m_segun.group(1).strip(), **prof_extra},
            }

    # 3. Cualquier dominio explícito con acción (ej: "entra a wikipedia.org y busca inteligencia artificial")
    m_domain = re.match(
        r"^(?:abre|entra\s+a|ve\s+a|navega\s+a)\s+([a-z0-9-]+\.[a-z]{2,}(?:/\S*)?)(?:\s+(?:y\s+)?(.+))?$",
        clean_text,
    )
    if m_domain:
        dom = m_domain.group(1).strip()
        tail = (m_domain.group(2) or "").strip()
        url = f"https://{dom}"
        if tail:
            return {
                "intent": "step",
                "step": {"action": "web_act", "url": url, "goal": tail, "prompt": tail, **prof_extra},
            }
        return {"intent": "step", "step": {"action": "open_web", "url": url, **prof_extra}}

    if site_names:
        sites_pat = "|".join(re.escape(n) for n in site_names)

        # 4. "preguntale/dile/consulta a <sitio> <texto>"
        m_ask_ia = re.match(
            r"^(?:pregunta|preguntale|dile|consulta|preguntar)\s+(?:a\s+)?(gemini|chatgpt|claude|perplexity|ia|asistente)\s+(.+)$",
            clean_text,
        )
        if m_ask_ia:
            target_ia = m_ask_ia.group(1)
            if target_ia in {"ia", "asistente"}:
                target_ia = "gemini"
            return {
                "intent": "step",
                "step": {"action": "open_web", "site": target_ia, "prompt": m_ask_ia.group(2).strip(), **prof_extra},
            }

        m_ask = re.match(r"^(?:pregunta|preguntale|dile|consulta)\s+a\s+(\S+)(?:\s+(?:sobre|que))?\s+(.+)$", clean_text)
        if m_ask:
            matched_site = _fuzzy_match_site(m_ask.group(1), web_sites, normalize_fn)
            if matched_site:
                return {
                    "intent": "step",
                    "step": {"action": "open_web", "site": matched_site, "prompt": m_ask.group(2).strip(), **prof_extra},
                }

        # 5. "busca <X> en <sitio>" o "busca en <sitio> <X>"
        m_ws = re.match(
            rf"^(?:busca|buscame|consulta|investiga|averigua|pon|ponme|ver)\s+(.+?)\s+en\s+({sites_pat})(?:\s+(.+))?$",
            clean_text,
        ) or re.match(
            rf"^(?:busca|buscame|consulta|investiga|averigua)\s+en\s+({sites_pat})\s+(.+)$",
            clean_text,
        )
        if m_ws:
            g1, g2 = m_ws.group(1).strip(), m_ws.group(2).strip()
            if g1 in site_names:
                site_q, raw_q = g1, g2
            else:
                site_q, raw_q = g2, f"{g1} {m_ws.group(3) or ''}".strip()
            return {
                "intent": "step",
                "step": {"action": "open_web", "site": site_q, "query": raw_q, **prof_extra},
            }

        # 5.5 Fuzzy: "busca en gogoogle juegos y8" o "busca juegos y8 en gogoogle"
        m_ws_fuzzy = re.match(r"^(?:busca|buscame|consulta|investiga|averigua)\s+en\s+(\S+)\s+(.+)$", clean_text)
        if m_ws_fuzzy:
            matched_site = _fuzzy_match_site(m_ws_fuzzy.group(1), web_sites, normalize_fn)
            if matched_site:
                return {
                    "intent": "step",
                    "step": {"action": "open_web", "site": matched_site, "query": m_ws_fuzzy.group(2).strip(), **prof_extra},
                }
        m_ws_fuzzy_tail = re.match(r"^(?:busca|buscame|consulta|investiga|averigua|pon|ponme|ver)\s+(.+?)\s+en\s+(\S+)$", clean_text)
        if m_ws_fuzzy_tail:
            matched_site = _fuzzy_match_site(m_ws_fuzzy_tail.group(2), web_sites, normalize_fn)
            if matched_site:
                return {
                    "intent": "step",
                    "step": {"action": "open_web", "site": matched_site, "query": m_ws_fuzzy_tail.group(1).strip(), **prof_extra},
                }

        # 6. "abre <sitio> [y preguntale/busca/dile Y]"
        m_open_site = re.match(rf"^(?:abre|inicia|entra\s+a)\s+({sites_pat})(.*)$", clean_text)
        if m_open_site:
            site_q = m_open_site.group(1)
            rest_s = m_open_site.group(2).strip()
            prompt_txt = ""
            m_tail = re.search(
                r"^(?:y\s+)?(?:pregunta|preguntale|busca|buscame|dile|escribe)(?:\s+que)?\s+(.+)$",
                rest_s,
            )
            if m_tail:
                prompt_txt = m_tail.group(1).strip()
            step = {"action": "open_web", "site": site_q, **prof_extra}
            if prompt_txt:
                step["prompt"] = prompt_txt
            return {"intent": "step", "step": step}

    # 7. Seguimiento al último sitio abierto ("preguntale que es docker")
    m_followup = re.match(r"^(?:pregunta|preguntale|dile|busca\s+ahi)(?:\s+que)?\s+(.+)$", clean_text)
    if m_followup:
        return {
            "intent": "context",
            "target_type": "ask_last_site",
            "prompt": m_followup.group(1).strip(),
        }

    return None