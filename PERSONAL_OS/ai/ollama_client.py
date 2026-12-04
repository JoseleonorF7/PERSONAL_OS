import json
import re
import time
import urllib.error
import urllib.request


class OllamaClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "qwen3:1.7b",
        timeout: int = 90,
        num_ctx: int = 1536,
        num_thread: int = 4,
        num_predict: int = 200,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.num_ctx = num_ctx
        self.num_thread = num_thread
        self.num_predict = num_predict
        self.last_metrics: dict = {}

    def is_available(self) -> bool:
        try:
            req = urllib.request.Request(f"{self.base_url}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=2) as resp:
                return resp.status == 200
        except Exception:
            return False

    def generate_json(self, system_prompt: str, user_prompt: str, schema: dict | None = None) -> dict:
        payload = {
            "model": self.model,
            "stream": True,
            "think": False,
            "keep_alive": "5m",
            "format": schema if schema else "json",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"{user_prompt}\n/no_think"},
            ],
            "options": {
                "temperature": 0.0,
                "num_ctx": self.num_ctx,
                "num_thread": self.num_thread,
                "num_predict": self.num_predict,
            },
        }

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
        except urllib.error.URLError as error:
            raise ConnectionError(f"Ollama no está activo en {self.base_url}: {error}")
        wall_s = time.perf_counter() - t0

        ns = 1_000_000_000
        self.last_metrics = {
            "wall_s": round(wall_s, 2),
            "load_s": round(body.get("load_duration", 0) / ns, 2),
            "prompt_eval_s": round(body.get("prompt_eval_duration", 0) / ns, 2),
            "prompt_tokens": body.get("prompt_eval_count", 0),
            "eval_s": round(body.get("eval_duration", 0) / ns, 2),
            "eval_tokens": body.get("eval_count", 0),
            "num_thread": self.num_thread,
            "num_predict": self.num_predict,
        }

        content = body.get("message", {}).get("content", "").strip()
        content = re.sub(r"<think>.*?</think>", "", "".join(chunks), flags=re.DOTALL).strip()
        if not content:
            raise ValueError("El modelo devolvió una respuesta vacía.")

        try:
            return json.loads(content)
        except json.JSONDecodeError as error:
            match = re.search(r"\{.*\}", content, flags=re.DOTALL)
            if match:
                try:
                    return json.loads(match.group(0))
                except json.JSONDecodeError:
                    pass
            print(f"\n[ERROR JSON]: {error}\n[RESPUESTA]:\n{content}\n", flush=True)
            raise ValueError("Qwen3 devolvió un JSON inválido o incompleto.")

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
            "think": False,
            "keep_alive": "10m",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "options": {
                "temperature": temperature,
                "num_ctx": self.num_ctx,
                "num_thread": self.num_thread,
                "num_predict": num_predict or self.num_predict,
            },
        }
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        chunks: list[str] = []
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            for raw_line in resp:
                if not raw_line.strip():
                    continue
                part = json.loads(raw_line.decode("utf-8"))
                delta = part.get("message", {}).get("content", "")
                if delta:
                    chunks.append(delta)
                if part.get("done"):
                    break
        return re.sub(
            r"<think>.*?</think>",
            "",
            "".join(chunks),
            flags=re.DOTALL,
        ).strip()