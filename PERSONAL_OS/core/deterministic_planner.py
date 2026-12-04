import re

from voice.voice_listener import (
    CLOSE_VERBS,
    OPEN_VERBS,
    SEARCH_VERBS,
    interpret_instruction,
    normalize_text,
)

SPLIT_CONNECTOR_RE = re.compile(
    r"\s*(?:,|(?:\s+y\s+(?:despu[eé]s|luego)\s+)|(?:\s+(?:despu[eé]s|luego)\s+)|(?:\s+y\s+))\s*",
    flags=re.IGNORECASE,
)


def expand_command_to_steps(command_id: str, catalog: dict) -> list[dict]:
    command = catalog.get("commands", {}).get(command_id)
    if not command:
        raise ValueError(f"Comando no registrado: {command_id}")
    if command.get("action") == "sequence":
        steps = []
        for sub_id in command.get("steps", []):
            steps.extend(
                expand_command_to_steps(sub_id, catalog)
                if isinstance(sub_id, str)
                else [sub_id]
            )
        return steps
    return [command]


def try_deterministic_plan(
    phrase: str,
    settings: dict,
    catalog: dict,
    resolver,
    context,
) -> list[dict] | None:
    norm_full = normalize_text(phrase)
    if not norm_full:
        return None

    for ws_key in settings.get("workspaces", {}):
        ws_norm = normalize_text(ws_key)
        if norm_full == ws_norm or norm_full.endswith(f" {ws_norm}"):
            if any(w in norm_full.split() for w in ("prepara", "abre", "inicia", "activa", "entorno", "modo")):
                return resolver.resolve_open_target(ws_key, settings)

    raw_parts = [p.strip() for p in SPLIT_CONNECTOR_RE.split(phrase) if p.strip()]
    parts = [normalize_text(p) for p in raw_parts if normalize_text(p)]
    if len(parts) <= 1:
        return None

    first_words = parts[0].split()
    inherited_verb = (
        first_words[0]
        if first_words and first_words[0] in (OPEN_VERBS | CLOSE_VERBS | SEARCH_VERBS)
        else ""
    )

    steps: list[dict] = []
    for idx, part in enumerate(parts):
        parsed = interpret_instruction(part, settings=settings, catalog=catalog)
        if (not parsed or parsed.get("intent") in {"open_any", "search"}) and idx > 0 and inherited_verb:
            part_first = part.split()[0]
            if part_first not in (OPEN_VERBS | CLOSE_VERBS | SEARCH_VERBS):
                parsed = interpret_instruction(f"{inherited_verb} {part}", settings=settings, catalog=catalog)

        if (
            parsed
            and parsed.get("intent") == "search"
            and steps
            and steps[-1].get("action") == "open_browser"
            and not parsed.get("item_type")
            and not parsed.get("extension")
        ):
            steps.append({"action": "open_web", "site": "google", "query": parsed["query"]})
            continue

        if not parsed or parsed.get("intent") not in {"command", "step", "preference"}:
            return None

        resolved = context.resolve(parsed, settings=settings)
        if not resolved:
            return None
        if resolved["intent"] == "command":
            steps.extend(expand_command_to_steps(resolved["command_id"], catalog))
        elif resolved["intent"] == "step":
            steps.append(resolved["step"])
        else:
            return None

    merged_steps: list[dict] = []
    i = 0
    while i < len(steps):
        curr = steps[i]
        nxt = steps[i + 1] if i + 1 < len(steps) else None
        if (
            curr.get("action") == "open_browser"
            and curr.get("profile")
            and not curr.get("url")
            and nxt
            and nxt.get("action") == "open_web"
            and not nxt.get("profile")
        ):
            merged_steps.append({**nxt, "profile": curr["profile"]})
            i += 2
            continue
        merged_steps.append(curr)
        i += 1

    return merged_steps