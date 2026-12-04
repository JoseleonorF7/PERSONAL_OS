from pathlib import Path

from shared.json_utils import atomic_write_json, load_json

DEFAULT_CONTEXT = {
    "active_project": None,
    "last_project": None,
    "last_application": None,
    "last_resource": None,
    "last_file": None,
    "last_action": None,
    "last_target": None,
    "last_command": None,
}


class ShortTermMemory:
    def __init__(self, file_path: Path):
        self.file_path = file_path
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.is_file():
            self._save(DEFAULT_CONTEXT.copy())

    def _load(self) -> dict:
        data = load_json(self.file_path, {})
        if isinstance(data, dict):
            return {**DEFAULT_CONTEXT, **data}
        return DEFAULT_CONTEXT.copy()

    def _save(self, data: dict) -> None:
        atomic_write_json(self.file_path, data, indent=4, ensure_ascii=False)

    def get(self, key: str, default=None):
        return self._load().get(key, default)

    def set(self, key: str, value) -> None:
        data = self._load()
        data[key] = value
        self._save(data)

    def delete(self, key: str) -> None:
        data = self._load()
        if key in DEFAULT_CONTEXT:
            data[key] = None
        else:
            data.pop(key, None)
        self._save(data)

    def get_all(self) -> dict:
        return self._load()