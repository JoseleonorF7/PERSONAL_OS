import json
from datetime import datetime
from pathlib import Path

MAX_EVENTS = 200


class LongTermMemory:
    def __init__(self, file_path: Path):
        self.file_path = file_path
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.is_file():
            self._save({"events": []})

    def _load(self) -> dict:
        try:
            with open(self.file_path, "r", encoding="utf-8") as file:
                data = json.load(file)
                if isinstance(data, dict) and isinstance(data.get("events"), list):
                    return data
        except (json.JSONDecodeError, OSError):
            pass
        return {"events": []}

    def _save(self, data: dict) -> None:
        with open(self.file_path, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=4, ensure_ascii=False)

    def add_event(self, event: dict) -> None:
        data = self._load()
        entry = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            **event,
        }
        data["events"].append(entry)
        if len(data["events"]) > MAX_EVENTS:
            data["events"] = data["events"][-MAX_EVENTS:]
        self._save(data)

    def get_events(self, limit: int = 10) -> list[dict]:
        events = self._load().get("events", [])
        return list(reversed(events[-limit:]))

    def get_errors(self, limit: int = 10) -> list[dict]:
        events = self._load().get("events", [])
        errors = [e for e in events if not e.get("success", True)]
        return list(reversed(errors[-limit:]))