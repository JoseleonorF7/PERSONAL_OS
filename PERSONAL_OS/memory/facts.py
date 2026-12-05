import re
import uuid
from datetime import datetime
from pathlib import Path

from shared.json_utils import atomic_write_json, load_json
from shared.matching import sequence_score
from shared.normalization import normalize_text

STOPWORDS_ES = {
    "a", "al", "algo", "ante", "con", "como", "cual", "cuando", "de", "del",
    "donde", "el", "ella", "en", "entre", "era", "es", "esa", "ese", "eso",
    "esta", "este", "esto", "fue", "ha", "hay", "la", "las", "le", "les",
    "lo", "los", "me", "mi", "mis", "mucho", "muy", "no", "nos", "o", "para",
    "pero", "por", "porque", "que", "quien", "se", "si", "sin", "sobre", "su",
    "sus", "te", "ti", "tu", "tus", "un", "una", "uno", "unos", "y", "ya", "yo",
}


def _extract_tokens(text: str) -> list[str]:
    words = normalize_text(text).split()
    return [w for w in words if len(w) >= 2 and w not in STOPWORDS_ES]


def _infer_category(norm_text: str) -> str:
    if any(k in norm_text for k in ("me llamo", "mi nombre", "soy ", "estudio ", "trabajo ", "vivo en")):
        return "perfil"
    if any(k in norm_text for k in ("prefiero", "me gusta", "siempre uso", "mi editor", "mi lenguaje")):
        return "preferencia"
    return "general"


class FactsMemory:
    MAX_FACTS = 200

    def __init__(self, file_path: Path):
        self.file_path = file_path
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.is_file():
            self._save({"facts": []})

    def _load(self) -> dict:
        data = load_json(self.file_path, {"facts": []})
        if isinstance(data, dict) and isinstance(data.get("facts"), list):
            return data
        return {"facts": []}

    def _save(self, data: dict) -> None:
        atomic_write_json(self.file_path, data, indent=4, ensure_ascii=False)

    def add_fact(self, text: str, category: str = "") -> dict:
        clean = re.sub(r"\s+", " ", (text or "").strip()).rstrip(".")
        norm = normalize_text(clean)
        if not norm:
            raise ValueError("El recuerdo no puede estar vacío.")

        data = self._load()
        facts = data["facts"]
        now = datetime.now().isoformat(timespec="seconds")

        for item in facts:
            if item.get("norm") == norm or sequence_score(norm, item.get("norm", "")) >= 0.90:
                item["text"] = clean
                item["norm"] = norm
                item["tokens"] = _extract_tokens(clean)
                item["updated_at"] = now
                self._save(data)
                return item

        entry = {
            "id": uuid.uuid4().hex[:8],
            "text": clean,
            "norm": norm,
            "tokens": _extract_tokens(clean),
            "category": category or _infer_category(norm),
            "created_at": now,
            "updated_at": now,
            "uses": 0,
        }
        facts.append(entry)
        if len(facts) > self.MAX_FACTS:
            facts[:] = facts[-self.MAX_FACTS:]
        self._save(data)
        return entry

    def search(self, query: str, limit: int = 4, include_profile: bool = True) -> list[dict]:
        facts = self._load().get("facts", [])
        if not facts:
            return []

        q_tokens = set(_extract_tokens(query))
        scored: list[tuple[float, dict]] = []

        for idx, item in enumerate(facts):
            f_tokens = set(item.get("tokens") or _extract_tokens(item.get("text", "")))
            overlap = len(q_tokens & f_tokens)
            score = (overlap / max(1, len(q_tokens))) if overlap else 0.0
            if include_profile and item.get("category") == "perfil":
                score += 0.15
            if score > 0:
                scored.append((score + idx * 0.0001, item))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored[:limit]]

    def list_facts(self) -> list[dict]:
        return list(reversed(self._load().get("facts", [])))

    def forget(self, query: str) -> int:
        q_norm = normalize_text(query)
        q_tokens = set(_extract_tokens(query))
        if not q_norm:
            return 0

        data = self._load()
        kept = []
        removed = 0
        for item in data["facts"]:
            item_norm = item.get("norm", "")
            item_tokens = set(item.get("tokens") or [])
            match = (
                q_norm in item_norm
                or (q_tokens and q_tokens <= item_tokens)
                or sequence_score(q_norm, item_norm) >= 0.80
            )
            if match:
                removed += 1
            else:
                kept.append(item)

        if removed:
            data["facts"] = kept
            self._save(data)
        return removed