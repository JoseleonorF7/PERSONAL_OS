import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

STRIP_PREFIXES = ("activa ", "inicia ", "ejecuta ", "abre ", "pon ")


def _norm_skill(text: str) -> str:
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^\w\s]", " ", text).replace("_", " ")
    return " ".join(text.split())


class LearnedSkillsMemory:
    def __init__(self, file_path: Path):
        self.file_path = file_path
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.is_file():
            self._save({"skills": {}})

    def _load(self) -> dict:
        try:
            with open(self.file_path, "r", encoding="utf-8") as file:
                data = json.load(file)
                if isinstance(data, dict) and isinstance(data.get("skills"), dict):
                    return data
        except (json.JSONDecodeError, OSError):
            pass
        return {"skills": {}}

    def _save(self, data: dict) -> None:
        with open(self.file_path, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=4, ensure_ascii=False)

    def save_skill(self, trigger: str, steps: list[dict], source: str = "user_taught") -> dict:
        key = _norm_skill(trigger)
        if not key:
            raise ValueError("El nombre de la habilidad no puede estar vacío.")
        if not steps:
            raise ValueError("La habilidad debe tener al menos un paso válido.")

        data = self._load()
        now = datetime.now().isoformat(timespec="seconds")
        existing = data["skills"].get(key, {})
        entry = {
            "key": key,
            "trigger": trigger.strip(),
            "steps": steps,
            "source": source,
            "uses": existing.get("uses", 0),
            "created_at": existing.get("created_at", now),
            "last_used": existing.get("last_used"),
        }
        data["skills"][key] = entry
        self._save(data)
        return entry

    def find_skill(self, phrase: str) -> dict | None:
        norm = _norm_skill(phrase)
        if not norm:
            return None

        skills = self._load().get("skills", {})
        if norm in skills:
            return {**skills[norm], "key": norm}

        for prefix in STRIP_PREFIXES:
            if norm.startswith(prefix):
                candidate = norm[len(prefix):].strip()
                if candidate in skills:
                    return {**skills[candidate], "key": candidate}
        return None

    def mark_used(self, key: str) -> None:
        data = self._load()
        if key in data["skills"]:
            data["skills"][key]["uses"] = int(data["skills"][key].get("uses", 0)) + 1
            data["skills"][key]["last_used"] = datetime.now().isoformat(timespec="seconds")
            self._save(data)

    def delete_skill(self, trigger: str) -> bool:
        key = _norm_skill(trigger)
        data = self._load()
        if key in data["skills"]:
            del data["skills"][key]
            self._save(data)
            return True
        return False

    def list_skills(self) -> list[dict]:
        skills = self._load().get("skills", {})
        return sorted(
            [{**v, "key": k} for k, v in skills.items()],
            key=lambda x: x.get("uses", 0),
            reverse=True,
        )