from pathlib import Path
from memory.long_term import LongTermMemory
from memory.preferences import PreferencesMemory
from memory.short_term import ShortTermMemory

BASE_DIR = Path(__file__).resolve().parent.parent
MEMORY_DIR = BASE_DIR / "data" / "memory"


class MemoryManager:
    def __init__(self, memory_dir: Path | None = None):
        target_dir = memory_dir or MEMORY_DIR
        self.short_term = ShortTermMemory(target_dir / "context.json")
        self.long_term = LongTermMemory(target_dir / "history.json")
        self.preferences = PreferencesMemory(target_dir / "preferences.json")

    def remember(self, key: str, value) -> None:
        self.short_term.set(key, value)

    def recall(self, key: str, default=None):
        return self.short_term.get(key, default)

    def forget(self, key: str) -> None:
        self.short_term.delete(key)

    def get_context(self) -> dict:
        return self.short_term.get_all()

    def add_history(self, event: dict) -> None:
        self.long_term.add_event(event)

    def get_history(self, limit: int = 10) -> list[dict]:
        return self.long_term.get_events(limit=limit)

    def get_errors(self, limit: int = 10) -> list[dict]:
        return self.long_term.get_errors(limit=limit)

    def get_preference(self, key: str, default=None):
        return self.preferences.get(key, default)

    def set_preference(self, key: str, value) -> None:
        self.preferences.set(key, value)

    def record_execution(
        self,
        raw_input: str,
        action: str,
        target: str,
        success: bool,
        message: str = "",
    ) -> None:
        self.add_history({
            "input": raw_input,
            "intent": action,
            "target": target,
            "success": success,
            "message": message,
        })

        if not success:
            return

        self.remember("last_action", action)
        self.remember("last_target", target)
        self.remember("last_command", raw_input)

        if action == "open_project":
            self.remember("active_project", target)
            self.remember("last_project", target)
        elif action == "open_app":
            self.remember("last_application", target)
        elif action == "open_resource":
            self.remember("last_resource", target)
        elif action == "open_file":
            self.remember("last_file", target)