import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from ai.ollama_client import OllamaClient
from memory.web_skills import WebSkillsMemory, domain_from_url


class WebBridge:
    _instance = None
    _init_lock = threading.Lock()

    def __new__(cls):
        with cls._init_lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._setup()
            return cls._instance

    def _setup(self):
        self.lock = threading.Lock()
        self.tasks: dict[str, dict] = {}
        self.events: dict[str, threading.Event] = {}
        self.results: dict[str, dict] = {}
        self.skills = WebSkillsMemory()
        self.server = None
        self.port = 8765
        self._start_server()

    def _start_server(self):
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def _send_json(self, code: int, data: dict):
                raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_OPTIONS(self):
                self._send_json(200, {"ok": True})

            def do_GET(self):
                parsed = urlparse(self.path)
                if parsed.path != "/pending":
                    self._send_json(404, {"error": "not_found"})
                    return
                qs = parse_qs(parsed.query)
                cur_url = (qs.get("url") or [""])[0]
                cur_dom = domain_from_url(cur_url)
                task = bridge.claim_task(cur_dom, cur_url)
                self._send_json(200, {"task": task})

            def do_POST(self):
                parsed = urlparse(self.path)
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    body = json.loads(raw.decode("utf-8"))
                except Exception:
                    self._send_json(400, {"error": "bad_json"})
                    return

                if parsed.path == "/result":
                    bridge.complete_task(body)
                    self._send_json(200, {"ok": True})
                    return

                if parsed.path == "/plan_dom":
                    plan = bridge.plan_dom_action(body)
                    self._send_json(200, plan)
                    return

                self._send_json(404, {"error": "not_found"})

        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        t = threading.Thread(target=self.server.serve_forever, daemon=True)
        t.start()

    def create_task(
        self,
        mode: str,
        target_domain: str,
        prompt: str = "",
        goal: str = "",
        intent_key: str = "ask_ai",
    ) -> str:
        task_id = str(uuid.uuid4())
        learned = self.skills.get_skill(target_domain, intent_key)
        task = {
            "task_id": task_id,
            "mode": mode,  # "ask_ai" | "search_page" | "web_act" | "read_page"
            "target_domain": target_domain,
            "intent_key": intent_key,
            "prompt": prompt,
            "goal": goal or prompt,
            "learned_selectors": learned or {},
            "created_at": time.time(),
            "claimed": False,
        }
        with self.lock:
            self.tasks[task_id] = task
            self.events[task_id] = threading.Event()
        return task_id

    def claim_task(self, current_domain: str, current_url: str) -> dict | None:
        now = time.time()
        with self.lock:
            # Expirar tareas viejas (> 90s)
            stale = [k for k, v in self.tasks.items() if (now - v["created_at"]) > 90]
            for k in stale:
                self.tasks.pop(k, None)

            for tid, task in self.tasks.items():
                if task["claimed"]:
                    continue
                t_dom = task["target_domain"]
                if not t_dom or t_dom in current_domain or current_domain in t_dom:
                    task["claimed"] = True
                    return task
        return None

    def complete_task(self, payload: dict) -> None:
        tid = payload.get("task_id")
        if not tid:
            return
        with self.lock:
            task = self.tasks.pop(tid, None)
            ev = self.events.get(tid)
            self.results[tid] = payload

        if task:
            dom = payload.get("domain") or task.get("target_domain", "")
            ikey = task.get("intent_key", "ask_ai")
            if payload.get("ok") and payload.get("learned_selectors"):
                self.skills.save_skill(dom, ikey, payload["learned_selectors"])
            elif not payload.get("ok"):
                self.skills.mark_failure(dom, ikey)

        if ev:
            ev.set()

    def wait_result(self, task_id: str, timeout: float = 45.0) -> dict | None:
        ev = self.events.get(task_id)
        if not ev:
            return None
        ev.wait(timeout=timeout)
        with self.lock:
            self.events.pop(task_id, None)
            self.tasks.pop(task_id, None)
            return self.results.pop(task_id, None)

    def plan_dom_action(self, body: dict) -> dict:
        """Usa Qwen3 local para decidir en páginas nuevas/desconocidas sin reglas fijas."""
        goal = str(body.get("goal", "")).strip()
        elements = body.get("elements", [])[:25]
        if not goal or not elements:
            return {"ok": False}

        client = OllamaClient(num_ctx=1536, num_thread=4, num_predict=140, timeout=30)
        if not client.is_available():
            return {"ok": False}

        schema = {
            "type": "object",
            "required": ["action", "element_id"],
            "properties": {
                "action": {"type": "string", "enum": ["type_submit", "click", "extract"]},
                "element_id": {"type": "string"},
                "submit_id": {"type": "string"},
                "text": {"type": "string"},
            },
        }
        sys_p = (
            "Asistente DOM web. Elige element_id de la lista para cumplir el objetivo del usuario. "
            "type_submit=escribir texto y enviar; click=pulsar enlace o botón; extract=solo leer."
        )
        usr_p = f"Objetivo: {goal}\nElementos: {json.dumps(elements, ensure_ascii=False)}"
        try:
            plan = client.generate_json(sys_p, usr_p, schema=schema)
            return {"ok": True, "plan": plan}
        except Exception:
            return {"ok": False}