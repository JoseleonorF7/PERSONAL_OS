import json
from pathlib import Path
from ai.ollama_client import OllamaClient

BASE_DIR = Path(__file__).resolve().parent.parent
PROMPT_FILE = BASE_DIR / "ai" / "prompts" / "planner_system.txt"
SCHEMA_FILE = BASE_DIR / "ai" / "schemas" / "plan_schema.json"


class Planner:
    def __init__(self, client: OllamaClient | None = None):
        self.client = client or OllamaClient()
        self.system_prompt = PROMPT_FILE.read_text(encoding="utf-8")
        self.schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))

    def create_plan(
        self,
        user_request: str,
        settings: dict,
        context: dict,
        observations: list[dict] | None = None,
    ) -> dict:
        from tools.browser import BrowserTool
        from tools.web_tools import WebTools
        catalog_view = {
          "workspaces": list(settings.get("workspaces", {}).keys()),
          "apps": list(settings.get("applications", {}).keys()),
          "folders": list(settings.get("resources", {}).keys()),
          "projects": list(settings.get("projects", {}).keys()),
          "files": list(settings.get("files", {}).keys()),
          "scripts": list(settings.get("scripts", {}).keys()),
          "processes": list(settings.get("processes", {}).keys()),
          "web_sites": list(WebTools(settings).load_sites().keys()),
          "chrome_profiles": [p["name"] for p in BrowserTool(settings).discover_chrome_profiles()],
      }
        compact_catalog = {k: v for k, v in catalog_view.items() if v}
        compact_context = {
            k: context[k]
            for k in ("active_project", "last_application")
            if context.get(k)
        }

        user_prompt = f"Petición: {user_request}\nCatálogo: {json.dumps(compact_catalog, ensure_ascii=False)}"
        if compact_context:
            user_prompt += f"\nContexto: {json.dumps(compact_context, ensure_ascii=False)}"
        if observations:
            user_prompt += (
                f"\nObservaciones: {json.dumps(observations, ensure_ascii=False)}"
                "\nNo repitas pasos previos; usa una ruta exacta de Observaciones en open(target) o termina con steps=[]."
            )

        plan = self.client.generate_json(
            system_prompt=self.system_prompt,
            user_prompt=user_prompt,
            schema=self.schema,
        )
        print("[AI PLAN]", flush=True)
        print(json.dumps(plan, ensure_ascii=False, indent=2), flush=True)
        return plan