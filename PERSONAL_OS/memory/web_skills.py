import time
from pathlib import Path
from urllib.parse import urlparse
from shared.json_utils import atomic_write_json, load_json

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_SKILLS_FILE = BASE_DIR / "data" / "memory" / "web_skills.json"


def domain_from_url(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
        return host.removeprefix("www.")
    except Exception:
        return ""


class WebSkillsMemory:
    def __init__(self, file_path: Path | None = None):
        self.file_path = file_path or WEB_SKILLS_FILE
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.is_file():
            atomic_write_json(self.file_path, {"domains": {}})

    def _load(self) -> dict:
        data = load_json(self.file_path, {"domains": {}})
        if not isinstance(data.get("domains"), dict):
            return {"domains": {}}
        return data

    def get_skill(self, domain: str, intent_key: str) -> dict | None:
        if not domain:
            return None
        return self._load()["domains"].get(domain, {}).get(intent_key)

    def save_skill(self, domain: str, intent_key: str, selectors: dict) -> None:
        if not domain or not selectors:
            return
        data = self._load()
        dom_entry = data["domains"].setdefault(domain, {})
        prev = dom_entry.get(intent_key, {})
        dom_entry[intent_key] = {
            **selectors,
            "uses": int(prev.get("uses", 0)) + 1,
            "fail_count": 0,
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        atomic_write_json(self.file_path, data)

    def mark_failure(self, domain: str, intent_key: str) -> None:
        if not domain:
            return
        data = self._load()
        dom_entry = data["domains"].get(domain, {})
        skill = dom_entry.get(intent_key)
        if not skill:
            return
        fails = int(skill.get("fail_count", 0)) + 1
        if fails >= 2:
            dom_entry.pop(intent_key, None)
        else:
            skill["fail_count"] = fails
        atomic_write_json(self.file_path, data)