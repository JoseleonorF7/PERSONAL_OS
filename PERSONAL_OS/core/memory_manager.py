from pathlib import Path
from memory.long_term import LongTermMemory
from memory.preferences import PreferencesMemory
from memory.short_term import ShortTermMemory
from memory.learned_skills import LearnedSkillsMemory
from memory.facts import FactsMemory
BASE_DIR = Path(__file__).resolve().parent.parent
MEMORY_DIR = BASE_DIR / "data" / "memory"


class MemoryManager:
    def __init__(self, memory_dir: Path | None = None):
        target_dir = memory_dir or MEMORY_DIR
        self.short_term = ShortTermMemory(target_dir / "context.json")
        self.long_term = LongTermMemory(target_dir / "history.json")
        self.preferences = PreferencesMemory(target_dir / "preferences.json")
        self.learned_skills = LearnedSkillsMemory(target_dir / "learned_skills.json")
        self.facts = FactsMemory(target_dir / "facts.json")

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
            
    def save_skill(self, trigger: str, steps: list[dict], source: str = "user_taught") -> dict:
        return self.learned_skills.save_skill(trigger, steps, source=source)

    def find_skill(self, phrase: str) -> dict | None:
        return self.learned_skills.find_skill(phrase)

    def mark_skill_used(self, key: str) -> None:
        self.learned_skills.mark_used(key)

    def delete_skill(self, trigger: str) -> bool:
        return self.learned_skills.delete_skill(trigger)

    def list_skills(self) -> list[dict]:
        return self.learned_skills.list_skills()
    def remember_fact(self, text: str, category: str = "") -> dict:
        return self.facts.add_fact(text, category=category)

    def search_facts(self, query: str, limit: int = 4) -> list[dict]:
        return self.facts.search(query, limit=limit)

    def list_facts(self) -> list[dict]:
        return self.facts.list_facts()

    def forget_fact(self, query: str) -> int:
        return self.facts.forget(query)