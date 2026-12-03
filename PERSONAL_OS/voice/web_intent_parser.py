import re
from tools.browser import BrowserTool
from tools.web_tools import WebTools


def _extract_profile_anywhere(text_seg: str, settings: dict) -> tuple[str, str]:
    m = re.search(
        r"\s*(?:con\s+el\s+perfil\s+(?:de\s+)?|en\s+el\s+perfil\s+(?:de\s+)?|en\s+perfil\s+)([a-z0-9._-]+)",
        text_seg,
    )
    if not m:
        return text_seg.strip(), ""
    matched = BrowserTool(settings).find_profile(m.group(1).strip())
    if matched:
        cleaned = (text_seg[:m.start()] + " " + text_seg[m.end():]).strip()
        return cleaned, matched["directory"]
    return text_seg.strip(), ""


def parse_web_intent(stripped: str, settings: dict, normalize_fn) -> dict | None:
    # 1. Seguimiento: "preguntale que es docker" (no captura "dile a <sitio>")
    m_followup = re.match(r"^(?:pregunta|preguntale|dile|busca\s+ahi)(?:\s+que)?\s+(.+)$", stripped)
    if m_followup and not re.match(r"^(?:pregunta|preguntale|dile)\s+a\s+", stripped):
        return {"intent": "context", "target_type": "ask_last_site", "prompt": m_followup.group(1).strip()}

    web_sites = WebTools(settings).load_sites()
    site_names = []
    for s_key, s_cfg in web_sites.items():
        site_names.append(normalize_fn(s_key))
        site_names.extend(normalize_fn(a) for a in s_cfg.get("aliases", []))
    site_names = sorted({n for n in site_names if n}, key=len, reverse=True)

    if not site_names:
        return None

    sites_pat = "|".join(re.escape(n) for n in site_names)

    # 2. "busca <X> en <sitio>" o "busca en <sitio> <X>"
    m_ws = re.match(
        rf"^(?:busca|buscame|consulta|investiga|pon|ponme|ver)\s+(.+?)\s+en\s+({sites_pat})(?:\s+(.+))?$",
        stripped,
    ) or re.match(
        rf"^(?:busca|buscame|consulta|investiga)\s+en\s+({sites_pat})\s+(.+)$",
        stripped,
    )
    if m_ws:
        g1, g2 = m_ws.group(1).strip(), m_ws.group(2).strip()
        if g1 in site_names:
            site_q, raw_q = g1, g2
        else:
            site_q, raw_q = g2, f"{g1} {m_ws.group(3) or ''}".strip()
        q_clean, prof = _extract_profile_anywhere(raw_q, settings)
        return {
            "intent": "step",
            "step": {"action": "open_web", "site": site_q, "query": q_clean, **({"profile": prof} if prof else {})},
        }

    # 3. "preguntale/dile a <sitio> <texto>"
    m_ask = re.match(rf"^(?:pregunta|preguntale|dile)\s+a\s+({sites_pat})(?:\s+(?:sobre|que))?\s+(.+)$", stripped)
    if m_ask:
        prompt_clean, prof = _extract_profile_anywhere(m_ask.group(2).strip(), settings)
        return {
            "intent": "step",
            "step": {"action": "open_web", "site": m_ask.group(1), "prompt": prompt_clean, **({"profile": prof} if prof else {})},
        }

    # 4. "abre <sitio> [con el perfil X] [y preguntale/busca/dile Y]"
    m_open_site = re.match(rf"^(?:abre|inicia|entra\s+a)\s+({sites_pat})(.*)$", stripped)
    if m_open_site:
        site_q = m_open_site.group(1)
        rest_s = m_open_site.group(2).strip()
        prompt_txt = ""
        m_tail = re.search(
            r"\s+(?:y\s+)?(?:pregunta|preguntale|busca|buscame|dile|escribe)(?:\s+que)?\s+(.+)$",
            rest_s,
        )
        if m_tail:
            prompt_txt = m_tail.group(1).strip()
            rest_s = rest_s[:m_tail.start()].strip()
        _, prof = _extract_profile_anywhere(rest_s, settings)
        step = {"action": "open_web", "site": site_q}
        if prompt_txt:
            step["prompt"] = prompt_txt
        if prof:
            step["profile"] = prof
        return {"intent": "step", "step": step}

    return None