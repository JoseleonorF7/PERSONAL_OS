import re
import unicodedata
from pathlib import Path
from shared.json_utils import load_json
from shared.matching import sequence_score
from shared.normalization import normalize_text

BASE_DIR = Path(__file__).resolve().parent.parent
RULES_FILE = BASE_DIR / "config" / "language_rules.json"


class LanguageEngine:
    _cache_mtime: float | None = None
    _cache_data: dict = {}

    def __init__(self, rules_file: Path | None = None):
        self.rules_file = rules_file or RULES_FILE

    def load_rules(self) -> dict:
        if not self.rules_file.is_file():
            return {}
        try:
            mtime = self.rules_file.stat().st_mtime
            if self.rules_file == RULES_FILE and LanguageEngine._cache_mtime == mtime and LanguageEngine._cache_data:
                return LanguageEngine._cache_data
            data = load_json(self.rules_file, {})
            if self.rules_file == RULES_FILE:
                LanguageEngine._cache_mtime = mtime
                LanguageEngine._cache_data = data
            return data
        except Exception:
            return {}

    def normalize_keep_domains(self, text: str) -> str:
        if not text:
            return ""
        t = text.lower().strip()
        t = unicodedata.normalize("NFD", t)
        t = "".join(c for c in t if unicodedata.category(c) != "Mn")
        t = re.sub(r"[^\w\s./:-]", " ", t)
        return " ".join(t.split())

    def apply_typos_and_glossary(self, text: str) -> str:
        rules = self.load_rules()
        typo_map = rules.get("typo_map", {})
        out = f" {text} "
        # Reemplazos multipalabra primero
        for wrong, right in sorted(typo_map.items(), key=lambda x: len(x[0]), reverse=True):
            pat = rf"\b{re.escape(wrong)}\b"
            out = re.sub(pat, right, out)

        glossary = [normalize_text(g) for g in rules.get("whisper_glossary", []) if normalize_text(g)]
        single_terms = [g for g in glossary if " " not in g and len(g) >= 5]
        words = out.strip().split()
        fixed_words = []
        for idx, w in enumerate(words):
            # Proteger dominios (ej. wikipedia.org)
            if "." in w:
                fixed_words.append(w)
                continue
            replaced = w
            if len(w) >= 5 and w not in single_terms:
                best_g = None
                best_s = 0.0
                for g in single_terms:
                    if abs(len(w) - len(g)) <= 2:
                        s = sequence_score(w, g)
                        if s > best_s:
                            best_s = s
                            best_g = g
                if best_g and best_s >= 0.84:
                    replaced = best_g
            fixed_words.append(replaced)

        return " ".join(fixed_words)

    def strip_lead_ins(self, text: str) -> str:
        lead_ins = sorted(self.load_rules().get("lead_ins", []), key=len, reverse=True)
        changed = True
        cur = text.strip()
        while changed:
            changed = False
            for phrase in lead_ins:
                p = normalize_text(phrase)
                if cur == p:
                    return ""
                if cur.startswith(p + " "):
                    cur = cur[len(p):].strip()
                    changed = True
        return cur

    def preprocess(self, raw_text: str) -> tuple[str, str]:
        """Devuelve (texto_para_web_con_dominios, texto_normalizado_general)."""
        web_norm = self.normalize_keep_domains(raw_text)
        web_fixed = self.strip_lead_ins(self.apply_typos_and_glossary(web_norm))
        gen_fixed = normalize_text(web_fixed)
        return web_fixed, gen_fixed

    def is_local_target(self, text: str) -> bool:
        hints = set(self.load_rules().get("intent_triggers", {}).get("local_hints", []))
        words = set(normalize_text(text).split())
        return bool(words & hints)

    def matches_trigger_group(self, text: str, group: str) -> str | None:
        triggers = sorted(
            self.load_rules().get("intent_triggers", {}).get(group, []),
            key=len,
            reverse=True,
        )
        norm = normalize_text(text)
        for trig in triggers:
            t = normalize_text(trig)
            if norm == t or norm.startswith(t + " "):
                return t
        return None