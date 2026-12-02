import json
from pathlib import Path
from ai.ollama_client import OllamaClient

BASE_DIR = Path(__file__).resolve().parent.parent
PROMPT_FILE = BASE_DIR / "ai" / "prompts" / "planner_system.txt"


class Planner:
    def __init__(self, client: OllamaClient | None = None):
        self.client = client or OllamaClient()
        self.system_prompt = PROMPT_FILE.read_text(encoding="utf-8")

    def create_plan(self, user_request: str, settings: dict, context: dict) -> dict:
        compact_resources = {
            k: list(settings.get(k, {}).keys())
            for k in ("applications", "resources", "projects", "files", "scripts", "processes")
            if settings.get(k)
        }
        compact_context = {k: v for k, v in context.items() if v}

        user_prompt = (
            f"Petición: {user_request}\n"
            f"Recursos: {json.dumps(compact_resources, ensure_ascii=False)}\n"
            f"Contexto: {json.dumps(compact_context, ensure_ascii=False)}"
        )

        plan = self.client.generate_json(
            system_prompt=self.system_prompt,
            user_prompt=user_prompt,
        )
        print("[AI PLAN]")
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return plan
