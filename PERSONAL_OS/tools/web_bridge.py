import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from ai.ollama_client import OllamaClient
from memory.web_skills import WebSkillsMemory, domain_from_url


class QuietThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        import sys
        _, exc, _ = sys.exc_info()
        if isinstance(exc, (
            ConnectionAbortedError,
            ConnectionResetError,
            BrokenPipeError,
            TimeoutError
        )):
            return
        super().handle_error(request, client_address)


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
        self.last_tab_id: int | None = None
        self.tab_commands: list[dict] = []
        self.cmd_event = threading.Event()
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
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                    self.send_header("Access-Control-Allow-Headers", "Content-Type")
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(raw)
                    self.wfile.flush()
                except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, OSError):
                    pass

            def do_OPTIONS(self):
                self._send_json(200, {"ok": True})

            def do_GET(self):
                parsed = urlparse(self.path)
                if parsed.path == "/events":
                    cmd = bridge.pop_tab_command(timeout=10.0)
                    self._send_json(200, {"cmd": cmd})
                    return
                if parsed.path != "/pending":
                    self._send_json(404, {"error": "not_found"})
                    return
                qs = parse_qs(parsed.query)
                cur_url = (qs.get("url") or [""])[0]
                tab_id_str = (qs.get("tab_id") or [""])[0]
                tab_id = int(tab_id_str) if tab_id_str.isdigit() else None
                cur_dom = domain_from_url(cur_url)
                task = bridge.claim_task(cur_dom, cur_url, tab_id=tab_id)
                self._send_json(200, {"task": task})

            def do_POST(self):
                parsed = urlparse(self.path)
                length = int(self.headers.get("Content-Length", "0"))
                try:
                    raw = self.rfile.read(length) if length > 0 else b"{}"
                    body = json.loads(raw.decode("utf-8"))
                except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, OSError):
                    return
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

        self.server = QuietThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        t = threading.Thread(target=self.server.serve_forever, daemon=True)
        t.start()

    def create_task(
        self,
        mode: str,
        target_domain: str,
        prompt: str = "",
        goal: str = "",
        intent_key: str = "ask_ai",
        options: dict | None = None,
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
            "options": options or {},
            "learned_selectors": learned or {},
            "created_at": time.time(),
            "claimed": False,
        }
        with self.lock:
            self.tasks[task_id] = task
            self.events[task_id] = threading.Event()
        return task_id

    def claim_task(self, current_domain: str, current_url: str, tab_id: int | None = None) -> dict | None:
        if tab_id:
            with self.lock:
                self.last_tab_id = tab_id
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
                if not t_dom or (current_domain and (t_dom in current_domain or current_domain in t_dom)):
                    task["claimed"] = True
                    task["claimed_at"] = now
                    return task
 
        return None

    def complete_task(self, payload: dict) -> None:
        print(
            f"[WEB_BRIDGE RESULT] ok={payload.get('ok')} dom={payload.get('domain')} "
            f"err={payload.get('error')!r} dbg={payload.get('debug')}",
            flush=True,
        )
        tid = payload.get("task_id")
        tab_id = payload.get("tab_id")
        if tab_id:
            with self.lock:
                self.last_tab_id = tab_id
        if not tid:
            return
        with self.lock:
            task = self.tasks.pop(tid, None)
            ev = self.events.get(tid)
            self.results[tid] = payload
        if task:
            payload["_timing"] = {
                "claim_s": round((task.get("claimed_at", time.time()) - task["created_at"]), 2),
                "ext_total_s": round(time.time() - task.get("claimed_at", task["created_at"]), 2),
            }

        if task:
            dom = payload.get("domain") or task.get("target_domain", "")
            ikey = task.get("intent_key", "ask_ai")
            if payload.get("ok") and payload.get("learned_selectors"):
                self.skills.save_skill(dom, ikey, payload["learned_selectors"])
            elif not payload.get("ok"):
                self.skills.mark_failure(dom, ikey)

        if ev:
            ev.set()

    def queue_tab_command(self, action: str, tab_id: int | None = None) -> bool:
        tid = tab_id or self.last_tab_id
        if not tid:
            return False
        with self.lock:
            self.tab_commands.append({"action": action, "tab_id": tid})
        self.cmd_event.set()
        return True

    def pop_tab_command(self, timeout: float = 20.0) -> dict | None:
        with self.lock:
            if self.tab_commands:
                return self.tab_commands.pop(0)
            self.cmd_event.clear()
        self.cmd_event.wait(timeout=timeout)
        with self.lock:
            return self.tab_commands.pop(0) if self.tab_commands else None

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