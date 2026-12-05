import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SETTINGS_FILE = BASE_DIR / "config" / "settings.json"


def _load_ai_defaults() -> dict:
    try:
        if SETTINGS_FILE.is_file():
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("ai"), dict):
                return data["ai"]
    except Exception:
        pass
    return {}


class OllamaClient:
    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout: int = 90,
        num_ctx: int | None = None,
        num_thread: int | None = None,
        num_predict: int = 200,
        keep_alive: str | None = None,
    ):
        cfg = _load_ai_defaults()
        self.base_url = (base_url or cfg.get("base_url") or "http://127.0.0.1:11434").rstrip("/")
        self.model = (
            model
            or os.environ.get("PERSONAL_OS_MODEL")
            or cfg.get("model")
            or "qwen3:1.7b"
        )
        self.timeout = timeout
        self.num_ctx = int(num_ctx if num_ctx is not None else cfg.get("num_ctx", 1536))
        self.num_thread = int(num_thread if num_thread is not None else cfg.get("num_thread", 4))
        self.num_predict = num_predict
        self.keep_alive = keep_alive or cfg.get("keep_alive") or "5m"
        self.last_metrics: dict = {}

    def _is_qwen3(self) -> bool:
        return self.model.strip().lower().startswith("qwen3")

    def _prepare_user_prompt(self, user_prompt: str) -> str:
        clean = re.sub(r"\s*/no_think\b", "", user_prompt or "").strip()
        if self._is_qwen3():
            return f"{clean}\n/no_think"
        return clean

    def is_available(self) -> bool:
        try:
            req = urllib.request.Request(f"{self.base_url}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=2) as resp:
                return resp.status == 200
        except Exception:
            return False

    def _post_chat_stream(self, payload: dict) -> tuple[str, dict, float]:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        t0 = time.perf_counter()
        chunks: list[str] = []
        body: dict = {}
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                for raw_line in resp:
                    if not raw_line.strip():
                        continue
                    part = json.loads(raw_line.decode("utf-8"))
                    delta = part.get("message", {}).get("content", "")
                    if delta:
                        chunks.append(delta)
                    if part.get("done"):
                        body = part
                        break
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Ollama HTTP {error.code} ({self.model}): {detail or error.reason}")
        except urllib.error.URLError as error:
            raise ConnectionError(f"Ollama no está activo en {self.base_url}: {error}")

        wall_s = time.perf_counter() - t0
        content = re.sub(r"<think>.*?</think>", "", "".join(chunks), flags=re.DOTALL).strip()
        return content, body, wall_s

    def generate_json(self, system_prompt: str, user_prompt: str, schema: dict | None = None) -> dict:
        payload = {
            "model": self.model,
            "stream": True,
            "keep_alive": self.keep_alive,
            "format": schema if schema else "json",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": self._prepare_user_prompt(user_prompt)},
            ],
            "options": {
                "temperature": 0.0,
                "num_ctx": self.num_ctx,
                "num_thread": self.num_thread,
                "num_predict": self.num_predict,
            },
        }
        if self._is_qwen3():
            payload["think"] = False

        content, body, wall_s = self._post_chat_stream(payload)

        ns = 1_000_000_000
        self.last_metrics = {
            "model": self.model,
            "wall_s": round(wall_s, 2),
            "load_s": round(body.get("load_duration", 0) / ns, 2),
            "prompt_eval_s": round(body.get("prompt_eval_duration", 0) / ns, 2),
            "prompt_tokens": body.get("prompt_eval_count", 0),
            "eval_s": round(body.get("eval_duration", 0) / ns, 2),
            "eval_tokens": body.get("eval_count", 0),
            "num_thread": self.num_thread,
            "num_predict": self.num_predict,
        }

        if not content:
            raise ValueError(f"{self.model} devolvió una respuesta vacía.")

        try:
            return json.loads(content)
        except json.JSONDecodeError as error:
            match = re.search(r"\{.*\}", content, flags=re.DOTALL)
            if match:
                try:
                    return json.loads(match.group(0))
                except json.JSONDecodeError:
                    pass
            print(f"\n[ERROR JSON ({self.model})]: {error}\n[RESPUESTA]:\n{content}\n", flush=True)
            raise ValueError(f"{self.model} devolvió un JSON inválido o incompleto.")

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.35,
        num_predict: int | None = None,
    ) -> str:
        payload = {
            "model": self.model,
            "stream": True,
            "keep_alive": self.keep_alive,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": self._prepare_user_prompt(user_prompt)},
            ],
            "options": {
                "temperature": temperature,
                "num_ctx": self.num_ctx,
                "num_thread": self.num_thread,
                "num_predict": num_predict or self.num_predict,
            },
        }
        if self._is_qwen3():
            payload["think"] = False

        content, _, _ = self._post_chat_stream(payload)
        return content