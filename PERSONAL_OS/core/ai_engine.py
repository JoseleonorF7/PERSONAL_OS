from ai.ollama_client import OllamaClient
from core.memory_manager import MemoryManager
from core.plan_validator import PlanValidator
from core.planner import Planner


class AIEngine:
    def __init__(self, memory: MemoryManager):
        self.memory = memory
        self.client = OllamaClient()
        self.planner = Planner(self.client)
        self.validator = PlanValidator()

    def plan_request(self, user_request: str, settings: dict) -> dict:
        if not self.client.is_available():
            return {
                "ok": False,
                "steps": [],
                "message": "Ollama no está ejecutándose. Ábrelo o inicia 'ollama serve'.",
            }

        context = self.memory.get_context()
        raw_plan = self.planner.create_plan(user_request, settings=settings, context=context)
        ok, steps, message = self.validator.validate(raw_plan, settings=settings)

        sensitive_steps = self.validator.get_sensitive_steps(steps) if ok else []
        return {
            "ok": ok,
            "goal": raw_plan.get("goal", user_request),
            "steps": steps,
            "sensitive_steps": sensitive_steps,
            "metrics": self.client.last_metrics,
            "message": raw_plan.get("message") or message if ok else message,
        }
