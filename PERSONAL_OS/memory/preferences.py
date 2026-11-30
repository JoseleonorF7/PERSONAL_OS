import json
from pathlib import Path

DEFAULT_PREFERENCES = {
    "preferred_editor": "vscode",
    "preferred_browser": "chrome",
    "default_project": "personal os",
}


class PreferencesMemory:
    def __init__(self, file_path: Path):
        self.file_path = file_path
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.is_file():
            self._save(DEFAULT_PREFERENCES.copy())

    def _load(self) -> dict:
        try:
            with open(self.file_path, "r", encoding="utf-8") as file:
                data = json.load(file)
                return {**DEFAULT_PREFERENCES, **data}
        except (json.JSONDecodeError, OSError):
            return DEFAULT_PREFERENCES.copy()

    def _save(self, data: dict) -> None:
        with open(self.file_path, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=4, ensure_ascii=False)

    def get(self, key: str, default=None):
        return self._load().get(key, default)

    def set(self, key: str, value) -> None:
        data = self._load()
        data[key] = value
        self._save(data)

    def get_all(self) -> dict:
        return self._load()