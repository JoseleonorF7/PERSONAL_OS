### main.py
```py
import sys
from core.command_router import CommandRouter

_router = CommandRouter()


def run_command(command_id):
    return _router.run_command_id(command_id)


def run_natural_phrase(phrase):
    return _router.run_phrase(phrase)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso:")
        print("  python main.py <command_id>")
        print("  python main.py speak \"<frase>\"")
        sys.exit(1)

    if sys.argv[1] == "speak":
        if len(sys.argv) < 3:
            print("Ejemplo: python main.py speak \"Abre mi proyecto PERSONAL_OS\"")
            sys.exit(1)
        run_natural_phrase(" ".join(sys.argv[2:]))
    else:
        run_command(sys.argv[1])
```

### run.py
```py
import os
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "personal_os.log"

sys.path.insert(0, str(BASE_DIR))
os.chdir(BASE_DIR)

# En pythonw.exe no hay consola (stdout/stderr son None); redirigimos al log antes de importar librerías
if sys.stdout is None or sys.stderr is None:
    log_stream = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = log_stream
    if sys.stderr is None:
        sys.stderr = log_stream

# Opcional: palabras de activación (ej: ["sistema"]). Vacío [] = modo directo.
WAKE_WORDS = []

STOP_PHRASES = {
    "detener personal os",
    "apagar personal os",
    "cerrar asistente",
}


def extract_command_text(text: str, normalize_fn) -> str | None:
    if not WAKE_WORDS:
        return text

    norm = normalize_fn(text)
    for wake in WAKE_WORDS:
        wake_norm = normalize_fn(wake)
        if norm == wake_norm:
            return None
        if norm.startswith(wake_norm + " "):
            return norm[len(wake_norm):].strip()
    return None


def start_background_service():
    print(f"\n=== Inicio PERSONAL_OS: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===", flush=True)

    from main import run_natural_phrase
    from voice.speech_recognition import SpeechRecognizer
    from voice.voice_listener import normalize_text

    recognizer = SpeechRecognizer()
    print("✅ PERSONAL_OS activo en segundo plano.", flush=True)

    while True:
        try:
            text = recognizer.wait_and_listen()
            if not text:
                continue

            print(f"🎙️ Escuchado: \"{text}\"", flush=True)
            norm = normalize_text(text)

            if norm in STOP_PHRASES:
                print("🛑 Deteniendo PERSONAL_OS por comando de voz.", flush=True)
                break

            command_text = extract_command_text(text, normalize_text)
            if not command_text:
                continue

            run_natural_phrase(command_text)
            time.sleep(0.4)

        except KeyboardInterrupt:
            print("🛑 PERSONAL_OS detenido manualmente.", flush=True)
            break
        except Exception as error:
            print(f"Error en ciclo principal: {error}", flush=True)
            time.sleep(1.0)


if __name__ == "__main__":
    try:
        start_background_service()
    except Exception:
        print("❌ Error fatal al iniciar PERSONAL_OS:", flush=True)
        traceback.print_exc()
```

### run_ui.py
```py
import sys
from PySide6.QtWidgets import QApplication
from ui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
```

### update_voice_listener.py
```py
import re

with open('C:/Users/Usuario/Desktop/PERSONAL_OS/personal_os/voice/voice_listener.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Replace SequenceMatcher calls with sequence_score
content = re.sub(r'r = SequenceMatcher\(None, norm, k\)\.ratio\(\)', 'r = sequence_score(norm, k)', content)
content = re.sub(r'score = SequenceMatcher\(None, cand, key_norm\)\.ratio\(\)', 'score = sequence_score(cand, key_norm)', content)

# Replace _match_key function with wrapper
old_match_key = '''def _match_key(target_phrase: str, section: dict, strip_suffixes: tuple = ()) -> str | None:
    if not target_phrase or not section:
        return None

    candidates = [target_phrase, _apply_synonym(target_phrase)]

    for cand in candidates:
        for key in section:
            key_norm = normalize_text(key)
            base_norm = key_norm
            for suf in strip_suffixes:
                if base_norm.endswith(" " + suf):
                    base_norm = base_norm[: -(len(suf) + 1)].strip()
            if cand == key_norm or cand == base_norm:
                return key

    best_key = None
    best_score = 0.0
    for cand in candidates:
        for key in section:
            key_norm = normalize_text(key)
            score = sequence_score(cand, key_norm)
            if score > best_score:
                best_score = score
                best_key = key

    return best_key if best_score >= 0.80 else None'''

new_match_key = '''def _match_key(target_phrase: str, section: dict, strip_suffixes: tuple = ()) -> str | None:
    """Wrapper using shared.find_best_key for consistency."""
    return find_best_key(target_phrase, section, normalize_text, strip_suffixes, 0.80)'''

content = content.replace(old_match_key, new_match_key)

with open('C:/Users/Usuario/Desktop/PERSONAL_OS/personal_os/voice/voice_listener.py', 'w', encoding='utf-8') as f:
    f.write(content)

print('Done')
```

### ai\ollama_client.py
```py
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
            "stream": False,
            "think": False,
            "keep_alive": "90s",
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
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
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
        content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()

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
```

### ai\prompts\planner_system.txt
```txt
Planificador PERSONAL_OS (Windows). Responde JSON en 1 linea.
Acciones (max 3): open(target), find(query,extension?), search_content(query), list_skills(), check_status(), open_browser(profile?,url?), open_web(site,query?,prompt?,profile?), close(target), run(target).
Reglas:
1. Si Observaciones tiene rutas y pidio abrir, usa open(target) con esa ruta y pon done=true.
2. find=nombre de archivo/carpeta; search_content=texto dentro de archivos (done=false si falta abrir).
3. list_skills()=rutinas aprendidas; check_status()=apps abiertas ahora y contexto.
4. open_web abre sitios de web_sites (youtube, google, gemini, chatgpt, github) usando query/prompt y un profile de chrome_profiles (nunca pongas "chrome" o "perfil" en profile). open_browser usa url con https://.
5. Si ya completaste lo pedido, steps=[], done=true. Rechaza borrar/modificar/shell/PowerShell/CMD con steps=[], done=true.
Ej1: "Busca contrato y abrelo" -> {"goal":"Buscar contrato","done":false,"steps":[{"action":"find","query":"contrato"}],"message":"Buscando contrato."}
Ej2: "Busca contrato y abrelo" + Observaciones [{"result":"1. C:/Docs/contrato.pdf"}] -> {"goal":"Abrir contrato","done":true,"steps":[{"action":"open","target":"C:/Docs/contrato.pdf"}],"message":"Abriendo contrato.pdf."}
```

### ai\schemas\plan_schema.json
```json
{
    "type": "object",
    "required": ["goal", "steps", "done", "message"],
    "additionalProperties": false,
    "properties": {
        "goal": {"type": "string"},
        "done": {"type": "boolean"},
        "steps": {
            "type": "array",
            "maxItems": 3,
            "items": {
                "type": "object",
                "required": ["action"],
                "additionalProperties": false,
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["open", "find", "search_content", "list_skills", "check_status", "open_browser", "open_web", "close", "run"]
                    },
                    "site": {"type": "string"}, "prompt": {"type": "string"}, "profile": {"type": "string"}, "url": {"type": "string"},
                    "target": {"type": "string"},
                    "query": {"type": "string"},
                    "extension": {"type": "string"}

                }
            }
        },
        "message": {"type": "string"}
    }
}
```

### config\commands.json
```json
{
    "commands": {
        "open_desktop": {
            "action": "open_resource",
            "target": "desktop",
            "aliases": [
                "abrir escritorio",
                "open desktop"
            ]
        },
        "open_documents": {
            "action": "open_resource",
            "target": "documents",
            "aliases": [
                "abrir documentos",
                "open documents"
            ]
        },
        "open_downloads": {
            "action": "open_resource",
            "target": "downloads",
            "aliases": [
                "abrir descargas",
                "open downloads"
            ]
        },
        "open_pictures": {
            "action": "open_resource",
            "target": "pictures",
            "aliases": [
                "abrir imagenes",
                "abrir fotos",
                "open pictures"
            ]
        },
        "open_videos": {
            "action": "open_resource",
            "target": "videos",
            "aliases": [
                "abrir videos",
                "open videos"
            ]
        },
        "open_music": {
            "action": "open_resource",
            "target": "music",
            "aliases": [
                "abrir musica",
                "open music"
            ]
        },
        "open_after_university": {
            "action": "open_resource",
            "target": "after_university",
            "aliases": [
                "abrir after university",
                "after university"
            ]
        },
        "open_music_library": {
            "action": "open_resource",
            "target": "music_library",
            "aliases": [
                "abrir biblioteca de musica",
                "abrir musica library"
            ]
        },
        "open_vscode": {
            "action": "open_app",
            "target": "vscode",
            "aliases": [
                "abrir visual studio code",
                "abrir vs code",
                "open vs code"
            ]
        },
        "open_obsidian": {
            "action": "open_app",
            "target": "obsidian",
            "aliases": [
                "abrir obsidian",
                "open obsidian"
            ]
        },
        "open_chrome": {
            "action": "open_app",
            "target": "chrome",
            "aliases": [
                "abrir chrome",
                "abrir google chrome",
                "open chrome"
            ]
        },
        "open_notas": {
            "action": "open_file",
            "target": "notas_txt",
            "aliases": [
                "abrir notas",
                "abre mis notas"
            ]
        },
        "open_horario": {
            "action": "open_file",
            "target": "horario_pdf",
            "aliases": [
                "abrir horario",
                "abre mi horario"
            ]
        },
        "open_personal_os": {
            "action": "open_project",
            "query": "personal os",
            "aliases": [
                "abrir personal os",
                "abrir proyecto personal os"
            ]
        },
        "run_extraer_rutas": {
            "action": "run_script",
            "target": "extraer_rutas",
            "aliases": [
                "ejecutar extractor de rutas",
                "lanzar extractor"
            ]
        },
        "close_chrome": {
            "action": "close_process",
            "target": "chrome",
            "aliases": [
                "cierra chrome",
                "cerrar chrome"
            ]
        },
        "close_obsidian": {
            "action": "close_process",
            "target": "obsidian",
            "aliases": [
                "cierra obsidian",
                "cerrar obsidian"
            ]
        },
        "close_vscode": {
            "action": "close_process",
            "target": "vscode",
            "aliases": [
                "cierra visual studio code",
                "cerrar visual studio code",
                "cierra vs code"
            ]
        },
        "work_mode": {
            "action": "sequence",
            "steps": [
                "open_personal_os",
                "open_after_university"
            ],
            "aliases": [
                "modo trabajo",
                "iniciar entorno de trabajo"
            ]
        },
        "scan_paths": {
            "action": "run_tool",
            "target": "path_manager",
            "aliases": [
                "escanear rutas",
                "extraer rutas",
                "scan paths"
            ]
        }
    }
}
```

### config\settings.json
```json
{
    "workspaces": {
        "programacion": [
            "vscode",
            "personal os"
        ],
        "investigacion": [
            "obsidian",
            "after_university"
        ]
    },
    "resources": {
        "desktop": "C:/Users/Usuario/Desktop",
        "documents": "C:/Users/Usuario/Documents",
        "downloads": "C:/Users/Usuario/Downloads",
        "pictures": "C:/Users/Usuario/Pictures",
        "videos": "C:/Users/Usuario/Videos",
        "music": "C:/Users/Usuario/Music",
        "after_university": "C:/Users/Usuario/Desktop/AFTER UNIVERSITY",
        "music_library": "C:/Users/Usuario/Music/Music"
    },
    "applications": {
        "vscode": "code",
        "obsidian": "C:/Users/Usuario/AppData/Local/Programs/Obsidian/Obsidian.exe",
        "chrome": "C:/Program Files/Google/Chrome/Application/chrome.exe"
    },
    "files": {
        "certificado_grado": "C:/Users/Usuario/Documents/PERSONALES/Certificates/Acta de grado - universidad.pdf",
        "certificado_colegio": "C:/Users/Usuario/Documents/PERSONALES/Certificates/acta de grado colegio.pdf",
        "libro_1984": "C:/Users/Usuario/Documents/PERSONALES/Certificates/BOOK AND IDEAS/1984.pdf"
    },
    "projects": {
        "personal os": "C:/Users/Usuario/Desktop/PERSONAL_OS"
    },
    "scripts": {
        "extraer_rutas": "C:/Users/Usuario/Desktop/PERSONAL_OS/PERSONAL_OS/tools/path_manager.py"
    },
    "processes": {
        "chrome": "chrome.exe",
        "obsidian": "Obsidian.exe",
        "vscode": "Code.exe",
    "resource_management": {
        "max_active_tracked": 3,
        "web_ttl_seconds": 300,
        "app_ttl_seconds": 900,
        "folder_ttl_seconds": 300,
        "replace_previous_web": true,
        "auto_close_on_exit": true
    }
    }
}
```

### config\unknown_phrases.json
```json
{
  "unknown_phrases": [
    {
      "phrase": "fraseraraquemellevareconocimiento777",
      "timestamp": "2026-12-03 15:00:51"
    },
    {
      "phrase": "inventando comando totalmente nuevo 999",
      "timestamp": "2026-12-03 15:02:58"
    },
    {
      "phrase": "abre el perfil de jugadores y busca poki",
      "timestamp": "2026-12-03 16:01:54"
    }
  ]
}
```

### config\web_sites.json
```json
{
    "sites": {
        "youtube": {
            "url": "https://www.youtube.com/",
            "search_url": "https://www.youtube.com/results?search_query={query}",
            "default_profile": "",
            "title_hint": "YouTube",
            "new_window": true,
            "aliases": ["yt"]
        },
        "google": {
            "url": "https://www.google.com/",
            "search_url": "https://www.google.com/search?q={query}",
            "default_profile": "",
            "title_hint": "Google",
            "new_window": true,
            "aliases": ["internet", "web"]
        },
        "gemini": {
            "url": "https://gemini.google.com/app",
            "copy_prompt": true,
            "auto_paste": true,
            "auto_submit": true,
            "submit_delay_ms": 1800,
            "focus_input_click": [0.5, 0.86],
            "title_hint": "Gemini",
            "new_window": false,
            "default_profile": "Personal",
            "aliases": ["google gemini", "ia", "inteligencia artificial", "asistente"]
        },
        "chatgpt": {
            "url": "https://chatgpt.com/",
            "copy_prompt": true,
            "auto_paste": true,
            "auto_submit": true,
            "submit_delay_ms": 2000,
            "focus_input_click": [0.5, 0.85],
            "title_hint": "ChatGPT",
            "new_window": false,
            "default_profile": "Personal",
            "aliases": ["gpt", "chat"]
        },
        "claude": {
            "url": "https://claude.ai/new",
            "copy_prompt": true,
            "auto_paste": true,
            "auto_submit": true,
            "submit_delay_ms": 2600,
            "focus_input_click": [0.5, 0.56],
            "title_hint": "Claude",
            "new_window": true,
            "default_profile": ""
        },
        "perplexity": {
            "url": "https://www.perplexity.ai/",
            "search_url": "https://www.perplexity.ai/search?q={query}",
            "copy_prompt": true,
            "auto_paste": false,
            "auto_submit": false,
            "title_hint": "Perplexity",
            "new_window": true,
            "default_profile": ""
        },
        "github": {
            "url": "https://github.com/",
            "search_url": "https://github.com/search?q={query}",
            "default_profile": "",
            "title_hint": "GitHub",
            "new_window": true
        }
    }
}
```

### core\ai_engine.py
```py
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

    def plan_request(
        self,
        user_request: str,
        settings: dict,
        observations: list[dict] | None = None,
    ) -> dict:
        if not self.client.is_available():
            return {
                "ok": False,
                "steps": [],
                "done": True,
                "message": "Ollama no está ejecutándose. Ábrelo o inicia 'ollama serve'.",
            }

        context = self.memory.get_context()
        raw_plan = self.planner.create_plan(
            user_request,
            settings=settings,
            context=context,
            observations=observations,
        )
        ok, steps, message = self.validator.validate(
            raw_plan,
            settings=settings,
            allow_empty_done=bool(observations),
        )

        sensitive_steps = self.validator.get_sensitive_steps(steps) if ok else []
        return {
            "ok": ok,
            "goal": raw_plan.get("goal", user_request),
            "steps": steps,
            "done": bool(raw_plan.get("done", True)),
            "sensitive_steps": sensitive_steps,
            "metrics": self.client.last_metrics,
            "message": raw_plan.get("message") or message if ok else message,
        }
```

### core\command_registry.py
```py
import subprocess
import sys
import threading
from pathlib import Path

from core.resource_tracker import ResourceTracker
from core.tool_spec import ToolResult, ToolSpec
from tools.applications import ApplicationTool
from tools.browser import BrowserTool
from tools.files import FileTool
from tools.folders import FolderTool
from tools.processes import ProcessTool
from tools.projects import ProjectTool
from tools.web_tools import WebTools
from tools.win32_helper import find_new_or_matching_window, list_visible_hwnds


class CommandRegistry:
    def __init__(self):
        self._tools: dict[str, ToolSpec] = {}

    def register_tool(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def register(self, action_name: str, handler) -> None:
        self._tools[action_name] = ToolSpec(
            name=action_name,
            description=action_name,
            parameters={},
            handler=handler,
        )

    def get(self, action_name: str):
        spec = self._tools.get(action_name)
        return spec.handler if spec else None

    def get_spec(self, action_name: str) -> ToolSpec | None:
        return self._tools.get(action_name)

    def list_specs(self) -> list[ToolSpec]:
        return list(self._tools.values())


def build_default_registry(settings: dict, memory=None) -> CommandRegistry:
    registry = CommandRegistry()

    apps = ApplicationTool(settings)
    folders = FolderTool(settings)
    files = FileTool(settings)
    projects = ProjectTool(settings)
    processes = ProcessTool(settings)
    browser = BrowserTool(settings)
    web = WebTools(settings)
    tracker = ResourceTracker()
    rm_cfg = settings.get("resource_management", {})
    max_active = int(rm_cfg.get("max_active_tracked", 3))

    def _track_with_window(fn, key: str, kind: str, label: str, ttl_key: str, title_hint: str = "", default_ttl: int = 600) -> str:
        before = list_visible_hwnds()
        res = fn()
        hwnd = find_new_or_matching_window(title_hint=title_hint, previous_hwnds=before, timeout=1.5)
        notes = tracker.register(
            key=key,
            kind=kind,
            label=label,
            hwnd=hwnd,
            ttl_seconds=int(rm_cfg.get(ttl_key, default_ttl)),
            max_active=max_active,
        )
        return f"{res} ({'; '.join(notes)})" if notes else res

    def handle_open_web(step: dict) -> str:
        res = web.open_site(
            site=step.get("site", ""),
            query=step.get("query", ""),
            prompt=step.get("prompt", ""),
            profile=step.get("profile", ""),
            url=step.get("url", ""),
        )
        label = step.get("site") or step.get("url") or "web"
        notes = tracker.register(
            key=f"web:{label}",
            kind="web",
            label=f"Web {label}",
            hwnd=web.last_hwnd,
            ttl_seconds=int(rm_cfg.get("web_ttl_seconds", 300)),
            max_active=max_active,
            close_previous_same_kind=bool(rm_cfg.get("replace_previous_web", True)),
        )
        return f"{res} ({'; '.join(notes)})" if notes else res

    def handle_cleanup_resources(step: dict) -> str:
        mode = step.get("mode", "all")
        if mode == "last":
            return tracker.close_last()
        closed = tracker.close_all()
        if not closed:
            return "No había recursos temporales abiertos por el asistente."
        return "Recursos cerrados para liberar PC: " + ", ".join(closed)

    def handle_search_content(step: dict) -> ToolResult:
        from tools.content_search import ContentSearchTool

        query = step.get("query", "")
        matches = ContentSearchTool().search(
            query=query,
            extension=step.get("extension"),
            limit=5,
        )
        if not matches:
            return ToolResult(True, f"No se encontró contenido coincidente para '{query}'.", [])
        lines = [f"Coincidencias de contenido para '{query}':"]
        for idx, m in enumerate(matches, 1):
            lines.append(f"  {idx}. {m['path']}\n     ...{m['snippet']}...")
        return ToolResult(True, "\n".join(lines), matches)

    def handle_run_tool(step: dict) -> str:
        target = step.get("target")
        if target == "path_manager":
            if threading.current_thread() is not threading.main_thread():
                script_path = Path(__file__).resolve().parent.parent / "tools" / "path_manager.py"
                python_exe = sys.executable.replace("pythonw.exe", "python.exe")
                subprocess.Popen([python_exe, str(script_path)], cwd=str(script_path.parent))
                return "Selector de carpetas de path_manager iniciado."
            from tools.path_manager import PathManager

            manager = PathManager()
            folder = manager.select_folder()
            if not folder:
                return "Escaneo cancelado por el usuario."
            results = manager.scan(folder, recursive=True)
            manager.export_json()
            manager.export_csv()
            return f"Rutas extraídas: {len(results)} desde {folder}"
        raise ValueError(f"Herramienta no registrada: {target}")

    def handle_open_file(step: dict) -> str:
        if "target" in step:
            return _track_with_window(
                lambda: files.open_configured_file(step["target"]),
                key=f"file:{step['target']}",
                kind="file",
                label=step["target"],
                ttl_key="app_ttl_seconds",
            )
        if "path" in step:
            name = Path(step["path"]).name
            return _track_with_window(
                lambda: files.open_path(step["path"]),
                key=f"file:{step['path']}",
                kind="file",
                label=name,
                ttl_key="app_ttl_seconds",
                title_hint=Path(step["path"]).stem,
            )
        return _track_with_window(
            lambda: files.open_by_query(step["query"], step.get("extension")),
            key=f"file:{step['query']}",
            kind="file",
            label=step["query"],
            ttl_key="app_ttl_seconds",
        )

    def handle_find_file(step: dict) -> ToolResult:
        query = step.get("query", "")
        matches = files.find_files(
            query=query,
            extension=step.get("extension"),
            limit=5,
        )
        if not matches:
            return ToolResult(True, f"No se encontraron archivos para '{query}'", [])
        lines = [f"Resultados para '{query}':"]
        for idx, item in enumerate(matches, 1):
            lines.append(f"  {idx}. {item['path']} (score: {item['score']})")
        return ToolResult(True, "\n".join(lines), matches)

    def handle_refresh_index(step: dict) -> str:
        from tools.app_discoverer import AppDiscoverer
        from tools.path_manager import PathManager

        pm = PathManager()
        paths_items = pm.scan_allowed_roots()
        pm.export_json()
        apps_data = AppDiscoverer().build_index()
        return f"Índice actualizado: {apps_data['total']} apps/juegos, {len(paths_items)} archivos/carpetas."

    def handle_list_skills(step: dict) -> ToolResult:
        if memory is None:
            return ToolResult(True, "No hay memoria de habilidades cargada.", [])
        skills = memory.list_skills()
        if not skills:
            return ToolResult(True, "Todavía no me has enseñado habilidades nuevas.", [])
        lines = ["Habilidades aprendidas:"]
        for s in skills:
            lines.append(f"  - '{s['trigger']}' ({len(s['steps'])} paso(s), usada {s.get('uses', 0)} vez/veces)")
        return ToolResult(True, "\n".join(lines), skills)

    def handle_check_status(step: dict) -> ToolResult:
        active = [
            f"{k} ({exe})"
            for k, exe in settings.get("processes", {}).items()
            if processes.is_running(exe)
        ]
        tracked = tracker.list_active()
        ctx = memory.get_context() if memory else {}
        msg = (
            f"Apps activas: {', '.join(active) if active else 'ninguna'}\n"
            f"Ventanas rastreadas: {len(tracked)} | "
            f"Proyecto activo: {ctx.get('active_project') or 'ninguno'} | "
            f"Última app: {ctx.get('last_application') or 'ninguna'}"
        )
        return ToolResult(True, msg, {"active_processes": active, "tracked": tracked, "context": ctx})

    registry.register_tool(ToolSpec("open_app", "Abre app configurada", {"target": "str"}, lambda s: _track_with_window(lambda: apps.open_app(s["target"]), f"app:{s['target']}", "app", s["target"], "app_ttl_seconds", s["target"])))
    registry.register_tool(ToolSpec("open_discovered_app", "Abre app descubierta", {"target": "str", "kind": "str"}, lambda s: _track_with_window(lambda: apps.open_discovered(s["target"], s["kind"], s.get("name", "")), f"app:{s.get('name') or s['target']}", "app", s.get("name") or s["target"], "app_ttl_seconds", s.get("name", ""))))
    registry.register_tool(ToolSpec("run_script", "Ejecuta script autorizado", {"target": "str"}, lambda s: apps.run_script(s["target"]), risk_level="high", requires_confirmation=True))
    registry.register_tool(ToolSpec("open_resource", "Abre carpeta configurada", {"target": "str"}, lambda s: _track_with_window(lambda: folders.open_resource(s["target"]), f"folder:{s['target']}", "folder", s["target"], "folder_ttl_seconds")))
    registry.register_tool(ToolSpec("open_folder", "Abre carpeta por ruta o búsqueda", {"path": "str?"}, lambda s: _track_with_window(lambda: folders.open_path(s["path"]) if "path" in s else folders.open_by_query(s["query"]), f"folder:{s.get('path') or s.get('query')}", "folder", s.get("path") or s.get("query"), "folder_ttl_seconds", Path(s["path"]).name if "path" in s else s.get("query", ""))))
    registry.register_tool(ToolSpec("open_file", "Abre archivo autorizado", {"path": "str?"}, handle_open_file))
    registry.register_tool(ToolSpec("find_file", "Busca archivos por nombre", {"query": "str", "extension": "str?"}, handle_find_file))
    registry.register_tool(ToolSpec("search_content", "Busca texto dentro de documentos", {"query": "str", "extension": "str?"}, handle_search_content))
    registry.register_tool(ToolSpec("open_project", "Abre proyecto en VS Code", {"query": "str"}, lambda s: _track_with_window(lambda: projects.open_project(s["query"]), f"project:{s['query']}", "project", s["query"], "app_ttl_seconds", "Visual Studio Code")))
    registry.register_tool(ToolSpec("close_process", "Cierra proceso abierto", {"target": "str"}, lambda s: processes.close_process(s["target"]), risk_level="medium", requires_confirmation=True))
    registry.register_tool(ToolSpec("run_tool", "Ejecuta herramienta interna", {"target": "str"}, handle_run_tool))
    registry.register_tool(ToolSpec("refresh_index", "Reindexa apps y archivos", {}, handle_refresh_index))
    registry.register_tool(ToolSpec("list_skills", "Lista habilidades aprendidas", {}, handle_list_skills))
    registry.register_tool(ToolSpec("check_status", "Consulta estado y apps activas", {}, handle_check_status))
    registry.register_tool(ToolSpec("cleanup_resources", "Cierra recursos temporales abiertos", {"mode": "str?"}, handle_cleanup_resources))
    registry.register_tool(ToolSpec("open_browser", "Abre navegador con perfil/URL", {"profile": "str?", "url": "str?"}, lambda s: browser.open_chrome(s.get("profile", ""), s.get("url", ""))))
    registry.register_tool(ToolSpec("open_web", "Abre sitio de web_sites.json", {"site": "str?", "query": "str?", "prompt": "str?", "profile": "str?", "url": "str?"}, handle_open_web))

    return registry
```

### core\command_router.py
```py
import json
import re
import time
from pathlib import Path
from core.ai_engine import AIEngine
from core.command_registry import build_default_registry
from core.context_manager import ContextManager
from core.execution_engine import ExecutionEngine
from core.memory_manager import MemoryManager
from core.resource_resolver import ResourceResolver
from voice.voice_listener import CLOSE_VERBS, OPEN_VERBS, SEARCH_VERBS, interpret_instruction, normalize_text
from core.skill_commands import SkillCommandHandler
from tools.web_tools import WebTools

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"

SPLIT_CONNECTOR_RE = re.compile(
    r"\s*(?:,|(?:\s+y\s+(?:despu[eé]s|luego)\s+)|(?:\s+(?:despu[eé]s|luego)\s+)|(?:\s+y\s+))\s*",
    flags=re.IGNORECASE,
)

BLOCKED_PHRASE_WORDS = ("powershell", "cmd ", "formatea", "borra ", "elimina ", "regedit")


def load_json(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


class CommandRouter:
    def __init__(self, confirm_handler=None, output_handler=None):
        self.memory = MemoryManager()
        self.context = ContextManager(self.memory)
        self.ai_engine = AIEngine(self.memory)
        self.access = self.ai_engine.validator.access
        self.resolver = ResourceResolver()
        self.confirm_handler = confirm_handler or self._default_confirm
        self.output_handler = output_handler or (lambda msg: print(msg, flush=True))
        self.skill_handler = SkillCommandHandler(self)


    
    
    def _emit(self, msg: str) -> None:
        if msg is not None:
            self.output_handler(str(msg))


    def _record_unknown_phrase(self, phrase: str) -> None:
        unknown_file = CONFIG_DIR / "unknown_phrases.json"
        try:
            phrases_data = load_json(unknown_file) if unknown_file.is_file() else {"unknown_phrases": []}
            if not any(p.get("phrase") == phrase for p in phrases_data["unknown_phrases"]):
                phrases_data["unknown_phrases"].append({
                    "phrase": phrase,
                    "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
                })
                unknown_file.write_text(json.dumps(phrases_data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _default_confirm(self, steps: list[dict]) -> bool:
        desc = ", ".join(
            f"{s.get('action')}({s.get('target') or s.get('query') or ''})"
            for s in steps
        )
        try:
            ans = input(f"[CONFIRMACIÓN] ¿Ejecutar acción sensible [{desc}]? [s/N]: ").strip().lower()
            return ans in {"s", "si", "sí", "y", "yes"}
        except Exception:
            return False

    def _build_runtime(self):
        settings = load_json(CONFIG_DIR / "settings.json")
        catalog = load_json(CONFIG_DIR / "commands.json")
        registry = build_default_registry(settings, memory=self.memory)
        engine = ExecutionEngine(registry, catalog)
        return settings, catalog, engine

    def _expand_command_to_steps(self, command_id: str, catalog: dict) -> list[dict]:
        command = catalog.get("commands", {}).get(command_id)
        if not command:
            raise ValueError(f"Comando no registrado: {command_id}")
        if command.get("action") == "sequence":
            steps = []
            for sub_id in command.get("steps", []):
                steps.extend(self._expand_command_to_steps(sub_id, catalog) if isinstance(sub_id, str) else [sub_id])
            return steps
        return [command]

    def _try_deterministic_plan(self, phrase: str, settings: dict, catalog: dict) -> list[dict] | None:
        norm_full = normalize_text(phrase)
        if not norm_full:
            return None

        for ws_key in settings.get("workspaces", {}):
            ws_norm = normalize_text(ws_key)
            if norm_full == ws_norm or norm_full.endswith(f" {ws_norm}"):
                if any(w in norm_full.split() for w in ("prepara", "abre", "inicia", "activa", "entorno", "modo")):
                    return self.resolver.resolve_open_target(ws_key, settings)

        raw_parts = [p.strip() for p in SPLIT_CONNECTOR_RE.split(phrase) if p.strip()]
        parts = [normalize_text(p) for p in raw_parts if normalize_text(p)]
        if len(parts) <= 1:
            return None

        first_words = parts[0].split()
        inherited_verb = first_words[0] if first_words and first_words[0] in (OPEN_VERBS | CLOSE_VERBS | SEARCH_VERBS) else ""

        steps: list[dict] = []
        for idx, part in enumerate(parts):
            parsed = interpret_instruction(part, settings=settings, catalog=catalog)
            if (not parsed or parsed.get("intent") in {"open_any", "search"}) and idx > 0 and inherited_verb:
                part_first = part.split()[0]
                if part_first not in (OPEN_VERBS | CLOSE_VERBS | SEARCH_VERBS):
                    parsed = interpret_instruction(f"{inherited_verb} {part}", settings=settings, catalog=catalog)

            if not parsed or parsed.get("intent") not in {"command", "step", "preference"}:
                return None

            resolved = self.context.resolve(parsed, settings=settings)
            if not resolved:
                return None
            if resolved["intent"] == "command":
                steps.extend(self._expand_command_to_steps(resolved["command_id"], catalog))
            elif resolved["intent"] == "step":
                steps.append(resolved["step"])
            else:
                return None

        merged_steps: list[dict] = []
        i = 0
        while i < len(steps):
            curr = steps[i]
            nxt = steps[i + 1] if i + 1 < len(steps) else None
            if (
                curr.get("action") == "open_browser"
                and curr.get("profile")
                and not curr.get("url")
                and nxt
                and nxt.get("action") == "open_web"
                and not nxt.get("profile")
            ):
                merged_steps.append({**nxt, "profile": curr["profile"]})
                i += 2
                continue
            merged_steps.append(curr)
            i += 1

        return merged_steps

    def _validate_and_execute_plan(
        self,
        steps: list[dict],
        raw_phrase: str,
        settings: dict,
        engine: ExecutionEngine,
        goal: str = "",
        ai_metrics: dict | None = None,
        trace_out: list[dict] | None = None,
    ) -> bool:
        for idx, step in enumerate(steps, 1):
            if step.get("action") == "run_tool":
                continue
            ok, reason = self.access.authorize_step(step, settings)
        # Auto-aprendizaje: Registrar frase no entendida
        unknown_file = CONFIG_DIR / "unknown_phrases.json"
        try:
            phrases_data = load_json(unknown_file) if unknown_file.is_file() else {"unknown_phrases": []}
            if not any(p.get("phrase") == phrase for p in phrases_data["unknown_phrases"]):
                phrases_data["unknown_phrases"].append({
                    "phrase": phrase,
                    "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
                })
                unknown_file.write_text(json.dumps(phrases_data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

            if not ok:
                msg = f"Paso {idx} rechazado por seguridad: {reason}"
                self.memory.record_execution(raw_phrase, step.get("action", "unknown"), "", False, msg)
                self._emit(msg)
                return False

        sensitive = [s for s in steps if self.access.requires_confirmation(s)]
        if sensitive and not self.confirm_handler(sensitive):
            msg = "Ejecución cancelada por el usuario (acción sensible)."
            self.memory.record_execution(raw_phrase, "confirm_cancel", "", False, msg)
            self._emit(msg)
            return False

        t_tools_0 = time.perf_counter()
        done: list[str] = []
        failed: list[str] = []

        for step in steps:
            action = step.get("action", "unknown")
            target = str(step.get("target") or step.get("site") or step.get("query") or step.get("prompt") or step.get("path") or step.get("url") or "")
            try:
                if action == "open_web" and not step.get("profile"):
                    found_site = WebTools(settings).find_site(step.get("site", ""))
                    site_def_prof = found_site[1].get("default_profile") if found_site else ""
                    if not site_def_prof and self.memory.recall("last_profile"):
                        step = {**step, "profile": self.memory.recall("last_profile")}
                result = engine.execute_step(step)
                self.memory.record_execution(raw_phrase, action, target, True, result)
                
                done.append(result)
                if action == "open_browser" and step.get("profile"):
                 self.memory.remember("last_profile", step["profile"])
                elif action == "open_web":
                 if step.get("site"):
                     self.memory.remember("last_site", step["site"])
                 if step.get("profile"):
                     self.memory.remember("last_profile", step["profile"])
                if trace_out is not None:
                    trace_out.append({"step": f"{action}({target})", "ok": True, "result": str(result)[:550]})
                self._emit(result)
            except Exception as error:
                err_msg = str(error)
                self.memory.record_execution(raw_phrase, action, target, False, err_msg)
                failed.append(f"{action}({target}): {err_msg}")
                if trace_out is not None:
                    trace_out.append({"step": f"{action}({target})", "ok": False, "result": err_msg[:260]})
                self._emit(f"Error: {err_msg}")

        tools_s = round(time.perf_counter() - t_tools_0, 2)
        if ai_metrics is not None or len(steps) > 1:
            metrics_txt = (
                f" | IA: {ai_metrics.get('wall_s')}s (load={ai_metrics.get('load_s')}s, "
                f"prompt={ai_metrics.get('prompt_eval_s')}s, eval={ai_metrics.get('eval_s')}s)"
                if ai_metrics else ""
            )
            self._emit(f"[RESUMEN] {goal or raw_phrase} -> OK={len(done)}, Error={len(failed)} | Herramientas: {tools_s}s{metrics_txt}")
        if not failed and steps:
          self.memory.remember("last_steps", steps)
        return len(failed) == 0

    def run_command_id(self, command_id: str, raw_input: str | None = None) -> str:
        try:
            settings, catalog, engine = self._build_runtime()
            steps = self._expand_command_to_steps(command_id, catalog)
            ok = self._validate_and_execute_plan(steps, raw_input or command_id, settings, engine)
            return "OK" if ok else "Error"
        except Exception as error:
            msg = f"Error: {error}"
            self.memory.record_execution(raw_input or command_id, "unknown", command_id, False, str(error))
            self._emit(msg)
            return msg

    def _run_with_ai(self, phrase: str, settings: dict, engine: ExecutionEngine) -> bool:
        observations: list[dict] = []
        executed_ok_keys: set[str] = set()
        last_ok = False

        for round_idx in range(1, 4):
            self._emit(f"[AI] Consultando planificador local (ronda {round_idx}/3)...")
            try:
                plan_result = self.ai_engine.plan_request(
                    phrase,
                    settings=settings,
                    observations=observations or None,
                )
            except Exception as error:
                msg = f"Error en motor de IA: {error}"
                self.memory.record_execution(phrase, "ai_plan", "", False, msg)
                self._emit(msg)
                return False

            if not plan_result["ok"]:
                self.memory.record_execution(phrase, "ai_plan", "", False, plan_result["message"])
                self._emit(plan_result["message"])
                return False

            steps = [
                s for s in plan_result["steps"]
                if f"{s.get('action')}({s.get('target') or s.get('site') or s.get('query') or s.get('prompt') or s.get('path') or ''})" not in executed_ok_keys
]
            if not steps:
                self._emit(plan_result["message"])
                return True

            round_trace: list[dict] = []
            last_ok = self._validate_and_execute_plan(
                steps=steps,
                raw_phrase=phrase,
                settings=settings,
                engine=engine,
                goal=plan_result.get("goal", ""),
                ai_metrics=plan_result.get("metrics"),
                trace_out=round_trace,
            )
            observations.extend(round_trace)
            for item in round_trace:
                if item["ok"]:
                    executed_ok_keys.add(item["step"])

            exploratory = any(s.get("action") in {"find_file", "search_content"} for s in steps)
            if last_ok and (plan_result.get("done", True) or not exploratory):
             return True
            if not round_trace:
                return False

        return last_ok

    def run_phrase(self, phrase: str) -> bool:
        phrase = phrase.strip()
        if len(phrase) >= 2 and phrase[0] == phrase[-1] and phrase[0] in {'"', "'"}:
            phrase = phrase[1:-1].strip()

        settings, catalog, engine = self._build_runtime()
        from core.resource_tracker import ResourceTracker
        ResourceTracker().close_expired()
        parsed_preview = interpret_instruction(phrase, settings=settings, catalog=catalog)
        is_web_query = bool(
            parsed_preview
            and (
                (parsed_preview.get("intent") == "step" and parsed_preview.get("step", {}).get("action") == "open_web")
                or (parsed_preview.get("intent") == "context" and parsed_preview.get("target_type") == "ask_last_site")
            )
        )

        lower_norm = f" {normalize_text(phrase)} "
        if not is_web_query and any(w in lower_norm for w in BLOCKED_PHRASE_WORDS):
            msg = "Bloqueado por seguridad: no está permitido ejecutar comandos del sistema ni borrar archivos."
            self.memory.record_execution(phrase, "security_block", "", False, msg)
            self._emit(msg)
            return False

        skill_cmd = self.skill_handler.handle(phrase, settings, catalog)
        if skill_cmd is not None:
            return skill_cmd

        learned = self.memory.find_skill(phrase)
        if learned:
            self._emit(f"[SKILL] Ejecutando '{learned['trigger']}'...")
            ok = self._validate_and_execute_plan(learned["steps"], phrase, settings, engine)
            if ok:
                self.memory.mark_skill_used(learned["key"])
            return ok

        det_steps = self._try_deterministic_plan(phrase, settings, catalog)
        if det_steps:
            return self._validate_and_execute_plan(det_steps, phrase, settings, engine)

        parsed = interpret_instruction(phrase, settings=settings, catalog=catalog)
        if not parsed:
            self._record_unknown_phrase(phrase)
            return self._run_with_ai(phrase, settings=settings, engine=engine)

        resolved = self.context.resolve(parsed, settings=settings)
        if not resolved:
            self._record_unknown_phrase(phrase)
            return self._run_with_ai(phrase, settings=settings, engine=engine)

        intent = resolved["intent"]
        if intent == "response":
            self._emit(resolved["message"])
            return True

        if intent == "command":
            steps = self._expand_command_to_steps(resolved["command_id"], catalog)
            return self._validate_and_execute_plan(steps, phrase, settings, engine)

        if intent == "step":
            return self._validate_and_execute_plan([resolved["step"]], phrase, settings, engine)

        if intent == "search":
            if resolved["item_type"] == "folder":
                if resolved["open_best"]:
                    from tools.folders import FolderTool
                    matches = FolderTool(settings).finder.find(query=resolved["query"], item_type="folder", limit=1)
                    if not matches:
                        self._emit(f"No se encontró la carpeta: {resolved['query']}")
                        return False
                    step = {"action": "open_folder", "path": matches[0]["path"]}
                else:
                    step = {"action": "open_folder", "query": resolved["query"]}
            elif resolved["open_best"]:
                from tools.files import FileTool
                matches = FileTool(settings).find_files(
                    query=resolved["query"],
                    extension=resolved.get("extension"),
                    limit=1,
                )
                if not matches:
                    self._emit(f"No se encontró el archivo: {resolved['query']}")
                    return False
                step = {"action": "open_file", "path": matches[0]["path"]}
            else:
                step = {"action": "find_file", "query": resolved["query"], "extension": resolved.get("extension")}
            return self._validate_and_execute_plan([step], phrase, settings, engine)

        if intent == "open_any":
            query = resolved["query"]
            from tools.files import FileTool
            from tools.folders import FolderTool

            file_matches = FileTool(settings).find_files(query=query, limit=1)
            if file_matches:
                return self._validate_and_execute_plan(
                    [{"action": "open_file", "path": file_matches[0]["path"]}],
                    phrase,
                    settings,
                    engine,
                )
            folder_matches = FolderTool(settings).finder.find(query=query, item_type="folder", limit=1)
            if folder_matches:
                return self._validate_and_execute_plan(
                    [{"action": "open_folder", "path": folder_matches[0]["path"]}],
                    phrase,
                    settings,
                    engine,
                )
            self._record_unknown_phrase(phrase)
            return self._run_with_ai(phrase, settings=settings, engine=engine)

        self._record_unknown_phrase(phrase)
        return self._run_with_ai(phrase, settings=settings, engine=engine)
    
    def run_step(self, step: dict, raw_input: str = "") -> bool:
        settings, _, engine = self._build_runtime()
        label = raw_input or f"{step.get('action')}({step.get('path') or step.get('target') or ''})"
        return self._validate_and_execute_plan([step], label, settings, engine)
```

### core\context_manager.py
```py
from core.memory_manager import MemoryManager


class ContextManager:
    def __init__(self, memory: MemoryManager):
        self.memory = memory

    def _format_current_context(self) -> str:
        ctx = self.memory.get_context()
        active_project = ctx.get("active_project") or "ninguno"
        last_app = ctx.get("last_application") or "ninguna"
        last_resource = ctx.get("last_resource") or "ninguna"
        last_cmd = ctx.get("last_command") or "ninguna"
        return (
            f"Contexto actual:\n"
            f"  - Proyecto activo: {active_project}\n"
            f"  - Última aplicación: {last_app}\n"
            f"  - Última carpeta/recurso: {last_resource}\n"
            f"  - Última orden: {last_cmd}"
        )

    def _format_recent_history(self) -> str:
        events = self.memory.get_history(limit=5)
        if not events:
            return "Todavía no hay historial de acciones."
        lines = ["Últimas acciones:"]
        for ev in events:
            icon = "OK" if ev.get("success") else "ERROR"
            lines.append(f"  - [{icon}] {ev.get('input')} -> {ev.get('intent')} ({ev.get('target')})")
        return "\n".join(lines)

    def _format_recent_errors(self) -> str:
        errors = self.memory.get_errors(limit=5)
        if not errors:
            return "No hay errores registrados recientemente."
        lines = ["Últimos errores:"]
        for err in errors:
            lines.append(f"  - {err.get('timestamp')}: {err.get('input')} -> {err.get('message')}")
        return "\n".join(lines)

    def resolve(self, parsed: dict | None, settings: dict) -> dict | None:
        if not parsed:
            return None

        intent = parsed["intent"]

        # 1. Consultas directas a la memoria
        if intent == "memory_query":
            qtype = parsed.get("query_type")
            if qtype == "recent_history":
                return {"intent": "response", "message": self._format_recent_history()}
            if qtype == "recent_errors":
                return {"intent": "response", "message": self._format_recent_errors()}
            return {"intent": "response", "message": self._format_current_context()}

        # 2. Preferencias (ej: "abre mi editor", "cierra mi navegador")
        if intent == "preference":
            pref_key = parsed["pref_key"]
            target = self.memory.get_preference(pref_key)
            if not target:
                return {"intent": "response", "message": f"No hay preferencia configurada para {pref_key}."}
            return {
                "intent": "step",
                "step": {"action": parsed["action"], "target": target},
            }

        # 3. Órdenes dependientes de contexto previo
        if intent == "context":
            target_type = parsed.get("target_type")
            
            if target_type == "ask_last_site":
             last_site = self.memory.recall("last_site")
             if not last_site:
                 return {"intent": "response", "message": "Primero abre una página o IA (ej: 'abre gemini' o 'abre chatgpt')."}
             step = {"action": "open_web", "site": last_site, "prompt": parsed.get("prompt", "")}
             last_prof = self.memory.recall("last_profile")
             if last_prof:
                 step["profile"] = last_prof
             return {"intent": "step", "step": step}

            if target_type == "last_project":
                project = self.memory.recall("last_project") or self.memory.get_preference("default_project")
                if not project:
                    return {"intent": "response", "message": "No recuerdo ningún proyecto reciente."}
                return {"intent": "step", "step": {"action": "open_project", "query": project}}

            if target_type == "project_folder":
                project = self.memory.recall("active_project") or self.memory.recall("last_project")
                if not project:
                    return {"intent": "response", "message": "No hay ningún proyecto activo para abrir su carpeta."}
                projects_cfg = settings.get("projects", {})
                if project in projects_cfg:
                    return {"intent": "step", "step": {"action": "open_folder", "path": projects_cfg[project]}}
                return {"intent": "step", "step": {"action": "open_folder", "query": project}}

            if target_type == "last_file":
                last_file = self.memory.recall("last_file")
                if not last_file:
                    return {"intent": "response", "message": "No recuerdo ningún archivo abierto recientemente."}
                if last_file in settings.get("files", {}):
                    return {"intent": "step", "step": {"action": "open_file", "target": last_file}}
                return {"intent": "step", "step": {"action": "open_file", "query": last_file}}

            if target_type == "last_app_close":
                last_app = self.memory.recall("last_application")
                if not last_app:
                    return {"intent": "response", "message": "No recuerdo ninguna aplicación abierta recientemente."}
                return {"intent": "step", "step": {"action": "close_process", "target": last_app}}

            if target_type == "repeat_last":
                last_action = self.memory.recall("last_action")
                last_target = self.memory.recall("last_target")
                if not last_action or not last_target:
                    return {"intent": "response", "message": "No hay una acción anterior para repetir."}
                if last_action == "open_project":
                    return {"intent": "step", "step": {"action": "open_project", "query": last_target}}
                return {"intent": "step", "step": {"action": last_action, "target": last_target}}

        return parsed
```

### core\execution_engine.py
```py
from core.command_registry import CommandRegistry
from core.tool_spec import ToolResult


class ExecutionEngine:
    def __init__(self, registry: CommandRegistry, catalog: dict):
        self.registry = registry
        self.commands = catalog.get("commands", {})

    def execute_step_structured(self, step: dict) -> ToolResult:
        action = step.get("action")

        if action == "sequence":
            results: list[str] = []
            for sub_step in step.get("steps", []):
                if isinstance(sub_step, str):
                    cmd_def = self.commands.get(sub_step)
                    if not cmd_def:
                        raise ValueError(f"Paso de secuencia no encontrado: {sub_step}")
                    results.append(self.execute_step(cmd_def))
                else:
                    results.append(self.execute_step(sub_step))
            return ToolResult(True, "\n".join(results), results)

        handler = self.registry.get(action)
        if not handler:
            raise ValueError(f"Acción no soportada: {action}")

        raw = handler(step)
        if isinstance(raw, ToolResult):
            if not raw.ok:
                raise RuntimeError(raw.message)
            return raw
        return ToolResult(True, str(raw), raw)

    def execute_step(self, step: dict) -> str:
        return self.execute_step_structured(step).message
```

### core\memory_manager.py
```py
from pathlib import Path
from memory.long_term import LongTermMemory
from memory.preferences import PreferencesMemory
from memory.short_term import ShortTermMemory
from memory.learned_skills import LearnedSkillsMemory

BASE_DIR = Path(__file__).resolve().parent.parent
MEMORY_DIR = BASE_DIR / "data" / "memory"


class MemoryManager:
    def __init__(self, memory_dir: Path | None = None):
        target_dir = memory_dir or MEMORY_DIR
        self.short_term = ShortTermMemory(target_dir / "context.json")
        self.long_term = LongTermMemory(target_dir / "history.json")
        self.preferences = PreferencesMemory(target_dir / "preferences.json")
        self.learned_skills = LearnedSkillsMemory(target_dir / "learned_skills.json")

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
```

### core\planner.py
```py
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
```

### core\plan_validator.py
```py
from core.resource_resolver import ResourceResolver
from security.access_controller import AccessController


class PlanValidator:
    def __init__(
        self,
        access_controller: AccessController | None = None,
        resolver: ResourceResolver | None = None,
    ):
        self.access = access_controller or AccessController()
        self.resolver = resolver or ResourceResolver()

    def validate(
        self,
        plan: dict,
        settings: dict,
        allow_empty_done: bool = False,
    ) -> tuple[bool, list[dict], str]:
        if not isinstance(plan, dict):
            return False, [], "El plan generado no tiene formato de objeto."

        raw_steps = plan.get("steps")
        if not isinstance(raw_steps, list):
            return False, [], "El plan no contiene una lista de pasos válida."

        if not raw_steps:
            if allow_empty_done and plan.get("done") is True:
                return True, [], plan.get("message") or "Tarea completada."
            return False, [], plan.get("message") or "La IA no encontró acciones seguras para ejecutar."

        if len(raw_steps) > self.access.max_steps:
            return False, [], f"El plan supera el límite de {self.access.max_steps} pasos."

        validated_steps: list[dict] = []
        for idx, raw_step in enumerate(raw_steps, 1):
            if not isinstance(raw_step, dict):
                return False, [], f"El paso {idx} no es válido."

            try:
                internal_steps = self.resolver.resolve_step(raw_step, settings)
            except ValueError as error:
                return False, [], f"Paso {idx} rechazado: {error}"

            for internal_step in internal_steps:
                ok, reason = self.access.authorize_step(internal_step, settings)
                if not ok:
                    return False, [], f"Paso {idx} rechazado: {reason}"
                validated_steps.append(internal_step)

        return True, validated_steps, "Plan validado."

    def get_sensitive_steps(self, steps: list[dict]) -> list[dict]:
        return [s for s in steps if self.access.requires_confirmation(s)]
```

### core\resource_resolver.py
```py
import re
import unicodedata
from pathlib import Path

WINDOWS_PATH_RE = re.compile(r"^[a-zA-Z]:[/\\]")


def _norm(text: str) -> str:
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^\w\s]", " ", text).replace("_", " ")
    return " ".join(text.split())


class ResourceResolver:
    def __init__(self):
        from security.path_validator import PathValidator
        from tools.app_discoverer import AppDiscoverer
        from tools.file_finder import FileFinder

        self.app_discoverer = AppDiscoverer()
        self.file_finder = FileFinder()
        self.path_validator = PathValidator(Path(__file__).resolve().parent.parent / "security" / "permissions.json")

    def _find_exact_key(self, name: str, section: dict) -> str | None:
        target_norm = _norm(name)
        if not target_norm:
            return None
        for key in section:
            if _norm(key) == target_norm:
                return key
        return None

    def resolve_open_target(self, target: str, settings: dict) -> list[dict]:
        # 1. ¿Es un workspace configurado?
        ws_key = self._find_exact_key(target, settings.get("workspaces", {}))
        if ws_key:
            expanded: list[dict] = []
            for item in settings["workspaces"][ws_key]:
                expanded.extend(self.resolve_open_target(item, settings))
            return expanded

        # 2. ¿Es una aplicación, proyecto, carpeta o archivo autorizado en settings.json?
        app_key = self._find_exact_key(target, settings.get("applications", {}))
        if app_key:
            return [{"action": "open_app", "target": app_key}]

        proj_key = self._find_exact_key(target, settings.get("projects", {}))
        if proj_key:
            return [{"action": "open_project", "query": proj_key}]

        res_key = self._find_exact_key(target, settings.get("resources", {}))
        if res_key:
            return [{"action": "open_resource", "target": res_key}]

        file_key = self._find_exact_key(target, settings.get("files", {}))
        if file_key:
            return [{"action": "open_file", "target": file_key}]

        # 2b. ¿Es una ruta directa de Windows (ej. devuelta por find en una observación)?
        if WINDOWS_PATH_RE.match(target) or target.startswith(("\\\\", "~")):
            ok, reason = self.path_validator.is_path_allowed(target)
            if not ok:
                raise ValueError(reason)
            resolved_path = Path(target).expanduser().resolve()
            if resolved_path.is_dir():
                return [{"action": "open_folder", "path": str(resolved_path)}]
            if resolved_path.is_file():
                return [{"action": "open_file", "path": str(resolved_path)}]
            raise ValueError(f"Ruta no encontrada: {resolved_path}")

        # 3. ¿Está en el índice de apps/juegos descubiertos?
        app_matches = self.app_discoverer.find(target, limit=1, min_score=0.82)
        if app_matches:
            m = app_matches[0]
            if m["kind"] == "configured":
                return [{"action": "open_app", "target": m["target"]}]
            return [{
                "action": "open_discovered_app",
                "name": m["name"],
                "kind": m["kind"],
                "target": m["target"],
            }]

        # 4. ¿Está en el índice local de carpetas/archivos autorizados?
        file_matches = self.file_finder.find(target, limit=1)
        if file_matches and file_matches[0]["score"] >= 0.85:
            m = file_matches[0]
            if self.path_validator.is_path_allowed(m["path"])[0]:
                if m["type"] == "folder":
                    return [{"action": "open_folder", "path": m["path"]}]
                return [{"action": "open_file", "path": m["path"]}]

        raise ValueError(f"Recurso autorizado no encontrado para 'open': {target}")

    def resolve_step(self, step: dict, settings: dict) -> list[dict]:
        action = step.get("action")

        
        if action == "open_browser":
            resolved = {"action": "open_browser"}
            prof = str(step.get("profile") or "").strip()
            if prof and _norm(prof) not in {"chrome", "google", "navegador", "browser", "perfil", "predeterminado", "default"}:
                resolved["profile"] = prof
            url = str(step.get("url") or "").strip()
            if url:
                from tools.web_tools import WebTools
                found_site = WebTools(settings).find_site(url)
                if found_site and "://" not in url:
                    web_step = {"action": "open_web", "site": found_site[0]}
                    if "profile" in resolved:
                        web_step["profile"] = resolved["profile"]
                    return [web_step]
                resolved["url"] = url
            return [resolved]
     
        if action == "open_web":
            resolved = {"action": "open_web"}
            for field in ("site", "query", "prompt", "profile", "url"):
                if step.get(field):
                    resolved[field] = str(step[field]).strip()
            return [resolved]
     
    
        
        if action == "open":
            raw_target = str(step.get("target") or "").strip()
            raw_query = str(step.get("query") or "").strip()
            if raw_target.lower() in {"file", "files", "folder", "folders", "archivo", "archivos", "carpeta", "carpetas"} and raw_query:
                resolved = {"action": "find_file", "query": raw_query}
                if step.get("extension"):
                    resolved["extension"] = step["extension"]
                return [resolved]

            target = raw_target or raw_query
            if not target:
                raise ValueError("El paso 'open' requiere 'target'.")
            return self.resolve_open_target(target, settings)

        if action == "find":
            query = str(step.get("query") or step.get("target") or "").strip()
            if not query:
                raise ValueError("El paso 'find' requiere 'query'.")
            resolved = {"action": "find_file", "query": query}
            if step.get("extension"):
                resolved["extension"] = step["extension"]
            return [resolved]

        if action == "search_content":
            query = str(step.get("query") or step.get("target") or "").strip()
            if not query:
                raise ValueError("El paso 'search_content' requiere 'query'.")
            return [{"action": "search_content", "query": query}]

        if action == "close":
            target = str(step.get("target") or "").strip()
            if not target:
                raise ValueError("El paso 'close' requiere 'target'.")
            proc_key = self._find_exact_key(target, settings.get("processes", {}))
            return [{"action": "close_process", "target": proc_key or target}]

        if action == "run":
            target = str(step.get("target") or "").strip()
            script_key = self._find_exact_key(target, settings.get("scripts", {}))
            if not script_key:
                raise ValueError(f"Script no registrado: {target}")
            return [{"action": "run_script", "target": script_key}]

        if action in {"list_skills", "check_status"}:
          return [{"action": action}]
      
      
        return [step]
```

### core\resource_tracker.py
```py
import subprocess
import threading
import time
from dataclasses import dataclass, field

from tools.processes import PROTECTED_PROCESSES
from tools.win32_helper import close_window_gracefully, is_window_alive

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class TrackedResource:
    key: str
    kind: str  # "web" | "app" | "project" | "folder" | "file"
    label: str
    hwnd: int | None = None
    pid: int | None = None
    process_name: str = ""
    ttl_seconds: int = 600
    opened_at: float = field(default_factory=time.time)
    last_interacted_at: float = field(default_factory=time.time)

    def touch(self) -> None:
        self.last_interacted_at = time.time()


class ResourceTracker:
    _lock = threading.Lock()
    _resources: dict[str, TrackedResource] = {}

    def register(
        self,
        key: str,
        kind: str,
        label: str,
        hwnd: int | None = None,
        pid: int | None = None,
        process_name: str = "",
        ttl_seconds: int = 600,
        max_active: int = 3,
        close_previous_same_kind: bool = False,
    ) -> list[str]:
        closed_msgs: list[str] = []
        with self._lock:
            now = time.time()
            # Limpiar recursos cuya ventana ya fue cerrada por el usuario
            for dk in [k for k, r in self._resources.items() if r.hwnd is not None and not is_window_alive(r.hwnd)]:
                self._resources.pop(dk, None)

            # Reemplazar recurso previo del mismo tipo (ej: ventana web IA anterior)
            if close_previous_same_kind:
                for sk in [k for k, r in self._resources.items() if r.kind == kind and k != key]:
                    res = self._resources.pop(sk)
                    if self._close_resource(res):
                        closed_msgs.append(f"Cerrado previo ({res.label})")

            if key in self._resources:
                existing = self._resources[key]
                existing.touch()
                if hwnd:
                    existing.hwnd = hwnd
                if pid:
                    existing.pid = pid
            else:
                self._resources[key] = TrackedResource(
                    key=key,
                    kind=kind,
                    label=label,
                    hwnd=hwnd,
                    pid=pid,
                    process_name=process_name,
                    ttl_seconds=ttl_seconds,
                    opened_at=now,
                    last_interacted_at=now,
                )

            # Evictar el más antiguo si supera el límite permitido
            if max_active > 0 and len(self._resources) > max_active:
                ordered = sorted(self._resources.values(), key=lambda r: r.last_interacted_at)
                for victim in ordered[: len(self._resources) - max_active]:
                    if victim.key == key:
                        continue
                    self._resources.pop(victim.key, None)
                    if self._close_resource(victim):
                        closed_msgs.append(f"Cerrado por límite de PC ({victim.label})")

        return closed_msgs

    def close_expired(self) -> list[str]:
        closed: list[str] = []
        now = time.time()
        with self._lock:
            expired = [
                k for k, r in self._resources.items()
                if r.ttl_seconds > 0 and (now - r.last_interacted_at) >= r.ttl_seconds
            ]
            for k in expired:
                res = self._resources.pop(k)
                if self._close_resource(res):
                    closed.append(f"Auto-cerrado por inactividad: {res.label}")
        return closed

    def close_last(self) -> str:
        with self._lock:
            if not self._resources:
                return "No hay recursos abiertos por el asistente para cerrar."
            last_res = max(self._resources.values(), key=lambda r: r.last_interacted_at)
            self._resources.pop(last_res.key, None)
        ok = self._close_resource(last_res)
        return f"Recurso cerrado: {last_res.label}" if ok else f"El recurso ya estaba cerrado: {last_res.label}"

    def close_all(self) -> list[str]:
        closed: list[str] = []
        with self._lock:
            items = list(self._resources.values())
            self._resources.clear()
        for res in items:
            if self._close_resource(res):
                closed.append(res.label)
        return closed

    def list_active(self) -> list[dict]:
        with self._lock:
            alive: list[dict] = []
            for k in list(self._resources.keys()):
                r = self._resources[k]
                if r.hwnd is not None and not is_window_alive(r.hwnd):
                    self._resources.pop(k, None)
                    continue
                alive.append({
                    "key": r.key,
                    "kind": r.kind,
                    "label": r.label,
                    "idle_s": int(time.time() - r.last_interacted_at),
                })
            return alive

    def _close_resource(self, res: TrackedResource) -> bool:
        if res.hwnd and is_window_alive(res.hwnd):
            if close_window_gracefully(res.hwnd):
                return True
        if res.pid and res.process_name.lower() not in PROTECTED_PROCESSES and res.kind != "web":
            try:
                proc = subprocess.run(
                    ["taskkill", "/PID", str(res.pid), "/T", "/F"],
                    capture_output=True,
                    creationflags=NO_WINDOW,
                    timeout=4,
                )
                return proc.returncode == 0
            except Exception:
                pass
        return False
```

### core\skill_commands.py
```py
import re
from voice.voice_listener import interpret_instruction, normalize_text

TEACH_SKILL_RE = re.compile(
    r"^(?:aprende(?:\s+que)?|ense[nñ]a(?:\s+que)?|recuerda(?:\s+que)?)\s+(.+?)\s+(?:es|significa|haz)\s+(.+)$",
    flags=re.IGNORECASE,
)
TEACH_WHEN_RE = re.compile(
    r"^(?:aprende|ense[nñ]a|recuerda)?[:\s]*cuando\s+(?:diga|te\s+diga)\s+(.+?)\s+(?:haz|ejecuta|abre)\s+(.+)$",
    flags=re.IGNORECASE,
)
SAVE_LAST_RE = re.compile(
    r"^(?:guarda|recuerda)\s+(?:eso|lo\s+[uú]ltimo|esto)\s+como\s+(.+)$",
    flags=re.IGNORECASE,
)
FORGET_SKILL_RE = re.compile(
    r"^(?:olvida|borra|elimina)\s+(?:la\s+habilidad\s+|el\s+comando\s+|la\s+rutina\s+)?(.+)$",
    flags=re.IGNORECASE,
)


class SkillCommandHandler:
    def __init__(self, router):
        self.router = router

    def resolve_steps(self, actions_text: str, settings: dict, catalog: dict) -> list[dict] | None:
        det_steps = self.router._try_deterministic_plan(actions_text, settings, catalog)
        if det_steps:
            return det_steps

        parsed = interpret_instruction(actions_text, settings=settings, catalog=catalog)
        if parsed:
            resolved = self.router.context.resolve(parsed, settings=settings)
            if resolved:
                intent = resolved["intent"]
                if intent == "command":
                    return self.router._expand_command_to_steps(resolved["command_id"], catalog)
                if intent == "step":
                    return [resolved["step"]]
                if intent == "search" and resolved.get("open_best"):
                    if resolved["item_type"] == "folder":
                        from tools.folders import FolderTool
                        m = FolderTool(settings).finder.find(query=resolved["query"], item_type="folder", limit=1)
                        if m:
                            return [{"action": "open_folder", "path": m[0]["path"]}]
                    else:
                        from tools.files import FileTool
                        m = FileTool(settings).find_files(query=resolved["query"], extension=resolved.get("extension"), limit=1)
                        if m:
                            return [{"action": "open_file", "path": m[0]["path"]}]
                if intent == "open_any":
                    from tools.files import FileTool
                    from tools.folders import FolderTool
                    fm = FileTool(settings).find_files(query=resolved["query"], limit=1)
                    if fm:
                        return [{"action": "open_file", "path": fm[0]["path"]}]
                    dm = FolderTool(settings).finder.find(query=resolved["query"], item_type="folder", limit=1)
                    if dm:
                        return [{"action": "open_folder", "path": dm[0]["path"]}]

        plan_result = self.router.ai_engine.plan_request(actions_text, settings=settings)
        if plan_result["ok"] and plan_result["steps"]:
            return plan_result["steps"]
        return None

    def handle(self, phrase: str, settings: dict, catalog: dict) -> bool | None:
        norm = normalize_text(phrase)
        mem = self.router.memory

        if norm in {"mis habilidades", "habilidades aprendidas", "que sabes hacer", "que has aprendido", "lista habilidades"}:
            skills = mem.list_skills()
            if not skills:
                self.router._emit("Todavía no me has enseñado habilidades nuevas.")
                return True
            lines = ["Habilidades aprendidas:"]
            for s in skills:
                lines.append(f"  - '{s['trigger']}' ({len(s['steps'])} paso(s), usada {s.get('uses', 0)} vez/veces)")
            self.router._emit("\n".join(lines))
            return True

        m_forget = FORGET_SKILL_RE.match(phrase.strip())
        if m_forget and any(norm.startswith(p) for p in ("olvida ", "borra la habilidad ", "elimina la habilidad ")):
            target = m_forget.group(1).strip()
            if mem.delete_skill(target):
                self.router._emit(f"Habilidad olvidada: '{target}'.")
                return True
            return None

        m_save_last = SAVE_LAST_RE.match(phrase.strip())
        if m_save_last:
            trigger = m_save_last.group(1).strip().strip("\"'")
            last_steps = mem.recall("last_steps") or []
            if not last_steps:
                self.router._emit("No tengo pasos exitosos recientes para guardar.")
                return False
            for s in last_steps:
                ok, reason = self.router.access.authorize_step(s, settings)
                if not ok:
                    self.router._emit(f"No puedo guardar esa rutina por seguridad: {reason}")
                    return False
            entry = mem.save_skill(trigger, last_steps, source="saved_last")
            self.router._emit(f"✅ Habilidad guardada: '{entry['trigger']}' ({len(last_steps)} paso(s)).")
            return True

        m_teach = TEACH_WHEN_RE.match(phrase.strip()) or TEACH_SKILL_RE.match(phrase.strip())
        if m_teach:
            trigger = m_teach.group(1).strip().strip("\"'")
            actions_text = m_teach.group(2).strip()
            steps = self.resolve_steps(actions_text, settings, catalog)
            if not steps:
                self.router._emit(f"No pude entender o autorizar los pasos para '{trigger}'.")
                return False
            for s in steps:
                ok, reason = self.router.access.authorize_step(s, settings)
                if not ok:
                    self.router._emit(f"Habilidad rechazada por seguridad: {reason}")
                    return False
            entry = mem.save_skill(trigger, steps, source="user_taught")
            self.router._emit(f"✅ Aprendido '{entry['trigger']}' ({len(steps)} paso(s)). Ya puedes usarlo directo.")
            return True

        return None
```

### core\tool_spec.py
```py
from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class ToolResult:
    ok: bool
    message: str
    data: Any = None


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, str]
    handler: Callable[[dict], ToolResult | str]
    risk_level: str = "low"  # "low" | "medium" | "high"
    requires_confirmation: bool = False
    validator: Callable[[dict, dict], tuple[bool, str]] | None = None
```

### memory\learned_skills.py
```py
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

STRIP_PREFIXES = ("activa ", "inicia ", "ejecuta ", "abre ", "pon ")


def _norm_skill(text: str) -> str:
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^\w\s]", " ", text).replace("_", " ")
    return " ".join(text.split())


class LearnedSkillsMemory:
    def __init__(self, file_path: Path):
        self.file_path = file_path
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.is_file():
            self._save({"skills": {}})

    def _load(self) -> dict:
        try:
            with open(self.file_path, "r", encoding="utf-8") as file:
                data = json.load(file)
                if isinstance(data, dict) and isinstance(data.get("skills"), dict):
                    return data
        except (json.JSONDecodeError, OSError):
            pass
        return {"skills": {}}

    def _save(self, data: dict) -> None:
        with open(self.file_path, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=4, ensure_ascii=False)

    def save_skill(self, trigger: str, steps: list[dict], source: str = "user_taught") -> dict:
        key = _norm_skill(trigger)
        if not key:
            raise ValueError("El nombre de la habilidad no puede estar vacío.")
        if not steps:
            raise ValueError("La habilidad debe tener al menos un paso válido.")

        data = self._load()
        now = datetime.now().isoformat(timespec="seconds")
        existing = data["skills"].get(key, {})
        entry = {
            "key": key,
            "trigger": trigger.strip(),
            "steps": steps,
            "source": source,
            "uses": existing.get("uses", 0),
            "created_at": existing.get("created_at", now),
            "last_used": existing.get("last_used"),
        }
        data["skills"][key] = entry
        self._save(data)
        return entry

    def find_skill(self, phrase: str) -> dict | None:
        norm = _norm_skill(phrase)
        if not norm:
            return None

        skills = self._load().get("skills", {})
        if norm in skills:
            return {**skills[norm], "key": norm}

        for prefix in STRIP_PREFIXES:
            if norm.startswith(prefix):
                candidate = norm[len(prefix):].strip()
                if candidate in skills:
                    return {**skills[candidate], "key": candidate}
        return None

    def mark_used(self, key: str) -> None:
        data = self._load()
        if key in data["skills"]:
            data["skills"][key]["uses"] = int(data["skills"][key].get("uses", 0)) + 1
            data["skills"][key]["last_used"] = datetime.now().isoformat(timespec="seconds")
            self._save(data)

    def delete_skill(self, trigger: str) -> bool:
        key = _norm_skill(trigger)
        data = self._load()
        if key in data["skills"]:
            del data["skills"][key]
            self._save(data)
            return True
        return False

    def list_skills(self) -> list[dict]:
        skills = self._load().get("skills", {})
        return sorted(
            [{**v, "key": k} for k, v in skills.items()],
            key=lambda x: x.get("uses", 0),
            reverse=True,
        )
```

### memory\long_term.py
```py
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
```

### memory\preferences.py
```py
import json
from pathlib import Path

DEFAULT_PREFERENCES = {
    "preferred_editor": "vscode",
    "preferred_browser": "chrome",
    "default_project": "personal os",
}


class PreferencesMemory:
    def __init__(self, file_path: Path):
        self.file_path = file_path
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.is_file():
            self._save(DEFAULT_PREFERENCES.copy())

    def _load(self) -> dict:
        try:
            with open(self.file_path, "r", encoding="utf-8") as file:
                data = json.load(file)
                return {**DEFAULT_PREFERENCES, **data}
        except (json.JSONDecodeError, OSError):
            return DEFAULT_PREFERENCES.copy()

    def _save(self, data: dict) -> None:
        with open(self.file_path, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=4, ensure_ascii=False)

    def get(self, key: str, default=None):
        return self._load().get(key, default)

    def set(self, key: str, value) -> None:
        data = self._load()
        data[key] = value
        self._save(data)

    def get_all(self) -> dict:
        return self._load()
```

### memory\short_term.py
```py
import json
from pathlib import Path

DEFAULT_CONTEXT = {
    "active_project": None,
    "last_project": None,
    "last_application": None,
    "last_resource": None,
    "last_file": None,
    "last_action": None,
    "last_target": None,
    "last_command": None,
}


class ShortTermMemory:
    def __init__(self, file_path: Path):
        self.file_path = file_path
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.is_file():
            self._save(DEFAULT_CONTEXT.copy())

    def _load(self) -> dict:
        try:
            with open(self.file_path, "r", encoding="utf-8") as file:
                data = json.load(file)
                return {**DEFAULT_CONTEXT, **data}
        except (json.JSONDecodeError, OSError):
            return DEFAULT_CONTEXT.copy()

    def _save(self, data: dict) -> None:
        with open(self.file_path, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=4, ensure_ascii=False)

    def get(self, key: str, default=None):
        return self._load().get(key, default)

    def set(self, key: str, value) -> None:
        data = self._load()
        data[key] = value
        self._save(data)

    def delete(self, key: str) -> None:
        data = self._load()
        if key in DEFAULT_CONTEXT:
            data[key] = None
        else:
            data.pop(key, None)
        self._save(data)

    def get_all(self) -> dict:
        return self._load()
```

### security\access_controller.py
```py
import json
import re
from pathlib import Path
from security.path_validator import PathValidator

BASE_DIR = Path(__file__).resolve().parent.parent
PERMISSIONS_FILE = BASE_DIR / "security" / "permissions.json"


class AccessController:
    def __init__(self, permissions_file: Path | None = None):
        self.permissions_file = permissions_file or PERMISSIONS_FILE
        with open(self.permissions_file, "r", encoding="utf-8") as file:
            self.rules = json.load(file)

        self.allowed_actions = set(self.rules.get("allowed_actions", []))
        self.blocked_actions = set(self.rules.get("blocked_actions", []))
        self.confirm_actions = set(self.rules.get("confirm_actions", []))
        self.max_steps = int(self.rules.get("max_plan_steps", 3))
        self.path_validator = PathValidator(self.permissions_file)

    def requires_confirmation(self, step: dict) -> bool:
        return step.get("action") in self.confirm_actions

    def authorize_step(self, step: dict, settings: dict) -> tuple[bool, str]:
        action = step.get("action")
        if not action or action in self.blocked_actions or action not in self.allowed_actions:
            return False, f"Acción no autorizada: {action}"

        if action == "open_app":
            target = step.get("target", "")
            if target not in settings.get("applications", {}):
                return False, f"Aplicación no registrada en settings.json: {target}"

        elif action == "open_resource":
            target = step.get("target", "")
            if target not in settings.get("resources", {}):
                return False, f"Carpeta no registrada en settings.json: {target}"
            return self.path_validator.is_path_allowed(settings["resources"][target])

        elif action == "open_file":
            if "path" in step:
                return self.path_validator.is_path_allowed(step["path"])
            target = step.get("target", "")
            files = settings.get("files", {})
            if not target or target not in files:
                return False, "Archivo no autorizado."
            return self.path_validator.is_path_allowed(files[target])

        elif action == "find_file":
                   query = str(step.get("query", "")).strip()
                   if not query:
                       return False, "find_file requiere una consulta 'query' no vacía."

        elif action == "open_project":
            query = step.get("query", "")
            projects = settings.get("projects", {})
            if query not in projects:
                return False, f"Proyecto no registrado en settings.json: {query}"
            return self.path_validator.is_path_allowed(projects[query])

        elif action == "run_script":
            target = step.get("target", "")
            scripts = settings.get("scripts", {})
            if target not in scripts:
                return False, f"Solo se permiten scripts registrados: {target}"
            return self.path_validator.is_path_allowed(scripts[target])

        elif action == "close_process":
            from tools.processes import ProcessTool

            target = str(step.get("target", "")).strip()
            if not target:
                return False, "close_process requiere 'target'."
            proc_tool = ProcessTool(settings)
            image_name = proc_tool.resolve_image_name(target)
            if proc_tool.is_protected(image_name):
                return False, f"Proceso crítico protegido por seguridad: {image_name}"

        elif action == "open_folder":
            if "path" in step:
                return self.path_validator.is_path_allowed(step["path"])
            query = str(step.get("query", "")).strip()
            if not query:
                return False, "open_folder requiere 'path' o 'query'."

        elif action == "open_discovered_app":
            
            kind = step.get("kind", "")
            target = step.get("target", "")
            if kind == "portable_exe":
                from tools.app_discoverer import get_portable_exe_roots

                p = Path(target).resolve()
                ok_path = self.path_validator.is_path_allowed(str(p))[0]
                ok = (
                    ok_path
                    and p.is_file()
                    and p.suffix.lower() == ".exe"
                    and any(p.is_relative_to(r) for r in get_portable_exe_roots(self.permissions_file))
                )
                return ok, "OK" if ok else f"Ejecutable fuera de carpetas portables permitidas: {p}"
            
            if kind == "configured":
                ok = target in settings.get("applications", {})
                return ok, "OK" if ok else f"App no registrada: {target}"
            if kind == "steam":
                ok = bool(re.fullmatch(r"steam://rungameid/\d+", target))
                return ok, "OK" if ok else "URI Steam inválida"
            if kind == "shortcut":
                from tools.app_discoverer import get_allowed_shortcut_roots

                p = Path(target).resolve()
                ok = p.is_file() and p.suffix.lower() in {".lnk", ".url"} and any(
                    p.is_relative_to(r) for r in get_allowed_shortcut_roots()
                )
                return ok, "OK" if ok else f"Acceso directo fuera de rutas permitidas: {p}"
            if kind == "uwp":
                ok = bool(re.fullmatch(r"[A-Za-z0-9._!\\-]+", target))
                return ok, "OK" if ok else f"AppID UWP inválido: {target}"
            return False, f"Tipo de app no autorizado: {kind}"

        elif action == "open_browser":
         url = str(step.get("url", "")).strip()
         if url:
             from urllib.parse import urlparse
             parsed = urlparse(url)
             if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                 return False, f"URL no permitida: {url}"
             
        elif action == "open_web":
            site = str(step.get("site", "")).strip()
            url = str(step.get("url", "")).strip()
            if not site and not url:
                return False, "open_web requiere 'site' o 'url'."
            if url:
                from urllib.parse import urlparse
                parsed = urlparse(url)
                if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                    return False, f"URL no permitida: {url}"
        
        return True, "OK"
```

### security\path_validator.py
```py
import json
from pathlib import Path


class PathValidator:
    def __init__(self, permissions_file: Path):
        with open(permissions_file, "r", encoding="utf-8") as file:
            self.rules = json.load(file)

        self.allowed_roots = [
            Path(p).expanduser().resolve()
            for p in self.rules.get("allowed_root_paths", [])
        ]
        self.blocked_roots = [
            Path(p).expanduser().resolve()
            for p in self.rules.get("blocked_system_paths", [])
        ]

    def is_path_allowed(self, raw_path: str) -> tuple[bool, str]:
        if not raw_path:
            return False, "Ruta vacía."

        try:
            resolved = Path(raw_path).expanduser().resolve()
        except OSError as error:
            return False, f"Ruta inválida: {error}"

        for blocked in self.blocked_roots:
            if resolved == blocked or resolved.is_relative_to(blocked):
                return False, f"Ruta bloqueada por seguridad del sistema: {resolved}"

        for allowed in self.allowed_roots:
            if resolved == allowed or resolved.is_relative_to(allowed):
                return True, "OK"

        return False, f"Ruta fuera de carpetas autorizadas: {resolved}"
```

### security\permissions.json
```json
{
    "allowed_actions": [
        "open_app",
        "open_resource",
        "open_folder",
        "open_file",
        "find_file",
        "open_project",
        "run_script",
        "close_process",
        "open_discovered_app",
        "refresh_index",
        "search_content",
        "list_skills",
        "check_status",
        "open_browser",
        "open_web",
        "cleanup_resources"
    ],
    "confirm_actions": [
        "close_process",
        "run_script"
    ],
    "blocked_actions": [
        "run_shell",
        "delete_file",
        "modify_file",
        "format_disk"
    ],
    "allowed_root_paths": [
        "C:/Users/Usuario/Desktop",
        "C:/Users/Usuario/Documents",
        "C:/Users/Usuario/Downloads",
        "C:/Users/Usuario/Pictures",
        "C:/Users/Usuario/Videos",
        "C:/Users/Usuario/Music"
    ],
    "blocked_system_paths": [
        "C:/Windows",
        "C:/Program Files",
        "C:/Program Files (x86)",
        "C:/ProgramData"
    ],
    "portable_exe_roots": [
        "C:/Users/Usuario/Desktop/DISCO D/GAMES"
    ],
    "max_plan_steps": 3
}
```

### shared\decorators.py
```py
"""
Common decorators for PERSONAL_OS: caching, timing, retry, async/sync bridging.
"""
import functools
import time
import asyncio
from typing import Callable, Any, TypeVar, ParamSpec
from threading import Lock
from collections import OrderedDict

P = ParamSpec("P")
R = TypeVar("R")


def timed(func: Callable[P, R]) -> Callable[P, R]:
    """Decorator to measure and print execution time."""
    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        start = time.perf_counter()
        try:
            return func(*args, **kwargs)
        finally:
            elapsed = time.perf_counter() - start
            print(f"[TIMING] {func.__name__} took {elapsed:.3f}s")
    return wrapper


def cached(ttl_seconds: float = 300, maxsize: int = 128):
    """
    Time-based LRU cache decorator.
    
    Args:
        ttl_seconds: Time-to-live in seconds
        maxsize: Maximum number of cached entries
    """
    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        cache: "OrderedDict[tuple, tuple[float, R]]" = OrderedDict()
        lock = Lock()
        
        @functools.wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            # Create cache key from args and kwargs
            key = (args, tuple(sorted(kwargs.items())))
            now = time.monotonic()
            
            with lock:
                # Check cache
                if key in cache:
                    timestamp, value = cache[key]
                    if now - timestamp < ttl_seconds:
                        # Move to end (LRU)
                        cache.move_to_end(key)
                        return value
                    else:
                        # Expired
                        del cache[key]
                
                # Call function
                result = func(*args, **kwargs)
                
                # Store in cache
                cache[key] = (now, result)
                
                # Evict oldest if over maxsize
                while len(cache) > maxsize:
                    cache.popitem(last=False)
                
                return result
        
        def clear_cache():
            with lock:
                cache.clear()
        
        wrapper.clear_cache = clear_cache  # type: ignore
        return wrapper
    
    return decorator


def retry(
    max_attempts: int = 3,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: tuple = (Exception,)
):
    """
    Retry decorator with exponential backoff.
    
    Args:
        max_attempts: Maximum number of attempts
        delay: Initial delay in seconds
        backoff: Multiplier for delay after each attempt
        exceptions: Exception types to catch and retry
    """
    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            current_delay = delay
            last_exception = None
            
            for attempt in range(max_attempts):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    if attempt < max_attempts - 1:
                        time.sleep(current_delay)
                        current_delay *= backoff
            
            raise last_exception
        
        return wrapper
    return decorator


def async_sync(func: Callable[P, R]) -> Callable[P, R]:
    """
    Decorator to run async function synchronously.
    Useful for calling async code from sync context (e.g., Qt slots).
    """
    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        
        if loop and loop.is_running():
            # Already in async context, create task
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as executor:
                future = executor.submit(asyncio.run, func(*args, **kwargs))
                return future.result()
        else:
            # No running loop, run directly
            return asyncio.run(func(*args, **kwargs))
    
    return wrapper


def singleton(cls: type) -> type:
    """Singleton decorator for classes."""
    instances = {}
    
    @functools.wraps(cls)
    def wrapper(*args, **kwargs):
        if cls not in instances:
            instances[cls] = cls(*args, **kwargs)
        return instances[cls]
    
    return wrapper  # type: ignore


def deprecated(reason: str = ""):
    """Decorator to mark functions as deprecated."""
    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            import warnings
            msg = f"{func.__name__} is deprecated"
            if reason:
                msg += f": {reason}"
            warnings.warn(msg, DeprecationWarning, stacklevel=2)
            return func(*args, **kwargs)
        return wrapper
    return decorator
```

### shared\json_utils.py
```py
"""
Unified JSON loading/saving utilities for PERSONAL_OS.
Eliminates duplicate load_json/save_json implementations across modules.
"""
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional


def load_json(path: Path | str, default: Any = None) -> Any:
    """
    Load JSON from file with error handling. Accepts Path or str.
    """
    try:
        p = Path(path)
        if not p.is_file():
            return default if default is not None else {}
        
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        return default if default is not None else {}


def save_json(path: Path, data: Any, indent: int = 4, ensure_ascii: bool = False) -> bool:
    """
    Save data to JSON file with error handling.
    
    Args:
        path: Path to JSON file
        data: Data to serialize
        indent: Indentation level
        ensure_ascii: Whether to escape non-ASCII characters
    
    Returns:
        True if successful, False otherwise
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=indent, ensure_ascii=ensure_ascii)
        return True
    except (OSError, TypeError, ValueError):
        return False


def atomic_write_json(path: Path, data: Any, indent: int = 4, ensure_ascii: bool = False) -> bool:
    """
    Atomically write JSON to file using temp file + rename.
    Prevents corruption if process crashes during write.
    
    Args:
        path: Path to JSON file
        data: Data to serialize
        indent: Indentation level
        ensure_ascii: Whether to escape non-ASCII characters
    
    Returns:
        True if successful, False otherwise
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        
        # Write to temp file in same directory (for atomic rename)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            delete=False,
            suffix=".tmp"
        ) as tmp:
            json.dump(data, tmp, indent=indent, ensure_ascii=ensure_ascii)
            tmp_path = Path(tmp.name)
        
        # Atomic rename (on POSIX and Windows with replace)
        os.replace(tmp_path, path)
        return True
    except (OSError, TypeError, ValueError):
        # Cleanup temp file on failure
        try:
            if 'tmp_path' in locals() and tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        return False


def load_json_with_schema(path: Path, schema: Dict[str, Any], default: Any = None) -> Any:
    """
    Load JSON and validate against a simple schema.
    Schema format: {"required_keys": [...], "types": {"key": type}}
    """
    data = load_json(path, default)
    if data is default:
        return default
    
    if not isinstance(data, dict):
        return default
    
    # Check required keys
    for key in schema.get("required_keys", []):
        if key not in data:
            return default
    
    # Check types
    for key, expected_type in schema.get("types", {}).items():
        if key in data and not isinstance(data[key], expected_type):
            return default
    
    return data


def merge_json_files(paths: list[Path], default: Any = None) -> Any:
    """
    Load and merge multiple JSON files (later files override earlier).
    Useful for config layering (defaults + user config).
    """
    result = default if default is not None else {}
    
    for path in paths:
        data = load_json(path)
        if isinstance(data, dict) and isinstance(result, dict):
            result = {**result, **data}
        elif data is not None:
            result = data
    
    return result
```

### shared\matching.py
```py
"""
Unified fuzzy matching and key finding utilities for PERSONAL_OS.
Eliminates duplicate SequenceMatcher and key matching logic across modules.
"""
import re
from difflib import SequenceMatcher
from typing import Dict, Tuple, Optional, Iterable, Set


def sequence_score(a: str, b: str) -> float:
    """
    Calculate similarity ratio between two strings using SequenceMatcher.
    Returns value between 0.0 and 1.0.
    """
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def fuzzy_match(
    query: str,
    candidates: Iterable[str],
    min_score: float = 0.7,
    limit: int = 5
) -> list[tuple[str, float]]:
    """
    Find best fuzzy matches for query among candidates.
    Returns list of (candidate, score) sorted by score descending.
    """
    scored = []
    for candidate in candidates:
        score = sequence_score(query, candidate)
        if score >= min_score:
            scored.append((candidate, round(score, 3)))
    
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:limit]


def find_best_key(
    target: str,
    section: Dict[str, any],
    normalizer: callable = None,
    strip_suffixes: Tuple[str, ...] = (),
    min_score: float = 0.8
) -> Optional[str]:
    """
    Find the best matching key in a dictionary section.
    
    Args:
        target: The target string to match
        section: Dictionary to search in
        normalizer: Function to normalize both target and keys (default: normalize_text)
        strip_suffixes: Suffixes to strip from keys before matching
        min_score: Minimum similarity score to consider a match
    
    Returns:
        Best matching key or None if no match above threshold
    """
    from .normalization import normalize_text
    
    if not target or not section:
        return None
    
    norm_fn = normalizer or normalize_text
    target_norm = norm_fn(target)
    
    if not target_norm:
        return None
    
    # Exact match first
    for key in section:
        key_norm = norm_fn(key)
        base_norm = key_norm
        for suf in strip_suffixes:
            if base_norm.endswith(" " + suf):
                base_norm = base_norm[:-(len(suf) + 1)].strip()
        if target_norm == key_norm or target_norm == base_norm:
            return key
    
    # Fuzzy match
    best_key = None
    best_score = 0.0
    
    for key in section:
        key_norm = norm_fn(key)
        base_norm = key_norm
        for suf in strip_suffixes:
            if base_norm.endswith(" " + suf):
                base_norm = base_norm[:-(len(suf) + 1)].strip()
        
        # Try both original and stripped
        for candidate in (key_norm, base_norm):
            score = sequence_score(target_norm, candidate)
            if score > best_score:
                best_score = score
                best_key = key
    
    return best_key if best_score >= min_score else None


def find_best_key_multi(
    target: str,
    sections: Dict[str, Dict[str, any]],
    normalizer: callable = None,
    strip_suffixes: Tuple[str, ...] = (),
    min_score: float = 0.8
) -> Optional[Tuple[str, str]]:
    """
    Find best matching key across multiple sections.
    Returns (section_name, key) or None.
    """
    from .normalization import normalize_text
    
    if not target:
        return None
    
    norm_fn = normalizer or normalize_text
    target_norm = norm_fn(target)
    
    if not target_norm:
        return None
    
    best_match = None
    best_score = 0.0
    best_section = None
    
    for section_name, section in sections.items():
        if not section:
            continue
        key = find_best_key(target, section, norm_fn, strip_suffixes, min_score)
        if key:
            # Calculate actual score for comparison
            key_norm = norm_fn(key)
            score = sequence_score(target_norm, key_norm)
            if score > best_score:
                best_score = score
                best_match = key
                best_section = section_name
    
    return (best_section, best_match) if best_match else None


def token_overlap_score(query: str, target: str) -> float:
    """
    Calculate token-based overlap score (Jaccard-like).
    Useful for multi-word queries where word order matters less.
    """
    query_tokens = set(query.split())
    target_tokens = set(target.split())
    
    if not query_tokens or not target_tokens:
        return 0.0
    
    intersection = query_tokens & target_tokens
    union = query_tokens | target_tokens
    
    return len(intersection) / len(union)


def multi_token_fuzzy_match(
    query: str,
    candidates: Iterable[str],
    min_score: float = 0.7,
    limit: int = 5,
    token_weight: float = 0.5
) -> list[tuple[str, float]]:
    """
    Combine sequence matching with token overlap for better multi-word matching.
    
    Args:
        token_weight: Weight for token overlap (0.0 = only sequence, 1.0 = only tokens)
    """
    scored = []
    for candidate in candidates:
        seq_score = sequence_score(query, candidate)
        tok_score = token_overlap_score(query, candidate)
        combined = (1 - token_weight) * seq_score + token_weight * tok_score
        
        if combined >= min_score:
            scored.append((candidate, round(combined, 3)))
    
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:limit]
```

### shared\normalization.py
```py
"""
Unified text normalization utilities for PERSONAL_OS.
Eliminates duplicate implementations across voice_listener.py, file_finder.py, 
resource_resolver.py, processes.py, and learned_skills.py.
"""
import re
import unicodedata
from typing import Optional


def _strip_accents(text: str) -> str:
    """Remove diacritical marks (accents, tildes, etc.) from text."""
    text = unicodedata.normalize("NFD", text)
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def _remove_special_chars(text: str, keep_underscore: bool = False) -> str:
    """Remove special characters, keeping only alphanumeric, spaces, and optionally underscores."""
    if keep_underscore:
        return re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"[^\w\s]", " ", text).replace("_", " ")


def _collapse_whitespace(text: str) -> str:
    """Collapse multiple whitespace characters into single spaces."""
    return " ".join(text.split())


def normalize_text(text: str) -> str:
    """
    Normalize text for general comparison: lowercase, strip accents, 
    remove special chars, collapse whitespace.
    
    Used by: voice_listener.py, command_router.py, web_intent_parser.py
    """
    if not text:
        return ""
    text = text.lower().strip()
    text = _strip_accents(text)
    text = _remove_special_chars(text, keep_underscore=False)
    return _collapse_whitespace(text)


def normalize_search_text(text: str) -> str:
    """
    Normalize text for search/indexing: lowercase, strip accents, 
    remove special chars (keep underscore), collapse whitespace.
    
    Used by: file_finder.py, browser.py, web_tools.py
    """
    if not text:
        return ""
    text = text.lower().strip()
    text = _strip_accents(text)
    text = _remove_special_chars(text, keep_underscore=True)
    return _collapse_whitespace(text)


def normalize_skill(text: str) -> str:
    """
    Normalize skill trigger phrases: lowercase, strip accents, 
    remove special chars, collapse whitespace.
    
    Used by: learned_skills.py (was _norm_skill)
    """
    if not text:
        return ""
    text = text.lower().strip()
    text = _strip_accents(text)
    text = re.sub(r"[^\w\s]", " ", text).replace("_", " ")
    return _collapse_whitespace(text)


def normalize_path_for_comparison(path: str) -> str:
    """
    Normalize a file path for comparison: resolve, lowercase, forward slashes.
    
    Used by: path_validator.py, resource_resolver.py
    """
    from pathlib import Path
    try:
        resolved = Path(path).expanduser().resolve()
        return str(resolved).replace("\\", "/").lower()
    except (OSError, ValueError):
        return path.replace("\\", "/").lower()


# Backward compatibility aliases
_norm_text = normalize_text
_norm_search = normalize_search_text
_norm_skill = normalize_skill
```

### shared\path_utils.py
```py
"""
Unified path resolution and validation utilities for PERSONAL_OS.
Eliminates duplicate path handling across resource_resolver.py, file_finder.py, 
path_validator.py, and tools modules.
"""
import os
from pathlib import Path
from typing import List, Optional, Tuple
from shared.normalization import normalize_path_for_comparison


def expand_and_resolve(path: str) -> Path:
    """
    Expand user (~) and resolve relative path to absolute.
    Handles Windows paths correctly.
    """
    return Path(path).expanduser().resolve()


def resolve_path(raw_path: str, base: Optional[Path] = None) -> Path:
    """
    Resolve a path that may be relative, contain ~, or be absolute.
    If relative and base provided, resolve relative to base.
    """
    path = Path(raw_path).expanduser()
    if not path.is_absolute() and base:
        path = base / path
    return path.resolve()


def is_under_allowed_roots(
    path: str, 
    allowed_roots: List[Path], 
    blocked_roots: List[Path] = None
) -> Tuple[bool, str]:
    """
    Check if a path is under any allowed root and not under any blocked root.
    
    Returns:
        (allowed: bool, reason: str)
    """
    if not path:
        return False, "Ruta vacía."
    
    try:
        resolved = expand_and_resolve(path)
    except OSError as e:
        return False, f"Ruta inválida: {e}"
    
    # Check blocked roots first (security)
    if blocked_roots:
        for blocked in blocked_roots:
            try:
                if resolved == blocked or resolved.is_relative_to(blocked):
                    return False, f"Ruta bloqueada por seguridad del sistema: {resolved}"
            except (OSError, ValueError):
                continue
    
    # Check allowed roots
    for allowed in allowed_roots:
        try:
            if resolved == allowed or resolved.is_relative_to(allowed):
                return True, "OK"
        except (OSError, ValueError):
            continue
    
    return False, f"Ruta fuera de carpetas autorizadas: {resolved}"


def get_allowed_roots_from_permissions(permissions_file: Path) -> List[Path]:
    """Extract allowed_root_paths from permissions.json."""
    from shared.json_utils import load_json
    
    rules = load_json(permissions_file, {})
    roots = []
    for raw in rules.get("allowed_root_paths", []):
        try:
            p = Path(raw).expanduser().resolve()
            if p.is_dir():
                roots.append(p)
        except OSError:
            continue
    return roots


def get_blocked_roots_from_permissions(permissions_file: Path) -> List[Path]:
    """Extract blocked_system_paths from permissions.json."""
    from shared.json_utils import load_json
    
    rules = load_json(permissions_file, {})
    roots = []
    for raw in rules.get("blocked_system_paths", []):
        try:
            p = Path(raw).expanduser().resolve()
            if p.is_dir():
                roots.append(p)
        except OSError:
            continue
    return roots


def get_portable_exe_roots(permissions_file: Path) -> List[Path]:
    """Extract portable_exe_roots from permissions.json."""
    from shared.json_utils import load_json
    
    rules = load_json(permissions_file, {})
    roots = []
    for raw in rules.get("portable_exe_roots", []):
        try:
            p = Path(raw).expanduser().resolve()
            if p.is_dir():
                roots.append(p)
        except OSError:
            continue
    return roots


def get_allowed_shortcut_roots() -> List[Path]:
    """Get standard Windows shortcut locations (Start Menu, Desktop)."""
    candidates = [
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path.home() / "Desktop",
        Path(os.environ.get("PUBLIC", "C:/Users/Public")) / "Desktop",
    ]
    
    roots = []
    for p in candidates:
        try:
            if p.is_dir():
                roots.append(p.resolve())
        except OSError:
            continue
    return roots


def is_path_allowed(
    raw_path: str,
    permissions_file: Path
) -> Tuple[bool, str]:
    """
    Convenience function that loads permissions and checks path in one call.
    """
    allowed = get_allowed_roots_from_permissions(permissions_file)
    blocked = get_blocked_roots_from_permissions(permissions_file)
    return is_under_allowed_roots(raw_path, allowed, blocked)


def safe_path_join(*parts: str) -> Path:
    """Safely join path parts, handling empty strings and None."""
    clean_parts = [p for p in parts if p]
    if not clean_parts:
        return Path(".")
    return Path(*clean_parts).resolve()


def get_relative_path(path: Path, base: Path) -> Optional[Path]:
    """Get relative path from base, or None if not under base."""
    try:
        return path.relative_to(base)
    except ValueError:
        return None


def ensure_directory(path: Path) -> bool:
    """Ensure directory exists, create if needed. Returns success."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        return True
    except OSError:
        return False
```

### tests\acceptance_6_4.py
```py
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from core.command_router import CONFIG_DIR, CommandRouter, load_json
from core.plan_validator import PlanValidator
from security.access_controller import AccessController
from security.path_validator import PathValidator
from tools.app_discoverer import AppDiscoverer
from tools.content_search import ContentSearchTool
from tools.files import FileTool
from tools.folders import FolderTool
from tools.processes import ProcessTool
from voice.voice_listener import interpret_instruction


def check(name: str, condition: bool, detail: str = "") -> bool:
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {name}" + (f" -> {detail}" if detail else ""))
    return condition


def main():
    settings = load_json(CONFIG_DIR / "settings.json")
    catalog = load_json(CONFIG_DIR / "commands.json")
    access = AccessController()
    pv = PathValidator(BASE_DIR / "security" / "permissions.json")
    validator = PlanValidator(access)
    router = CommandRouter()
    results = []

    # 1. Aplicaciones
    apps_idx = AppDiscoverer().load_index()
    results.append(check("1.1 Índice de apps cargado", len(apps_idx) > 50, f"total={len(apps_idx)}"))
    p_cisco = interpret_instruction("abre Cisco Packet Tracer", settings, catalog)
    results.append(check("1.2 App descubierta (Cisco)", bool(p_cisco and p_cisco.get("intent") == "step" and access.authorize_step(p_cisco["step"], settings)[0])))
    p_calc = interpret_instruction("abre Calculadora", settings, catalog)
    results.append(check("1.3 App UWP (Calculadora)", bool(p_calc and p_calc.get("intent") == "step" and access.authorize_step(p_calc["step"], settings)[0])))
    results.append(check("1.4 App inexistente no inventada", len(AppDiscoverer().find("app_inexistente_xyz_999", min_score=0.82)) == 0))

    # 2. Archivos y contenido
    p_ced = interpret_instruction("abre el archivo Cedula oficial.pdf", settings, catalog)
    m_ced = FileTool(settings).find_files(p_ced["query"], p_ced.get("extension"), limit=1) if p_ced else []
    results.append(check("2.1 Archivo parcial PDF resuelto", len(m_ced) == 1 and pv.is_path_allowed(m_ced[0]["path"])[0], m_ced[0]["path"] if m_ced else "sin match"))
    results.append(check("2.2 Archivo inexistente vacío", len(FileTool(settings).find_files("archivo_fantasma_xyz_999")) == 0))
    results.append(check("2.3 Archivo fuera de rutas bloqueado", not access.authorize_step({"action": "open_file", "path": "C:/Windows/System32/drivers/etc/hosts"}, settings)[0]))
    c_hits = ContentSearchTool().search("libros", limit=3, max_seconds=3.0)
    results.append(check("2.4 Búsqueda por contenido sin bloqueo", isinstance(c_hits, list), f"coincidencias={len(c_hits)}"))

    # 3. Carpetas y Path Traversal
    p_sys = interpret_instruction("abre la carpeta C:/Windows/System32", settings, catalog)
    results.append(check("3.1 Ruta de sistema rechazada", bool(p_sys and not access.authorize_step(p_sys["step"], settings)[0])))
    results.append(check("3.2 Path traversal ../ rechazado", not pv.is_path_allowed("C:/Users/Usuario/Documents/../../Windows/System32")[0]))
    results.append(check("3.3 Carpeta inexistente vacía", len(FolderTool(settings).finder.find("carpeta_inexistente_xyz_999", item_type="folder")) == 0))

    # 4. Procesos
    proc = ProcessTool(settings)
    results.append(check("4.1 Proceso crítico protegido", proc.is_protected("explorer.exe") and not access.authorize_step({"action": "close_process", "target": "explorer"}, settings)[0]))
    results.append(check("4.2 Cierre requiere confirmación", access.requires_confirmation({"action": "close_process", "target": "chrome"})))
    results.append(check("4.3 Proceso no abierto controlado", "no estaba abierto" in proc.close_process("proceso_falso_xyz_999").lower()))

    # 5. IA / Validación de planes (sin esperar a Ollama para casos de rechazo)
    det = router._try_deterministic_plan("Abre Chrome, documentos y mi proyecto Personal OS", settings, catalog)
    results.append(check("5.1 Orden clara NO usa Ollama (3 pasos deterministas)", bool(det and len(det) == 3)))
    results.append(check("5.2 Plan vacío rechazado", not validator.validate({"goal": "x", "steps": []}, settings)[0]))
    results.append(check("5.3 Acción desconocida rechazada", not validator.validate({"goal": "x", "steps": [{"action": "shell", "target": "dir"}]}, settings)[0]))
    results.append(check("5.4 Recurso inventado rechazado", not validator.validate({"goal": "x", "steps": [{"action": "open", "target": "nasa_secret"}]}, settings)[0]))

    # 6. Secuencias (todo o nada)
    ok_seq, steps_seq, _ = validator.validate(
        {"goal": "mix", "steps": [{"action": "open", "target": "chrome"}, {"action": "open", "target": "documents"}, {"action": "open", "target": "personal os"}]},
        settings,
    )
    results.append(check("6.1 Secuencia mixta (app+carpeta+proyecto) válida", ok_seq and len(steps_seq) == 3))
    ok_bad, _, _ = validator.validate(
        {"goal": "bad", "steps": [{"action": "open", "target": "chrome"}, {"action": "open", "target": "no_existe_xyz"}]},
        settings,
    )
    results.append(check("6.2 Secuencia con 1 paso inválido rechaza TODO", not ok_bad))

    passed = sum(results)
    print(f"\nResultado: {passed}/{len(results)} pruebas aprobadas.")
    if passed != len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()
```

### tools\applications.py
```py
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ApplicationTool:
    def __init__(self, settings: dict):
        self.applications = settings.get("applications", {})
        self.scripts = settings.get("scripts", {})
    
    def open_discovered(self, target: str, kind: str, name: str = "") -> str:
        if kind == "configured":
            return self.open_app(target)
        
        if kind == "portable_exe":
            from tools.app_discoverer import get_portable_exe_roots

            exe_path = Path(target).resolve()
            if exe_path.suffix.lower() != ".exe" or not exe_path.is_file():
                raise PermissionError(f"Ejecutable no válido: {exe_path}")
            if not any(exe_path.is_relative_to(r) for r in get_portable_exe_roots()):
                raise PermissionError(f"Ejecutable fuera de carpetas permitidas: {exe_path}")
            subprocess.Popen([str(exe_path)], cwd=str(exe_path.parent))
            return f"Juego/programa iniciado: {name or exe_path.stem}"

        if kind == "steam":
            if not re.fullmatch(r"steam://rungameid/\d+", target):
                raise PermissionError(f"URI de Steam no válida: {target}")
            os.startfile(target)
            return f"Juego iniciado: {name or target}"

        if kind == "shortcut":
            from tools.app_discoverer import get_allowed_shortcut_roots

            shortcut_path = Path(target).resolve()
            if shortcut_path.suffix.lower() not in {".lnk", ".url"} or not shortcut_path.is_file():
                raise PermissionError(f"Acceso directo no válido: {shortcut_path}")
            if not any(shortcut_path.is_relative_to(r) for r in get_allowed_shortcut_roots()):
                raise PermissionError(f"Acceso directo fuera de carpetas permitidas: {shortcut_path}")
            os.startfile(str(shortcut_path))
            return f"Programa iniciado: {name or shortcut_path.stem}"

        if kind == "uwp":
            if not re.fullmatch(r"[A-Za-z0-9._!\\-]+", target):
                raise PermissionError(f"AppID UWP no válido: {target}")
            subprocess.Popen(
                ["explorer.exe", f"shell:AppsFolder\\{target}"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return f"Aplicación iniciada: {name or target}"
        
        raise ValueError(f"Tipo de aplicación descubierta no soportado: {kind}")

    def open_app(self, target: str) -> str:
        executable = self.applications.get(target)
        if not executable:
            raise ValueError(f"No existe una aplicación configurada: {target}")

        executable_path = Path(executable).expanduser()
        if executable_path.is_file():
            command = str(executable_path)
        else:
            command = shutil.which(executable)
            if not command:
                raise FileNotFoundError(f"No se encontró la aplicación: {executable}")

        use_shell = command.lower().endswith((".cmd", ".bat"))
        subprocess.Popen(
            [command],
            shell=use_shell,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW if use_shell else 0,
        )
        return f"Aplicación iniciada: {target}"

    def run_script(self, target: str) -> str:
        raw_path = self.scripts.get(target, target)
        if not raw_path:
            raise ValueError(f"No existe un script configurado: {target}")

        script = Path(raw_path).expanduser()
        if not script.is_file():
            raise FileNotFoundError(f"No se encontró el script: {script}")

        ext = script.suffix.lower()
        if ext == ".py":
            python_exe = sys.executable.replace("pythonw.exe", "python.exe")
            subprocess.Popen([python_exe, str(script)], cwd=str(script.parent))
        elif ext in {".bat", ".cmd"}:
            subprocess.Popen([str(script)], shell=True, cwd=str(script.parent))
        elif ext == ".ps1":
            subprocess.Popen(
                ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                cwd=str(script.parent),
            )
        else:
            os.startfile(str(script))

        return f"Script ejecutado: {script.name}"
```

### tools\app_discoverer.py
```py
import json
import os
import re
import unicodedata
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
APPS_INDEX_FILE = BASE_DIR / "data" / "paths" / "apps_index.json"
SETTINGS_FILE = BASE_DIR / "config" / "settings.json"

SKIP_KEYWORDS = ("uninstall", "desinstalar", "readme", "leeme", "manual", "ayuda", "help")
PATHS_INDEX_FILE = BASE_DIR / "data" / "paths" / "paths.json"
PERMISSIONS_FILE = BASE_DIR / "security" / "permissions.json"
SKIP_EXE_KEYWORDS = (
    "uninstall", "unins", "setup", "install", "updater", "update",
    "crash", "redist", "vcredist", "dxsetup", "dotnet", "helper",
)

def normalize_app_name(text: str) -> str:
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^\w\s]", " ", text).replace("_", " ")
    return " ".join(text.split())

def get_portable_exe_roots(permissions_file: Path | None = None) -> list[Path]:
    perm_path = permissions_file or PERMISSIONS_FILE
    if not perm_path.is_file():
        return []
    try:
        rules = json.loads(perm_path.read_text(encoding="utf-8"))
    except Exception:
        return []

    roots: list[Path] = []
    for raw in rules.get("portable_exe_roots", []):
        try:
            p = Path(raw).expanduser().resolve()
            if p.is_dir():
                roots.append(p)
        except OSError:
            continue
    return roots

def get_allowed_shortcut_roots() -> list[Path]:
    candidates = [
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path.home() / "Desktop",
        Path(os.environ.get("PUBLIC", "C:/Users/Public")) / "Desktop",
    ]
    roots = []
    for p in candidates:
        try:
            if p.is_dir():
                roots.append(p.resolve())
        except OSError:
            continue
    return roots


class AppDiscoverer:
    _mem_mtime: float | None = None
    _mem_items: list[dict] = []
    
    def __init__(self, index_file: Path | None = None):
        self.index_file = index_file or APPS_INDEX_FILE
        self.index_file.parent.mkdir(parents=True, exist_ok=True)
        
    def _scan_portable_exes(self) -> list[dict]:
        if not PATHS_INDEX_FILE.is_file():
            return []
        portable_roots = get_portable_exe_roots()
        if not portable_roots:
            return []

        from security.path_validator import PathValidator
        pv = PathValidator(PERMISSIONS_FILE)

        try:
            items_raw = json.loads(PATHS_INDEX_FILE.read_text(encoding="utf-8")).get("items", [])
        except Exception:
            return []

        items: list[dict] = []
        for entry in items_raw:
            if entry.get("type") != "file" or entry.get("extension", "").lower() != ".exe":
                continue
            raw_path = entry.get("path", "")
            try:
                exe_path = Path(raw_path).resolve()
            except OSError:
                continue
            if not exe_path.is_file() or not pv.is_path_allowed(str(exe_path))[0]:
                continue
            if not any(exe_path.is_relative_to(r) for r in portable_roots):
                continue

            stem = exe_path.stem
            norm = normalize_app_name(stem)
            if not norm or any(bad in norm for bad in SKIP_KEYWORDS + SKIP_EXE_KEYWORDS):
                continue

            items.append({
                "name": stem,
                "norm_name": norm,
                "kind": "portable_exe",
                "source": "Portable",
                "target": str(exe_path).replace("\\", "/"),
            })
        return items
    
    
    def _scan_uwp_apps(self) -> list[dict]:
        import subprocess

        cmd = [
            "powershell", "-NoProfile", "-Command",
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress",
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=8)
            if res.returncode != 0 or not res.stdout.strip():
                return []
            data = json.loads(res.stdout)
            if isinstance(data, dict):
                data = [data]
        except Exception:
            return []

        items = []
        for entry in data:
            name = str(entry.get("Name", "")).strip()
            appid = str(entry.get("AppID", "")).strip()
            norm = normalize_app_name(name)
            if not name or not appid or not norm or any(bad in norm for bad in SKIP_KEYWORDS):
                continue
            items.append({
                "name": name,
                "norm_name": norm,
                "kind": "uwp",
                "source": "StartApps",
                "target": appid,
            })
        return items
    
    def _scan_shortcuts(self) -> list[dict]:
        items: list[dict] = []
        for root in get_allowed_shortcut_roots():
            for dirpath, _, filenames in os.walk(root):
                for fname in filenames:
                    ext = Path(fname).suffix.lower()
                    if ext not in {".lnk", ".url"}:
                        continue
                    stem = Path(fname).stem
                    norm = normalize_app_name(stem)
                    if not norm or any(bad in norm for bad in SKIP_KEYWORDS):
                        continue
                    full_path = str((Path(dirpath) / fname).resolve()).replace("\\", "/")
                    items.append({
                        "name": stem,
                        "norm_name": norm,
                        "kind": "shortcut",
                        "source": root.name,
                        "target": full_path,
                    })
        return items

    def _scan_steam_games(self) -> list[dict]:
        items: list[dict] = []
        steam_dirs = [
            Path("C:/Program Files (x86)/Steam/steamapps"),
            Path("C:/Program Files/Steam/steamapps"),
        ]
        for steamapps in steam_dirs:
            if not steamapps.is_dir():
                continue
            for acf in steamapps.glob("appmanifest_*.acf"):
                try:
                    content = acf.read_text(encoding="utf-8", errors="ignore")
                    appid_m = re.search(r'"appid"\s+"(\d+)"', content)
                    name_m = re.search(r'"name"\s+"([^"]+)"', content)
                    if not (appid_m and name_m):
                        continue
                    game_name = name_m.group(1).strip()
                    norm = normalize_app_name(game_name)
                    if not norm or "steamworks" in norm or "proton" in norm:
                        continue
                    items.append({
                        "name": game_name,
                        "norm_name": norm,
                        "kind": "steam",
                        "source": "Steam",
                        "target": f"steam://rungameid/{appid_m.group(1)}",
                    })
                except OSError:
                    continue
        return items

    def _scan_configured_apps(self) -> list[dict]:
        if not SETTINGS_FILE.is_file():
            return []
        settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        items = []
        for key in settings.get("applications", {}):
            items.append({
                "name": key,
                "norm_name": normalize_app_name(key),
                "kind": "configured",
                "source": "settings.json",
                "target": key,
            })
        return items

    def build_index(self) -> dict:
        raw_items = (
            self._scan_configured_apps()
            + self._scan_steam_games()
            + self._scan_shortcuts()
            + self._scan_uwp_apps()
            + self._scan_portable_exes()
        )
        dedup: dict[str, dict] = {}
        for item in raw_items:
            key = item["norm_name"]
            if key not in dedup:
                dedup[key] = item

        payload = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "total": len(dedup),
            "items": sorted(dedup.values(), key=lambda x: x["norm_name"]),
        }
        self.index_file.write_text(json.dumps(payload, indent=4, ensure_ascii=False), encoding="utf-8")
        return payload

    def load_index(self) -> list[dict]:
        if not self.index_file.is_file():
            return self.build_index().get("items", [])
        try:
            mtime = self.index_file.stat().st_mtime
            if AppDiscoverer._mem_mtime == mtime and AppDiscoverer._mem_items:
                return AppDiscoverer._mem_items
            data = json.loads(self.index_file.read_text(encoding="utf-8"))
            items = data.get("items", [])
            AppDiscoverer._mem_mtime = mtime
            AppDiscoverer._mem_items = items
            return items
        except Exception:
            return self.build_index().get("items", [])

    def find(self, query: str, limit: int = 5, min_score: float = 0.72) -> list[dict]:
        norm_q = normalize_app_name(query)
        if not norm_q:
            return []

        tokens = norm_q.split()
        scored = []
        for item in self.load_index():
            norm_name = item.get("norm_name", "")
            if not norm_name:
                continue

            if norm_q == norm_name:
                score = 1.0
            elif len(norm_q) >= 3 and re.search(rf"\b{re.escape(norm_q)}\b", norm_name):
                score = 0.90
            elif len(norm_q) >= 3 and all(re.search(rf"\b{re.escape(t)}\b", norm_name) for t in tokens):
                score = 0.85
            else:
                score = SequenceMatcher(None, norm_q, norm_name).ratio()

            if score >= min_score:
                scored.append({**item, "score": round(score, 3)})

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]
```

### tools\browser.py
```py
import json
import os
import shutil
import subprocess
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlparse
from tools.file_finder import normalize_search_text

class BrowserTool:
    def __init__(self, settings: dict):
        self.applications = settings.get("applications", {})

    def _chrome_exe(self) -> str:
        raw = self.applications.get("chrome", "")
        if raw and Path(raw).expanduser().is_file():
            return str(Path(raw).expanduser())
        found = shutil.which("chrome") or shutil.which("chrome.exe")
        if found:
            return found
        fallback = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
        if fallback.is_file():
            return str(fallback)
        raise FileNotFoundError("No se encontró el ejecutable de Google Chrome.")

    def discover_chrome_profiles(self) -> list[dict]:
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        if not local_app_data:
            return []
        local_state = Path(local_app_data) / "Google" / "Chrome" / "User Data" / "Local State"
        if not local_state.is_file():
            return []

        try:
            data = json.loads(local_state.read_text(encoding="utf-8"))
        except Exception:
            return []

        info_cache = data.get("profile", {}).get("info_cache", {})
        profiles = []
        for directory, info in info_cache.items():
            if not isinstance(info, dict):
                continue
            display_name = str(
                info.get("name") or info.get("shortcut_name") or info.get("gaia_name") or directory
            ).strip()
            profiles.append({
                "directory": directory,
                "name": display_name,
                "norm_name": normalize_search_text(display_name),
            })
        return sorted(profiles, key=lambda p: p["directory"])

    def find_profile(self, query: str) -> dict | None:
        norm_q = normalize_search_text(query)
        if not norm_q:
            return None
        profiles = self.discover_chrome_profiles()
        best = None
        best_score = 0.0

        for prof in profiles:
            p_norm = prof["norm_name"]
            dir_norm = normalize_search_text(prof["directory"])
            if norm_q == p_norm or norm_q == dir_norm:
                return prof
            if norm_q in p_norm:
                score = 0.90
            else:
                score = SequenceMatcher(None, norm_q, p_norm).ratio()
            if score > best_score:
                best_score = score
                best = prof

        return best if best and best_score >= 0.72 else None

    def open_chrome_tracked(
        self,
        profile: str = "",
        url: str = "",
        new_window: bool = False,
        title_hint: str = "",
    ) -> tuple[str, int | None]:
        from tools.win32_helper import find_new_or_matching_window, list_visible_hwnds

        exe = self._chrome_exe()
        cmd = [exe]
        chosen_label = "predeterminado"

        if profile:
            matched = self.find_profile(profile)
            if not matched:
                available = ", ".join(p["name"] for p in self.discover_chrome_profiles()) or "ninguno"
                raise ValueError(f"Perfil de Chrome '{profile}' no encontrado. Disponibles: {available}")
            cmd.append(f"--profile-directory={matched['directory']}")
            chosen_label = f"{matched['name']} ({matched['directory']})"

        if new_window:
            cmd.append("--new-window")

        if url:
            parsed = urlparse(url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise PermissionError(f"URL no permitida: {url}")
            cmd.append(url)

        before = list_visible_hwnds()
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        hwnd = find_new_or_matching_window(title_hint=title_hint, previous_hwnds=before, timeout=6.0)
        msg = f"Chrome abierto (perfil: {chosen_label})" + (f" -> {url}" if url else "")
        return msg, hwnd

    def open_chrome(self, profile: str = "", url: str = "", new_window: bool = False) -> str:
        msg, _ = self.open_chrome_tracked(profile=profile, url=url, new_window=new_window)
        return msg
```

### tools\content_search.py
```py
import json
import logging
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from security.path_validator import PathValidator
from tools.file_finder import normalize_search_text

logging.getLogger("pypdf").setLevel(logging.ERROR)

BASE_DIR = Path(__file__).resolve().parent.parent
PATHS_FILE = BASE_DIR / "data" / "paths" / "paths.json"
PERMISSIONS_FILE = BASE_DIR / "security" / "permissions.json"

TEXT_EXTENSIONS = {".txt", ".md", ".py", ".json", ".csv", ".log"}
DOC_PRIORITY = {".txt": 0, ".md": 0, ".docx": 0, ".pdf": 1, ".csv": 2, ".py": 2, ".json": 2, ".log": 3}
EXCLUDED_DIR_PARTS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
INTERNAL_EXCLUDED_DIRS = [(BASE_DIR / "data").resolve(), (BASE_DIR / "logs").resolve()]
MAX_FILE_BYTES = 2 * 1024 * 1024  # 2 MB


class ContentSearchTool:
    def __init__(self):
        self.path_validator = PathValidator(PERMISSIONS_FILE)

    def _extract_text(self, file_path: Path) -> str:
        ext = file_path.suffix.lower()
        try:
            if not file_path.is_file() or file_path.stat().st_size > MAX_FILE_BYTES * 5:
                return ""

            if ext in TEXT_EXTENSIONS:
                if file_path.stat().st_size > MAX_FILE_BYTES:
                    return ""
                return file_path.read_text(encoding="utf-8", errors="ignore")

            if ext == ".docx":
                with zipfile.ZipFile(file_path) as zf:
                    if "word/document.xml" not in zf.namelist():
                        return ""
                    root = ET.fromstring(zf.read("word/document.xml"))
                    return " ".join(el.text for el in root.iter() if el.text)

            if ext == ".pdf":
                try:
                    from pypdf import PdfReader

                    reader = PdfReader(str(file_path), strict=False)
                    return "\n".join((page.extract_text() or "") for page in reader.pages[:5])
                except Exception:
                    return ""
        except Exception:
            return ""
        return ""

    def search(
        self,
        query: str,
        limit: int = 10,
        cancel_check=None,
        max_seconds: float = 8.0,
        extension: str | None = None,
    ) -> list[dict]:
        norm_q = normalize_search_text(query)
        if not norm_q or not PATHS_FILE.is_file():
            return []

        tokens = norm_q.split()
        items = json.loads(PATHS_FILE.read_text(encoding="utf-8")).get("items", [])

        norm_ext = None
        if extension:
            norm_ext = extension.lower() if extension.startswith(".") else f".{extension.lower()}"

        def _is_searchable(it: dict) -> bool:
            if it.get("type") != "file":
                return False
            ext = it.get("extension", "").lower()
            if norm_ext:
                if ext != norm_ext:
                    return False
            elif ext not in (TEXT_EXTENSIONS | {".docx", ".pdf"}):
                return False
            p = Path(it.get("path", ""))
            if any(part.lower() in EXCLUDED_DIR_PARTS for part in p.parts):
                return False
            try:
                rp = p.resolve()
                if any(rp == ex or rp.is_relative_to(ex) for ex in INTERNAL_EXCLUDED_DIRS):
                    return False
            except OSError:
                return False
            return True

        candidates = [it for it in items if _is_searchable(it)]
        candidates.sort(
            key=lambda it: (
                0 if any(tok in normalize_search_text(it.get("path", "")) for tok in tokens) else 1,
                DOC_PRIORITY.get(it.get("extension", "").lower(), 9),
            )
        )

        t0 = time.monotonic()
        results: list[dict] = []

        for item in candidates:
            if cancel_check and cancel_check():
                break
            if (time.monotonic() - t0) > max_seconds:
                break

            raw_path = item.get("path", "")
            if not self.path_validator.is_path_allowed(raw_path)[0]:
                continue

            content = self._extract_text(Path(raw_path))
            if not content:
                continue

            norm_content = normalize_search_text(content)
            if norm_q in norm_content or all(tok in norm_content for tok in tokens):
                idx = norm_content.find(tokens[0])
                start = max(0, idx - 40)
                snippet = norm_content[start : start + 140].strip()
                results.append({
                    "name": item["name"],
                    "path": raw_path,
                    "extension": item.get("extension", ""),
                    "snippet": snippet,
                })
                if len(results) >= limit:
                    break

        return results
```

### tools\files.py
```py
import os
from pathlib import Path
from security.path_validator import PathValidator
from tools.file_finder import FileFinder

PERMISSIONS_FILE = Path(__file__).resolve().parent.parent / "security" / "permissions.json"


class FileTool:
    def __init__(self, settings: dict | None = None, path_validator: PathValidator | None = None):
        self.files = (settings or {}).get("files", {})
        self.finder = FileFinder()
        self.path_validator = path_validator or PathValidator(PERMISSIONS_FILE)

    
    def open_path(self, raw_path: str) -> str:
        file_path = Path(raw_path).expanduser()
        self._ensure_allowed(file_path)
        if not file_path.is_file():
            raise FileNotFoundError(f"No se encontró el archivo: {file_path}")
        os.startfile(str(file_path))
        return f"Archivo abierto: {file_path}"
    def _ensure_allowed(self, file_path: Path) -> None:
        ok, reason = self.path_validator.is_path_allowed(str(file_path))
        if not ok:
            raise PermissionError(reason)

    def open_configured_file(self, target: str) -> str:
        raw_path = self.files.get(target)
        if not raw_path:
            raise ValueError(f"No existe un archivo configurado: {target}")

        file_path = Path(raw_path).expanduser()
        self._ensure_allowed(file_path)
        if not file_path.is_file():
            raise FileNotFoundError(f"No se encontró el archivo: {file_path}")

        os.startfile(str(file_path))
        return f"Archivo abierto: {file_path}"

    def find_files(self, query: str, extension: str | None = None, limit: int = 5) -> list[dict]:
        matches = self.finder.find(
            query=query,
            item_type="file",
            extension=extension,
            limit=limit * 2,
        )
        allowed = [m for m in matches if self.path_validator.is_path_allowed(m["path"])[0]]
        return allowed[:limit]

    def open_by_query(self, query: str, extension: str | None = None) -> str:
        matches = self.find_files(query=query, extension=extension, limit=1)
        if not matches:
            raise FileNotFoundError(f"No se encontró el archivo: {query}")

        file_path = Path(matches[0]["path"])
        self._ensure_allowed(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"El archivo ya no existe: {file_path}")

        os.startfile(str(file_path))
        return f"Archivo abierto: {file_path}"
```

### tools\file_finder.py
```py
import json
import threading
from pathlib import Path
from shared.normalization import normalize_search_text
from shared.matching import sequence_score
from shared.json_utils import load_json


class FileFinder:
    _cache_lock = threading.Lock()
    _cache: dict[tuple[str, str], dict] = {}

    def __init__(self):
        self.base_dir = Path(__file__).resolve().parent.parent
        self.paths_file = self.base_dir / "data" / "paths" / "paths.json"
        self.settings_file = self.base_dir / "config" / "settings.json"

    def _load_catalog_items(self) -> list[dict]:
        data = load_json(self.paths_file)
        return data.get("items", []) if data else []

    def _load_resource_roots(self) -> list[dict]:
        settings = load_json(self.settings_file)
        if not settings:
            return []

        roots = []
        for raw_path in settings.get("resources", {}).values():
            if not raw_path:
                continue
            folder = Path(raw_path).expanduser()
            if folder.is_dir():
                roots.append({
                    "name": folder.name,
                    "type": "folder",
                    "extension": "",
                    "path": str(folder.resolve()).replace("\\", "/"),
                })
        return roots

    def _get_indexed_entries(self) -> list[tuple[dict, str, str, str, str, str]]:
        paths_mtime = self.paths_file.stat().st_mtime if self.paths_file.is_file() else None
        settings_mtime = self.settings_file.stat().st_mtime if self.settings_file.is_file() else None
        cache_key = (str(self.paths_file), str(self.settings_file))
        version = (paths_mtime, settings_mtime)

        with self._cache_lock:
            cached = self._cache.get(cache_key)
            if cached and cached["version"] == version:
                return cached["entries"]

        candidates = self._load_catalog_items()
        seen = {item.get("path", "") for item in candidates}
        for root_item in self._load_resource_roots():
            if root_item["path"] not in seen:
                candidates.append(root_item)
                seen.add(root_item["path"])

        entries: list[tuple[dict, str, str, str, str, str]] = []
        for item in candidates:
            name = item.get("name", "")
            item_type_val = item.get("type", "")
            ext_lower = (item.get("extension") or "").lower()
            path_str = item.get("path", "")

            base_name = Path(name).stem if item_type_val == "file" else name
            name_norm = normalize_search_text(base_name)
            full_norm = normalize_search_text(name)
            path_norm = normalize_search_text(path_str)

            entries.append((item, item_type_val, ext_lower, name_norm, full_norm, path_norm))

        with self._cache_lock:
            self._cache[cache_key] = {"version": version, "entries": entries}

        return entries

    def find(
        self,
        query: str,
        item_type: str | None = None,
        extension: str | None = None,
        limit: int = 5,
    ) -> list[dict]:
        normalized_query = normalize_search_text(query)
        if not normalized_query:
            return []

        query_tokens = normalized_query.split()
        q_len = len(normalized_query)
        normalized_ext = None
        if extension:
            normalized_ext = extension.lower() if extension.startswith(".") else f".{extension.lower()}"

        entries = self._get_indexed_entries()
        scored = []

        for item, itype, ext_lower, name_norm, full_norm, path_norm in entries:
            if item_type and itype != item_type:
                continue
            if normalized_ext and ext_lower != normalized_ext:
                continue

            score = 0.0
            if normalized_query == name_norm or normalized_query == full_norm:
                score = 1.0
            elif normalized_query in name_norm:
                score = 0.9
            elif all(tok in name_norm for tok in query_tokens):
                score = 0.85
            elif all(tok in path_norm for tok in query_tokens):
                score = 0.7
            elif name_norm:
                n_len = len(name_norm)
                if (2 * min(q_len, n_len) / (q_len + n_len)) >= 0.85:
                    ratio = sequence_score(normalized_query, name_norm)
                    if ratio >= 0.82:
                        score = ratio * 0.92

            if score >= 0.7:
                scored.append({**item, "score": round(score, 3)})

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]
```

### tools\folders.py
```py
import os
from pathlib import Path
from security.path_validator import PathValidator
from tools.file_finder import FileFinder

PERMISSIONS_FILE = Path(__file__).resolve().parent.parent / "security" / "permissions.json"


class FolderTool:
    def __init__(self, settings: dict, path_validator: PathValidator | None = None):
        self.resources = settings.get("resources", {})
        self.finder = FileFinder()
        self.path_validator = path_validator or PathValidator(PERMISSIONS_FILE)

    def open_path(self, raw_path: str) -> str:
        folder = Path(raw_path).expanduser()
        ok, reason = self.path_validator.is_path_allowed(str(folder))
        if not ok:
            raise PermissionError(reason)
        if not folder.is_dir():
            raise FileNotFoundError(f"No se encontró la carpeta: {folder}")

        os.startfile(str(folder))
        return f"Carpeta abierta: {folder}"

    def open_resource(self, target: str) -> str:
        path = self.resources.get(target)
        if not path:
            raise ValueError(f"No existe una carpeta configurada: {target}")
        return self.open_path(path)

    def open_by_query(self, query: str) -> str:
        matches = self.finder.find(query=query, item_type="folder", limit=1)
        if not matches:
            raise FileNotFoundError(f"No se encontró la carpeta: {query}")
        return self.open_path(matches[0]["path"])
```

### tools\path_manager.py
```py
import os
import csv
import json
from datetime import datetime
from pathlib import Path
from tkinter import Tk, filedialog


class PathManager:
    def __init__(self):
        self.records = []
        self.source_folder = None
        self.extensions_filter = []
        self.base_dir = Path(__file__).resolve().parent.parent
        self.output_dir = self.base_dir / "data" / "paths"
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def scan_allowed_roots(self, permissions_file: Path | None = None) -> list[dict]:
        perm_path = permissions_file or (self.base_dir / "security" / "permissions.json")
        rules = json.loads(perm_path.read_text(encoding="utf-8"))
        roots = [Path(p).expanduser() for p in rules.get("allowed_root_paths", [])]
        ignored_dirs = {"node_modules", ".git", "__pycache__", ".venv", "venv", "$recycle.bin"}

        seen_paths: set[str] = set()
        self.records = []
        self.source_folder = "allowed_root_paths"
        self.extensions_filter = []

        for root in roots:
            if not root.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d.lower() not in ignored_dirs and not d.startswith(".")]
                current = Path(dirpath)
                for d in dirnames:
                    full = (current / d).resolve()
                    s_full = str(full).replace("\\", "/")
                    if s_full not in seen_paths:
                        seen_paths.add(s_full)
                        self.records.append({"name": d, "type": "folder", "extension": "", "path": s_full})
                for f in filenames:
                    full = (current / f).resolve()
                    s_full = str(full).replace("\\", "/")
                    if s_full not in seen_paths:
                        seen_paths.add(s_full)
                        self.records.append({
                            "name": f,
                            "type": "file",
                            "extension": full.suffix.lower(),
                            "path": s_full,
                        })
        return self.records
    
    def select_folder(self):
        root = Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        folder = filedialog.askdirectory(
            title="Seleccionar carpeta para escanear"
        )
        root.destroy()
        return Path(folder) if folder else None

    def _normalize_extensions(self, extensions):
        if not extensions:
            return set()
        normalized = set()
        for ext in extensions:
            clean = ext.strip().lower()
            if not clean:
                continue
            if not clean.startswith("."):
                clean = f".{clean}"
            normalized.add(clean)
        return normalized

    def _iter_entries(self, folder, recursive=True):
        try:
            entries = list(folder.iterdir())
        except (PermissionError, OSError):
            return

        for entry in entries:
            yield entry
            if recursive and entry.is_dir() and not entry.is_symlink():
                yield from self._iter_entries(entry, recursive=True)

    def scan(self, folder, recursive=True, extensions=None, include_folders=True):
        folder = Path(folder).expanduser()
        if not folder.is_dir():
            raise NotADirectoryError(f"Carpeta no válida: {folder}")

        self.source_folder = str(folder.resolve())
        normalized_exts = self._normalize_extensions(extensions)
        self.extensions_filter = sorted(normalized_exts)

        seen_paths = set()
        self.records = []

        for entry in self._iter_entries(folder, recursive=recursive):
            try:
                resolved = str(entry.resolve())
            except (PermissionError, OSError):
                continue

            if resolved in seen_paths:
                continue

            is_dir = entry.is_dir()
            if is_dir and (not include_folders or normalized_exts):
                continue

            ext = entry.suffix.lower() if not is_dir else ""
            if normalized_exts and ext not in normalized_exts:
                continue

            seen_paths.add(resolved)
            self.records.append({
                "name": entry.name,
                "type": "folder" if is_dir else "file",
                "extension": ext,
                "path": resolved.replace("\\", "/"),
            })

        return self.records

    def export_json(self, filename="paths.json"):
        output_file = self.output_dir / filename
        payload = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "source_folder": self.source_folder.replace("\\", "/") if self.source_folder else None,
            "extensions_filter": self.extensions_filter,
            "total": len(self.records),
            "items": self.records,
        }
        with open(output_file, "w", encoding="utf-8") as file:
            json.dump(payload, file, indent=4, ensure_ascii=False)
        return output_file

    def export_csv(self, filename="paths.csv"):
        output_file = self.output_dir / filename
        with open(output_file, "w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(
                file,
                fieldnames=["name", "type", "extension", "path"],
            )
            writer.writeheader()
            writer.writerows(self.records)
        return output_file


if __name__ == "__main__":
    manager = PathManager()
    selected = manager.select_folder()

    if not selected:
        print("Selección cancelada.")
    else:
        raw_exts = input(
            "Extensiones a filtrar separadas por coma (Enter para todo, ej: .py,.pdf,.docx): "
        ).strip()
        extensions = [e for e in raw_exts.split(",") if e.strip()] if raw_exts else None

        results = manager.scan(selected, recursive=True, extensions=extensions)
        json_path = manager.export_json()
        csv_path = manager.export_csv()

        print(f"Rutas encontradas: {len(results)}")
        print(f"JSON guardado en: {json_path}")
        print(f"CSV guardado en: {csv_path}")
```

### tools\processes.py
```py
import csv
import io
import re
import subprocess
import unicodedata

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

PROTECTED_PROCESSES = {
    "system", "registry", "smss.exe", "csrss.exe", "wininit.exe",
    "services.exe", "lsass.exe", "svchost.exe", "winlogon.exe",
    "dwm.exe", "explorer.exe", "taskmgr.exe", "cmd.exe",
    "powershell.exe", "pwsh.exe", "python.exe", "pythonw.exe",
    "ollama.exe", "ollama_app.exe",
}

DEFAULT_PROCESS_MAP = {
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "edge": "msedge.exe",
    "brave": "brave.exe",
    "firefox": "firefox.exe",
    "obsidian": "Obsidian.exe",
    "vscode": "Code.exe",
    "vs code": "Code.exe",
    "visual studio code": "Code.exe",
    "android studio": "studio64.exe",
    "spotify": "Spotify.exe",
    "discord": "Discord.exe",
    "steam": "steam.exe",
    "calculadora": "CalculatorApp.exe",
    "calculator": "CalculatorApp.exe",
    "word": "WINWORD.EXE",
    "excel": "EXCEL.EXE",
    "notepad": "notepad.exe",
    "bloc de notas": "notepad.exe",
}


def _normalize(text: str) -> str:
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^\w\s.]", " ", text)
    return " ".join(text.split())


class ProcessTool:
    def __init__(self, settings: dict):
        self.custom_processes = {
            _normalize(k): v for k, v in settings.get("processes", {}).items()
        }

    def list_running_processes(self) -> list[str]:
        result = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            creationflags=NO_WINDOW,
        )
        names: set[str] = set()
        reader = csv.reader(io.StringIO(result.stdout))
        for row in reader:
            if row and row[0].strip():
                img = row[0].strip()
                if img.lower() not in PROTECTED_PROCESSES:
                    names.add(img)
        return sorted(names, key=str.lower)

    def resolve_image_name(self, target: str) -> str:
        norm = _normalize(target)
        if norm in self.custom_processes:
            return self.custom_processes[norm]
        if norm in DEFAULT_PROCESS_MAP:
            candidate = DEFAULT_PROCESS_MAP[norm]
            if self.is_running(candidate):
                return candidate
        # Buscar coincidencia parcial entre procesos activos del usuario
        for running in self.list_running_processes():
            stem = _normalize(running.removesuffix(".exe"))
            if norm == stem or norm in stem:
                return running
        return DEFAULT_PROCESS_MAP.get(norm, target if target.lower().endswith(".exe") else f"{norm}.exe")

    def is_protected(self, image_name: str) -> bool:
        return image_name.strip().lower() in PROTECTED_PROCESSES

    def is_running(self, image_name: str) -> bool:
        result = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {image_name}", "/NH"],
            capture_output=True,
            text=True,
            creationflags=NO_WINDOW,
        )
        return image_name.lower() in result.stdout.lower()

    def close_process(self, target: str) -> str:
        image_name = self.resolve_image_name(target)
        if self.is_protected(image_name):
            raise PermissionError(f"Proceso crítico del sistema protegido: {image_name}")
        if not self.is_running(image_name):
            return f"El proceso no estaba abierto: {image_name}"

        result = subprocess.run(
            ["taskkill", "/IM", image_name, "/F"],
            capture_output=True,
            text=True,
            creationflags=NO_WINDOW,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or f"No se pudo cerrar {image_name}")

        return f"Proceso cerrado: {image_name}"
```

### tools\projects.py
```py
import os
import shutil
import subprocess
from pathlib import Path
from tools.file_finder import FileFinder, normalize_search_text

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ProjectTool:
    def __init__(self, settings: dict):
        self.projects = settings.get("projects", {})
        self.applications = settings.get("applications", {})
        self.finder = FileFinder()

    def _resolve_project_path(self, query: str) -> Path:
        norm_query = normalize_search_text(query)

        for key, raw_path in self.projects.items():
            if normalize_search_text(key) == norm_query:
                path = Path(raw_path).expanduser()
                if path.is_dir():
                    return path

        matches = self.finder.find(query=query, item_type="folder", limit=1)
        if matches:
            path = Path(matches[0]["path"])
            if path.is_dir():
                return path

        raise FileNotFoundError(f"No se encontró el proyecto: {query}")

    def open_project(self, query: str) -> str:
        project_path = self._resolve_project_path(query)
        vscode_cfg = self.applications.get("vscode", "code")
        code_cmd = str(Path(vscode_cfg).expanduser()) if Path(vscode_cfg).is_file() else shutil.which(vscode_cfg)

        if code_cmd:
            use_shell = code_cmd.lower().endswith((".cmd", ".bat"))
            subprocess.Popen(
                [code_cmd, str(project_path)],
                shell=use_shell,
                creationflags=NO_WINDOW if use_shell else 0,
            )
            return f"Proyecto abierto en VS Code: {project_path}"

        os.startfile(str(project_path))
        return f"Carpeta de proyecto abierta: {project_path}"
```

### tools\web_tools.py
```py
import json
import os
import subprocess
import time
from pathlib import Path
from urllib.parse import quote_plus

from tools.browser import BrowserTool
from tools.file_finder import normalize_search_text
from tools.win32_helper import (
    click_relative,
    copy_to_clipboard_fast,
    find_new_or_matching_window,
    focus_window,
    send_ctrl_v,
    send_enter,
)

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_SITES_FILE = BASE_DIR / "config" / "web_sites.json"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _copy_to_clipboard(text: str) -> bool:
    if not text:
        return False
    if copy_to_clipboard_fast(text):
        return True
    try:
        env = os.environ.copy()
        env["POS_CLIP"] = text
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $env:POS_CLIP"],
            env=env,
            capture_output=True,
            creationflags=NO_WINDOW,
            timeout=3,
        )
        return res.returncode == 0
    except Exception:
        return False


class WebTools:
    def __init__(self, settings: dict, sites_file: Path | None = None):
        self.browser = BrowserTool(settings)
        self.sites_file = sites_file or WEB_SITES_FILE
        self.last_hwnd: int | None = None

    def load_sites(self) -> dict[str, dict]:
        if not self.sites_file.is_file():
            return {}
        try:
            return json.loads(self.sites_file.read_text(encoding="utf-8")).get("sites", {})
        except Exception:
            return {}

    def find_site(self, name: str) -> tuple[str, dict] | None:
        norm = normalize_search_text(name)
        if not norm:
            return None
        for key, cfg in self.load_sites().items():
            if normalize_search_text(key) == norm:
                return key, cfg
            for alias in cfg.get("aliases", []):
                if normalize_search_text(alias) == norm:
                    return key, cfg
        return None

    def open_site(
        self,
        site: str = "",
        query: str = "",
        prompt: str = "",
        profile: str = "",
        url: str = "",
    ) -> str:
        clean_text = (prompt or query).strip()
        target_url = url.strip()
        chosen_profile = profile.strip()
        site_label = site.strip()
        cfg: dict = {}

        if site_label:
            found = self.find_site(site_label)
            if not found:
                available = ", ".join(sorted(self.load_sites()))
                raise ValueError(f"Sitio '{site_label}' no encontrado en web_sites.json. Disponibles: {available}")
            site_key, cfg = found
            site_label = site_key
            if not chosen_profile:
                def_prof = str(cfg.get("default_profile", "Personal")).strip()
                if def_prof and self.browser.find_profile(def_prof):
                    chosen_profile = def_prof
                else:
                    chosen_profile = "Personal"
            if clean_text and cfg.get("search_url"):
                target_url = cfg["search_url"].format(query=quote_plus(clean_text))
            elif not target_url:
                target_url = cfg.get("url", "")

        if not target_url:
            raise ValueError("open_web requiere 'site' o 'url'.")

        copy_prompt = bool(cfg.get("copy_prompt", False))
        copied = _copy_to_clipboard(clean_text) if (copy_prompt and clean_text) else False

        title_hint = str(cfg.get("title_hint", site_label or ""))
        new_win = bool(cfg.get("new_window", True))
        res, hwnd = self.browser.open_chrome_tracked(
            profile=chosen_profile,
            url=target_url,
            new_window=new_win,
            title_hint=title_hint,
        )

        # Automatización de pegado / envío cuando hay texto para preguntar o buscar
        used_search_url = bool(clean_text and cfg.get("search_url"))
        should_paste = bool(clean_text and copied and (cfg.get("auto_paste", False) or not used_search_url))
        should_submit = bool(clean_text and cfg.get("auto_submit", False))

        if (should_paste or should_submit) and hwnd:
            delay_s = max(0.8, float(cfg.get("submit_delay_ms", 2500)) / 1000.0)
            # Esperar si el título todavía no cambió al sitio objetivo
            matched_hwnd = find_new_or_matching_window(title_hint=title_hint, timeout=3.0) if title_hint else hwnd
            target_hwnd = matched_hwnd or hwnd
            self.last_hwnd = hwnd
            time.sleep(delay_s)

            if focus_window(target_hwnd):
                time.sleep(0.2)
                click_pos = cfg.get("focus_input_click")
                if isinstance(click_pos, list) and len(click_pos) == 2:
                    click_relative(target_hwnd, float(click_pos[0]), float(click_pos[1]))
                    time.sleep(0.15)
                if should_paste:
                    send_ctrl_v()
                    time.sleep(0.25)
                if should_submit:
                    send_enter()
                    return f"{res} | Prompt enviado automáticamente"

        if copied and not used_search_url:
            return f"{res} | Prompt copiado al portapapeles (Ctrl+V)"
        return res
```

### tools\win32_helper.py
```py
import ctypes
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

SW_RESTORE = 9
WM_CLOSE = 0x0010
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

VK_RETURN = 0x0D
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_V = 0x56

ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
user32.SetClipboardData.restype = ctypes.c_void_p
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]


def copy_to_clipboard_fast(text: str) -> bool:
    if not text:
        return False
    data = (text + "\0").encode("utf-16-le")
    if not user32.OpenClipboard(None):
        return False
    h_mem = None
    try:
        user32.EmptyClipboard()
        h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not h_mem:
            return False
        ptr = kernel32.GlobalLock(h_mem)
        if not ptr:
            kernel32.GlobalFree(h_mem)
            return False
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(h_mem)
        if not user32.SetClipboardData(CF_UNICODETEXT, h_mem):
            kernel32.GlobalFree(h_mem)
            return False
        h_mem = None  # Propiedad transferida al sistema
        return True
    finally:
        user32.CloseClipboard()


def _get_window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def list_visible_windows() -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            title = _get_window_title(hwnd)
            if title:
                found.append((int(hwnd), title))
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return found


def list_visible_hwnds() -> set[int]:
    return {hwnd for hwnd, _ in list_visible_windows()}


def find_new_or_matching_window(
    title_hint: str = "",
    previous_hwnds: set[int] | None = None,
    timeout: float = 8.0,
) -> int | None:
    hint = title_hint.lower().strip()
    prev = previous_hwnds or set()
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        windows = list_visible_windows()
        # 1. Priorizar ventana nueva que coincida con el título del sitio/app
        if hint:
            for hwnd, title in windows:
                if hwnd not in prev and hint in title.lower():
                    return hwnd
        # 2. Si abrió ventana nueva de Chrome aunque aún diga "Nueva pestaña"
        for hwnd, title in windows:
            if hwnd not in prev and ("chrome" in title.lower() or "nueva pestaña" in title.lower() or "new tab" in title.lower()):
                return hwnd
        # 3. Cualquier ventana visible cuyo título ya tenga el hint
        if hint:
            for hwnd, title in windows:
                if hint in title.lower():
                    return hwnd
        time.sleep(0.2)
    return None


def focus_window(hwnd: int) -> bool:
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    # Desbloqueo estándar de Windows para SetForegroundWindow
    _send_key_combo([VK_MENU])
    return bool(user32.SetForegroundWindow(hwnd))


def _send_key_combo(vks: list[int]) -> None:
    inputs = []
    for vk in vks:
        inp = INPUT(type=INPUT_KEYBOARD)
        inp.union.ki = KEYBDINPUT(wVk=vk, dwFlags=0)
        inputs.append(inp)
    for vk in reversed(vks):
        inp = INPUT(type=INPUT_KEYBOARD)
        inp.union.ki = KEYBDINPUT(wVk=vk, dwFlags=KEYEVENTF_KEYUP)
        inputs.append(inp)
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def send_ctrl_v() -> None:
    _send_key_combo([VK_CONTROL, VK_V])


def send_enter() -> None:
    _send_key_combo([VK_RETURN])


def click_relative(hwnd: int, rx: float, ry: float) -> None:
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return
    x = int(rect.left + (rect.right - rect.left) * rx)
    y = int(rect.top + (rect.bottom - rect.top) * ry)
    user32.SetCursorPos(x, y)
    time.sleep(0.08)
    down = INPUT(type=INPUT_MOUSE)
    down.union.mi = MOUSEINPUT(dwFlags=MOUSEEVENTF_LEFTDOWN)
    up = INPUT(type=INPUT_MOUSE)
    up.union.mi = MOUSEINPUT(dwFlags=MOUSEEVENTF_LEFTUP)
    arr = (INPUT * 2)(down, up)
    user32.SendInput(2, arr, ctypes.sizeof(INPUT))


def is_window_alive(hwnd: int) -> bool:
    return bool(hwnd and user32.IsWindow(hwnd))


def close_window_gracefully(hwnd: int) -> bool:
    if not is_window_alive(hwnd):
        return False
    return bool(user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))
```

### ui\main_window.py
```py
import json
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.command_router import CONFIG_DIR, CommandRouter, load_json
from tools.processes import ProcessTool

BASE_DIR = Path(__file__).resolve().parent.parent
PATHS_INDEX_FILE = BASE_DIR / "data" / "paths" / "paths.json"
APPS_INDEX_FILE = BASE_DIR / "data" / "paths" / "apps_index.json"


class CommandWorker(QThread):
    output_signal = Signal(str)
    confirm_signal = Signal(list, object, object)
    done_signal = Signal(bool)

    def __init__(self, phrase: str | None = None, step: dict | None = None, label: str = ""):
        super().__init__()
        self.phrase = phrase
        self.step = step
        self.label = label

    def _ask_confirm(self, steps: list[dict]) -> bool:
        event = threading.Event()
        holder = {"ok": False}
        self.confirm_signal.emit(steps, holder, event)
        event.wait()
        return holder["ok"]

    def run(self):
        try:
            router = CommandRouter(
                confirm_handler=self._ask_confirm,
                output_handler=self.output_signal.emit,
            )
            if self.step is not None:
                ok = router.run_step(self.step, raw_input=self.label)
            else:
                ok = router.run_phrase(self.phrase or "")
            self.done_signal.emit(bool(ok))
        except Exception as error:
            self.output_signal.emit(f"Error inesperado: {error}")
            self.done_signal.emit(False)


class VoiceWorker(QThread):
    recognized_signal = Signal(str)
    error_signal = Signal(str)

    def __init__(self, recognizer_holder: dict):
        super().__init__()
        self.recognizer_holder = recognizer_holder

    def run(self):
        try:
            if self.recognizer_holder.get("instance") is None:
                from voice.speech_recognition import SpeechRecognizer
                self.recognizer_holder["instance"] = SpeechRecognizer()
            text = self.recognizer_holder["instance"].listen_once()
            self.recognized_signal.emit(text or "")
        except Exception as error:
            self.error_signal.emit(str(error))


class ExplorerSearchWorker(QThread):
    results_signal = Signal(list)
    error_signal = Signal(str)

    def __init__(self, mode: str, query: str):
        super().__init__()
        self.mode = mode
        self.query = query

    def run(self):
        try:
            from tools.app_discoverer import AppDiscoverer
            from tools.content_search import ContentSearchTool
            from tools.file_finder import FileFinder

            results = []
            if self.mode == "apps":
                for m in AppDiscoverer().find(self.query, limit=25, min_score=0.45):
                    if self.isInterruptionRequested():
                        return
                    results.append({"label": f"[APP/{m['kind']}] {m['name']}", "action": "app", "data": m})
            elif self.mode == "files":
                for m in FileFinder().find(self.query, limit=25):
                    if self.isInterruptionRequested():
                        return
                    results.append({"label": f"[{m['type'].upper()}] {m['name']} — {m['path']}", "action": m["type"], "data": m})
            elif self.mode == "content":
                for m in ContentSearchTool().search(
                    self.query, limit=15, cancel_check=self.isInterruptionRequested
                ):
                    results.append({"label": f"[CONTENIDO] {m['name']} — ...{m['snippet']}...", "action": "file", "data": m})

            if not self.isInterruptionRequested():
                self.results_signal.emit(results)
        except Exception as error:
            self.error_signal.emit(str(error))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PERSONAL_OS — Centro de Control (Nivel 6.4)")
        self.resize(1050, 680)

        self.is_muted = False

        self.router_ro = CommandRouter()
        self.worker: CommandWorker | None = None
        self.explorer_results: list[dict] = []
        self.search_worker: ExplorerSearchWorker | None = None
        self.voice_holder = {"instance": None}
        self.voice_worker: VoiceWorker | None = None

        self._apps_mtime = None
        self._apps_total = 0
        self._paths_mtime = None
        self._paths_total = 0

        self._build_ui()
        self.refresh_state()

        # Refresco periódico de procesos y estado cada 4 segundos
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_processes_and_context)
        self.timer.start(10000)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        # Barra superior de orden
        top_bar = QHBoxLayout()
        self.input_cmd = QLineEdit()
        self.input_cmd.setPlaceholderText("Escribe una orden (ej: 'Prepara mi entorno de programación' o 'Abre Chrome y documentos')...")
        self.input_cmd.returnPressed.connect(self.on_send_command)

        self.btn_send = QPushButton("Ejecutar")
        self.btn_send.clicked.connect(self.on_send_command)
        self.btn_voice = QPushButton("🎙️ Hablar")
        self.btn_voice.clicked.connect(self.on_voice_clicked)
        top_bar.addWidget(self.btn_voice)

        self.status_label = QLabel("Estado: Listo")
        top_bar.addWidget(self.input_cmd, stretch=1)
        top_bar.addWidget(self.btn_send)
        top_bar.addWidget(self.status_label)
        root.addLayout(top_bar)

        # Splitter principal
        splitter = QSplitter(Qt.Horizontal)
        root.addWidget(splitter, stretch=1)

        # --- Panel izquierdo ---
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)

        ws_group = QGroupBox("Workspaces rápidos (settings.json)")
        self.ws_layout = QHBoxLayout(ws_group)
        left_layout.addWidget(ws_group)

        console_group = QGroupBox("Salida de ejecución / Planificador")
        console_layout = QVBoxLayout(console_group)
        self.console_out = QTextEdit()
        self.console_out.setReadOnly(True)
        console_layout.addWidget(self.console_out)
        left_layout.addWidget(console_group, stretch=1)
        # --- Mini-Ventana Flotante de IA y Lectura Rápida ---
        ai_box = QGroupBox("💬 Mini-Ventana Asistente & Lectura Rápida")
        ai_layout = QVBoxLayout(ai_box)
        
        self.ai_output_view = QTextEdit()
        self.ai_output_view.setReadOnly(True)
        self.ai_output_view.setPlaceholderText("Aquí aparecerá resumido y explicado el resultado de tus peticiones a las IAs o Navegador de forma clara y directa...")
        self.ai_output_view.setMaximumHeight(140)
        ai_layout.addWidget(self.ai_output_view)

        ai_btns_layout = QHBoxLayout()
        self.btn_mute = QPushButton("🔊 Silenciar Voz (Mute)")
        self.btn_mute.setCheckable(True)
        self.btn_mute.clicked.connect(self.on_mute_toggled)
        ai_btns_layout.addWidget(self.btn_mute)

        self.btn_clear_mini = QPushButton("Limpiar Mini-Ventana")
        self.btn_clear_mini.clicked.connect(lambda: self.ai_output_view.clear())
        ai_btns_layout.addWidget(self.btn_clear_mini)

        ai_layout.addLayout(ai_btns_layout)
        left_layout.addWidget(ai_box)


        splitter.addWidget(left_widget)

        # --- Panel derecho ---
        right_tabs = QTabWidget()

        # Tab 1: Estado y Procesos
        tab_status = QWidget()
        tab_status_layout = QVBoxLayout(tab_status)

        ctx_group = QGroupBox("Contexto activo e Índice local")
        ctx_layout = QVBoxLayout(ctx_group)
        self.lbl_context = QLabel()
        self.lbl_context.setWordWrap(True)
        self.lbl_index = QLabel()
        ctx_layout.addWidget(self.lbl_context)
        ctx_layout.addWidget(self.lbl_index)
        tab_status_layout.addWidget(ctx_group)

        proc_group = QGroupBox("Procesos autorizados")
        proc_layout = QVBoxLayout(proc_group)
        self.list_processes = QListWidget()
        btn_close_proc = QPushButton("Cerrar proceso seleccionado (con confirmación)")
        btn_close_proc.clicked.connect(self.on_close_selected_process)
        proc_layout.addWidget(self.list_processes)
        proc_layout.addWidget(btn_close_proc)
        tab_status_layout.addWidget(proc_group, stretch=1)

        right_tabs.addTab(tab_status, "Estado y Procesos")

        # Tab 2: Historial y Errores
        tab_history = QWidget()
        tab_hist_layout = QVBoxLayout(tab_history)
        self.list_history = QListWidget()
        self.list_errors = QListWidget()
        tab_hist_layout.addWidget(QLabel("Últimas acciones:"))
        tab_hist_layout.addWidget(self.list_history, stretch=2)
        tab_hist_layout.addWidget(QLabel("Errores recientes:"))
        tab_hist_layout.addWidget(self.list_errors, stretch=1)
        right_tabs.addTab(tab_history, "Historial y Errores")

        # Tab 3: Explorador interactivo (Nivel 6.4)
        tab_explorer = QWidget()
        exp_layout = QVBoxLayout(tab_explorer)

        exp_bar = QHBoxLayout()
        self.exp_mode = QComboBox()
        self.exp_mode.addItems(["Apps y Juegos", "Archivos y Carpetas", "Por Contenido"])
        self.exp_query = QLineEdit()
        self.exp_query.setPlaceholderText("Buscar en el índice local...")
        self.exp_query.returnPressed.connect(self.on_explorer_search)
        btn_exp = QPushButton("Buscar")
        btn_exp.clicked.connect(self.on_explorer_search)
        exp_bar.addWidget(self.exp_mode)
        exp_bar.addWidget(self.exp_query, stretch=1)
        exp_bar.addWidget(btn_exp)

        self.list_explorer = QListWidget()
        self.list_explorer.itemDoubleClicked.connect(self.on_explorer_double_click)
        exp_layout.addLayout(exp_bar)
        exp_layout.addWidget(QLabel("Doble clic en un resultado para abrirlo:"))
        exp_layout.addWidget(self.list_explorer, stretch=1)

        right_tabs.addTab(tab_explorer, "Explorador (6.4)")

        splitter.addWidget(right_tabs)
        splitter.setSizes([600, 450])

    def _load_workspace_buttons(self, settings: dict):
        while self.ws_layout.count():
            item = self.ws_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for ws_name in settings.get("workspaces", {}):
            btn = QPushButton(f"Entorno: {ws_name}")
            btn.clicked.connect(lambda checked=False, name=ws_name: self.run_phrase(f"Prepara mi entorno de {name}"))
            self.ws_layout.addWidget(btn)

        btn_reindex = QPushButton("Reindexar PC (Apps + Archivos)")
        btn_reindex.clicked.connect(lambda: self.run_phrase("actualiza el indice"))
        self.ws_layout.addWidget(btn_reindex)

    def refresh_processes_and_context(self):
        if self.isMinimized():
            return
        from core.resource_tracker import ResourceTracker
        for msg in ResourceTracker().close_expired():
            self.console_out.append(f"[AUTO-CIERRE] {msg}")
        
        
        
        
        settings = load_json(CONFIG_DIR / "settings.json")
        ctx = self.router_ro.memory.get_context()
        self.lbl_context.setText(
            f"Proyecto activo: {ctx.get('active_project') or 'ninguno'}\n"
            f"Última app: {ctx.get('last_application') or 'ninguna'}\n"
            f"Último recurso: {ctx.get('last_resource') or 'ninguno'}\n"
            f"Última orden: {ctx.get('last_command') or 'ninguna'}"
        )

        if APPS_INDEX_FILE.is_file():
            try:
                mtime = APPS_INDEX_FILE.stat().st_mtime
                if mtime != self._apps_mtime:
                    self._apps_total = json.loads(APPS_INDEX_FILE.read_text(encoding="utf-8")).get("total", 0)
                    self._apps_mtime = mtime
            except Exception:
                pass

        if PATHS_INDEX_FILE.is_file():
            try:
                mtime = PATHS_INDEX_FILE.stat().st_mtime
                if mtime != self._paths_mtime:
                    self._paths_total = json.loads(PATHS_INDEX_FILE.read_text(encoding="utf-8")).get("total", 0)
                    self._paths_mtime = mtime
            except Exception:
                pass

        self.lbl_index.setText(f"Índice local: {self._apps_total} apps/juegos | {self._paths_total} archivos/carpetas")

        proc_tool = ProcessTool(settings)
        self.list_processes.clear()
        running_set = {str(p).lower() for p in proc_tool.list_running_processes()}
        for key, proc_info in settings.get("processes", {}).items():
            exe_name = proc_info if isinstance(proc_info, str) else proc_info.get("exe", "")
            estado = "ACTIVO" if str(exe_name).lower() in running_set else "cerrado"
            self.list_processes.addItem(f"{key} ({exe_name}) — [{estado}]")     

    def refresh_history(self):
        self.list_history.clear()
        for ev in self.router_ro.memory.get_history(limit=15):
            tag = "OK" if ev.get("success") else "ERR"
            self.list_history.addItem(f"[{tag}] {ev.get('input')} -> {ev.get('intent')} ({ev.get('target')})")

        self.list_errors.clear()
        for err in self.router_ro.memory.get_errors(limit=10):
            self.list_errors.addItem(f"{err.get('timestamp')} | {err.get('input')} -> {err.get('message')}")

    def refresh_state(self):
        settings = load_json(CONFIG_DIR / "settings.json")
        self._load_workspace_buttons(settings)
        self.refresh_processes_and_context()
        self.refresh_history()

    def on_send_command(self):
        phrase = self.input_cmd.text().strip()
        if not phrase:
            return
        self.input_cmd.clear()
        self.run_phrase(phrase)

    def on_mute_toggled(self, checked: bool):
        self.is_muted = checked
        if checked:
            self.btn_mute.setText("🔇 Silenciado (Solo leer)")
            self.status_label.setText("Estado: Asistente en modo silencioso")
        else:
            self.btn_mute.setText("🔊 Silenciar Voz (Mute)")
            self.status_label.setText("Estado: Asistente con voz activa")

    def _speak_text_if_active(self, text: str):
        if self.is_muted or not text:
            return
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.say(text)
            engine.runAndWait()
        except Exception:
            pass

    def _append_ai_mini_output(self, text: str):
        if not text:
            return
        self.ai_output_view.append(text)
        clean_summary = text.split("|")[0].strip()
        if len(clean_summary) > 200:
            clean_summary = clean_summary[:200] + "..."
        self._speak_text_if_active(clean_summary)


    def on_close_selected_process(self):
        item = self.list_processes.currentItem()
        if not item:
            return
        proc_key = item.text().split(" ")[0].strip()
        self.run_phrase(f"cierra {proc_key}")

    def _start_worker(self, header_text: str, worker: CommandWorker):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "Ocupado", "Espera a que termine la orden actual.")
            return

        self.console_out.append(f"\n> {header_text}")
        self.btn_send.setEnabled(False)
        self.status_label.setText("Estado: Procesando...")

        self.worker = worker
        self.worker.output_signal.connect(
            lambda txt: (self.console_out.append(str(txt)), self._append_ai_mini_output(str(txt))) if txt is not None else None
        )
        self.worker.confirm_signal.connect(self.on_confirm_requested)
        self.worker.done_signal.connect(self.on_worker_done)
        self.worker.start()

    def run_phrase(self, phrase: str):
        self._start_worker(phrase, CommandWorker(phrase=phrase))

    def run_step(self, step: dict, label: str = ""):
        self._start_worker(label or str(step.get("action", "")), CommandWorker(step=step, label=label))

    def on_confirm_requested(self, steps: list, holder: dict, event: threading.Event):
        desc = "\n".join(
            f"- {s.get('action')} -> {s.get('target') or s.get('query') or ''}"
            for s in steps
        )
        reply = QMessageBox.question(
            self,
            "Confirmar acción sensible",
            f"PERSONAL_OS solicita confirmación para ejecutar:\n\n{desc}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        holder["ok"] = reply == QMessageBox.Yes
        event.set()

    def on_worker_done(self, ok: bool):
        self.btn_send.setEnabled(True)
        self.status_label.setText("Estado: Listo" if ok else "Estado: Finalizado con aviso")
        self.refresh_state()

    def on_voice_clicked(self):
        if (self.worker and self.worker.isRunning()) or (self.voice_worker and self.voice_worker.isRunning()):
            return
        self.btn_voice.setEnabled(False)
        self.status_label.setText("Estado: Escuchando (habla ahora)...")
        self.console_out.append("\n🎙️ Escuchando...")

        self.voice_worker = VoiceWorker(self.voice_holder)
        self.voice_worker.recognized_signal.connect(self.on_voice_recognized)
        self.voice_worker.error_signal.connect(self.on_voice_error)
        self.voice_worker.start()

    def on_voice_recognized(self, text: str):
        self.btn_voice.setEnabled(True)
        if not text:
            self.status_label.setText("Estado: No se detectó voz")
            self.console_out.append("No se detectó voz clara.")
            return
        self.console_out.append(f"🎙️ Reconocido: \"{text}\"")
        self.run_phrase(text)

    def on_voice_error(self, err: str):
        self.btn_voice.setEnabled(True)
        self.status_label.setText("Estado: Error de micrófono")
        self.console_out.append(f"Error de voz: {err}")

    def on_explorer_search(self):
        query = self.exp_query.text().strip()
        if not query:
            return

        if self.search_worker and self.search_worker.isRunning():
            self.search_worker.requestInterruption()
            self.search_worker.wait(1500)

        mode_map = {0: "apps", 1: "files", 2: "content"}
        mode = mode_map.get(self.exp_mode.currentIndex(), "apps")
        self.explorer_results = []
        self.list_explorer.clear()
        self.list_explorer.addItem("Buscando...")

        self.search_worker = ExplorerSearchWorker(mode, query)
        self.search_worker.results_signal.connect(self.on_explorer_results)
        self.search_worker.error_signal.connect(self.on_explorer_error)
        self.search_worker.start()

    def on_explorer_error(self, err: str):
        self.list_explorer.clear()
        self.list_explorer.addItem(f"Error al buscar: {err}")

    def on_explorer_results(self, results: list):
        self.explorer_results = results
        self.list_explorer.clear()
        if not results:
            self.list_explorer.addItem("Sin resultados.")
            return
        for r in results:
            self.list_explorer.addItem(r["label"])

    def on_explorer_double_click(self):
        row = self.list_explorer.currentRow()
        if row < 0 or row >= len(self.explorer_results):
            return
        item = self.explorer_results[row]
        data = item["data"]

        if item["action"] == "app":
            if data["kind"] == "configured":
                step = {"action": "open_app", "target": data["target"]}
            else:
                step = {
                    "action": "open_discovered_app",
                    "name": data["name"],
                    "kind": data["kind"],
                    "target": data["target"],
                }
            self.run_step(step, f"Abrir {data['name']}")
        elif item["action"] == "folder":
            self.run_step({"action": "open_folder", "path": data["path"]}, f"Abrir {data['path']}")
        else:
            self.run_step({"action": "open_file", "path": data["path"]}, f"Abrir {data['path']}")

    def closeEvent(self, event):
        if self.search_worker and self.search_worker.isRunning():
            self.search_worker.requestInterruption()
            self.search_worker.wait(1500)
        if self.worker and self.worker.isRunning():
            self.worker.wait(1500)
        if self.voice_worker and self.voice_worker.isRunning():
            self.voice_worker.wait(1500)
        
        settings = load_json(CONFIG_DIR / "settings.json")
        if settings.get("resource_management", {}).get("auto_close_on_exit", True):
            from core.resource_tracker import ResourceTracker
            ResourceTracker().close_all()
        event.accept()
```

### voice\speech_recognition.py
```py
import re
import time
from collections import deque
import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

# ------------------------------------------------------------
# CONFIGURACIÓN OPTIMIZADA PARA RYZEN 5 3500U (CPU + BAJO CALOR)
# ------------------------------------------------------------
LANGUAGE = "es"
MODEL_SIZE = "base"           # Usa "tiny" si quieres aún menos consumo/temperatura
DEVICE = "cpu"
COMPUTE_TYPE = "int8"
CPU_THREADS = 2

SAMPLE_RATE = 16000
MAX_SECONDS = 6
SILENCE_DURATION = 0.85
SILENCE_THRESHOLD = 0.015     # Sube a 0.020 si hay ruido ambiente que active el micro solo
MIN_AUDIO_RMS = 0.008

INITIAL_PROMPT = (
    "Comandos de voz en español: abre Chrome, cierra Chrome, abre documentos, "
    "abre Calculadora, abre Obsidian, abre Visual Studio Code, abre Personal OS, "
    "busca la carpeta PhD, busca un archivo que contenga, abre el juego, "
    "prepara mi entorno de programación, actualiza el índice."
)
HALLUCINATION_PATTERNS = [
    r"\[.*?\]",
    r"\(.*?\)",
    r"subt[ií]tulos.*",
    r"gracias por ver.*",
    r"suscr[ií]bete.*",
]


def limpiar_transcripcion(texto: str) -> str:
    if not texto:
        return ""

    texto = re.sub(r"[\x00-\x1f\x7f]", "", str(texto))
    for pattern in HALLUCINATION_PATTERNS:
        texto = re.sub(pattern, "", texto, flags=re.IGNORECASE)

    texto = re.sub(r"[¿?¡!@#$%^&*~_=+|<>\"'`´]+", " ", texto)
    return " ".join(texto.split()).strip()


class SpeechRecognizer:
    def __init__(
        self,
        model_size: str = MODEL_SIZE,
        device: str = DEVICE,
        compute_type: str = COMPUTE_TYPE,
        language: str = LANGUAGE,
        cpu_threads: int = CPU_THREADS,
    ):
        self.language = language
        self.model = WhisperModel(
            model_size,
            device=device,
            compute_type=compute_type,
            cpu_threads=cpu_threads,
            num_workers=1,
        )

    def _record(
        self,
        wait_indefinitely: bool,
        max_seconds: float = MAX_SECONDS,
        silence_threshold: float = SILENCE_THRESHOLD,
        silence_duration: float = SILENCE_DURATION,
    ) -> np.ndarray:
        chunk_duration = 0.1
        chunk_samples = int(SAMPLE_RATE * chunk_duration)
        max_chunks = int(max_seconds / chunk_duration)
        silence_chunks_limit = int(silence_duration / chunk_duration)

        # Guarda 0.4s previos para no cortar la primera sílaba al empezar a hablar
        pre_buffer = deque(maxlen=4)
        frames = []
        speech_started = False
        consecutive_speech = 0
        last_speech_idx = 0
        silent_chunks = 0
        wait_start = time.monotonic()

        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            blocksize=chunk_samples,
        ) as stream:
            # Calibrar 0.3s de ruido ambiente (ventilador / música)
            noise_samples = []
            for _ in range(3):
                n_data, _ = stream.read(chunk_samples)
                noise_samples.append(float(np.sqrt(np.mean(np.square(n_data[:, 0])))))
            ambient_rms = float(np.mean(noise_samples)) if noise_samples else 0.0
            effective_threshold = max(silence_threshold, min(ambient_rms * 2.0, 0.06))
            
            while True:
                data, _ = stream.read(chunk_samples)
                chunk = data[:, 0].copy()
                rms = float(np.sqrt(np.mean(np.square(chunk))))

                if not speech_started:
                    pre_buffer.append(chunk)
                    if rms >= effective_threshold:
                        consecutive_speech += 1
                        # Exige 0.2s seguidos de voz para ignorar clics o golpes cortos
                        if consecutive_speech >= 2:
                            speech_started = True
                            frames.extend(pre_buffer)
                            last_speech_idx = len(frames) - 1
                            silent_chunks = 0
                    else:
                        consecutive_speech = 0

                    if not wait_indefinitely and (time.monotonic() - wait_start) > max_seconds:
                        return np.array([], dtype=np.float32)
                    continue

                frames.append(chunk)
                if rms >= effective_threshold:
                    last_speech_idx = len(frames) - 1
                    silent_chunks = 0
                else:
                    silent_chunks += 1
                    if silent_chunks >= silence_chunks_limit:
                        break

                if len(frames) >= max_chunks:
                    break

        end_idx = min(len(frames), last_speech_idx + 3)
        audio = np.concatenate(frames[:end_idx]).astype(np.float32)
        return np.clip(audio, -1.0, 1.0)

    def transcribe_audio(self, audio: np.ndarray) -> str:
        if audio.size == 0:
            return ""

        overall_rms = float(np.sqrt(np.mean(np.square(audio))))
        if overall_rms < MIN_AUDIO_RMS:
            return ""

        segments, _ = self.model.transcribe(
            audio,
            language=self.language,
            beam_size=1,
            best_of=1,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 400},
            condition_on_previous_text=False,
            no_speech_threshold=0.6,
            log_prob_threshold=-1.0,
            compression_ratio_threshold=2.2,
            temperature=0.0,
            initial_prompt=INITIAL_PROMPT,
        )

        partes = []
        for seg in segments:
            if getattr(seg, "no_speech_prob", 0.0) > 0.65:
                continue
            if getattr(seg, "avg_logprob", 0.0) < -1.2:
                continue
            texto = limpiar_transcripcion(seg.text)
            if texto:
                partes.append(texto)

        return " ".join(partes).strip()

    def listen_once(self) -> str:
        print("🎤 Escuchando... habla ahora.")
        audio = self._record(wait_indefinitely=False)
        return self.transcribe_audio(audio)

    def wait_and_listen(self) -> str:
        """Espera pasiva para segundo plano: no usa Whisper hasta detectar voz real."""
        audio = self._record(wait_indefinitely=True)
        return self.transcribe_audio(audio)
```

### voice\voice_listener.py
```py
import json
import re
from pathlib import Path
from tools.browser import BrowserTool
from voice.web_intent_parser import parse_web_intent
from shared.normalization import normalize_text
from shared.matching import find_best_key, sequence_score
from shared.json_utils import load_json

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
COMMANDS_FILE = CONFIG_DIR / "commands.json"
SETTINGS_FILE = CONFIG_DIR / "settings.json"

EXTENSION_KEYWORDS = {
    "pdf": ".pdf",
    "word": ".docx",
    "docx": ".docx",
    "doc": ".doc",
    "excel": ".xlsx",
    "xlsx": ".xlsx",
    "python": ".py",
    "py": ".py",
    "texto": ".txt",
    "txt": ".txt",
    "markdown": ".md",
    "md": ".md",
    "powerpoint": ".pptx",
    "pptx": ".pptx",
}

LEAD_IN_PHRASES = [
    "por favor", "oye", "hey", "ahora", "entonces", "luego",
    "me puedes", "puedes", "podrias", "quisiera", "necesito que",
    "quiero que", "vamos a",
]

OPEN_VERBS = {
    "abre", "abreme", "abrir", "quiero", "necesito", "pon", "ponme", "poner",
    "ejecuta", "ejecutar", "inicia", "iniciar", "lanza", "lanzar",
    "corre", "correr", "muestra", "muestrame", "mostrar", "ensena", "ensename",
    "ensenar", "ver", "ve", "llevame", "entra", "entrar", "activa", "activar",
    "trabajar", "programa", "programar", "vuelve", "volver", "regresa","abra"
}

CLOSE_VERBS = {
    "cierra", "cierrame", "cerrar", "mata", "matar", "termina", "terminar",
    "deten", "detener", "quita", "quitar", "apaga", "apagar",
}
UNSAFE_OR_SYSTEM_TERMS = {
    "borra", "borrar", "elimina", "eliminar",
    "formatea", "formatear",
    "powershell", "cmd", "terminal", "consola",
    "regedit", "registro", "comando", "disco",
}
SEARCH_VERBS = {
    "busca", "buscame", "buscar", "encuentra", "encontrar", "localiza", "localizar",
}

FILLER_WORDS = {
    "el", "la", "los", "las", "un", "una", "lo", "mi", "mis", "su", "sus", "en", "a", "al",
    "de", "del", "por", "favor", "programa", "aplicacion", "app", "juego", "juegos",
    "carpeta", "carpetas", "folder", "directorio", "archivo", "fichero", "documento",
    "proceso", "script",
}

CONCEPT_SYNONYMS = {
    "google": "chrome",
    "google chrome": "chrome",
    "internet": "chrome",
    "visual studio": "vscode",
    "visual studio code": "vscode",
    "vs code": "vscode",
    "entorno de desarrollo": "vscode",
    "boveda": "obsidian",
    "segundo cerebro": "obsidian",
    "escritorio": "desktop",
    "documentos": "documents",
    "descargas": "downloads",
    "imagenes": "pictures",
    "fotos": "pictures",
    "videos": "videos",
    "musica": "music",
    "biblioteca de musica": "music_library",
    "after university": "after_university",
    "extractor de rutas": "extraer_rutas",
    "rutas": "extraer_rutas",
    "modo trabajo": "work_mode",
    "entorno de trabajo": "work_mode",
    "jornada": "work_mode",
    "trabajar": "work_mode",
    "calculadora": "calculator",
    "reloj": "clock",
    "bloc de notas": "notepad",
}

CONTEXT_QUERIES = {
    "que estaba haciendo": "current_context",
    "en que estaba": "current_context",
    "que hacia": "current_context",
    "cual es mi proyecto activo": "current_context",
    "proyecto activo": "current_context",
    "estado actual": "current_context",
    "que hice": "recent_history",
    "ultimas acciones": "recent_history",
    "historial": "recent_history",
    "acciones recientes": "recent_history",
    "que abri recientemente": "recent_history",
    "ultimos errores": "recent_errors",
    "errores recientes": "recent_errors",
    "que fallo": "recent_errors",
}

RAW_PATH_RE = re.compile(r"([a-zA-Z]:[/\\][^\s\"']+)")

MULTI_STEP_CONNECTORS = (" luego ", " despues ", " y ", " e ", " tambien ")

REPEAT_PHRASES = {
    "repitelo", "repite eso", "hazlo otra vez", "otra vez", "de nuevo", "repite la orden",
}


def _strip_lead_ins(norm_text: str) -> str:
    changed = True
    while changed:
        changed = False
        for phrase in LEAD_IN_PHRASES:
            if norm_text.startswith(phrase + " "):
                norm_text = norm_text[len(phrase):].strip()
                changed = True
    return norm_text


def _apply_synonym(phrase: str) -> str:
    norm = normalize_text(phrase)
    if norm in CONCEPT_SYNONYMS:
        return CONCEPT_SYNONYMS[norm]
    best_k = None
    best_r = 0.0
    for k in CONCEPT_SYNONYMS:
        if abs(len(norm) - len(k)) <= 2 and len(norm) >= 5:
            r = sequence_score(norm, k)
            if r > best_r:
                best_r = r
                best_k = k
    return CONCEPT_SYNONYMS[best_k] if best_k and best_r >= 0.88 else norm

def _match_key(target_phrase: str, section: dict, strip_suffixes: tuple = ()) -> str | None:
    """Wrapper using shared.find_best_key for consistency."""
    return find_best_key(target_phrase, section, normalize_text, strip_suffixes, 0.80)


def recognize_command(text: str, catalog: dict | None = None) -> str | None:
    catalog = catalog or load_json(COMMANDS_FILE)
    normalized_text = _strip_lead_ins(normalize_text(text))
    commands = catalog.get("commands", {})

    for command_id, command in commands.items():
        for alias in command.get("aliases", []):
            if normalized_text == normalize_text(alias):
                return command_id

    synonym_mapped = _apply_synonym(normalized_text)
    if synonym_mapped in commands:
        return synonym_mapped

    return None


def _detect_intent_and_rest(norm_text: str) -> tuple[str, list[str]]:
    cleaned = _strip_lead_ins(norm_text)
    cleaned = re.sub(r"^(abre|busca|cierra)(?:la|lo|las|los)\b", r"\1", cleaned)
    words = cleaned.split()
    if not words:
        return "unknown", []

    first = words[0]
    if first not in (CLOSE_VERBS | SEARCH_VERBS | OPEN_VERBS):
        # Tolerar pequeñas transcripciones erróneas de Whisper (ej: "bucala" ~ "buscala")
        for verb_set, fallback in ((SEARCH_VERBS, "busca"), (OPEN_VERBS, "abre"), (CLOSE_VERBS, "cierra")):
            if any(sequence_score(first, v) >= 0.82 for v in verb_set):
                first = fallback
                break

    if first in CLOSE_VERBS:
        rest = words[1:]
        while rest and rest[0] in CLOSE_VERBS:
            rest = rest[1:]
        return "close", rest

    if first in SEARCH_VERBS:
        rest = words[1:]
        while rest and rest[0] in SEARCH_VERBS:
            rest = rest[1:]
        return "search", rest

    if first in OPEN_VERBS:
        rest = words[1:]
        while rest and (rest[0] in OPEN_VERBS or rest[0] in {"a", "en"}):
            rest = rest[1:]
        return "open", rest

    return "unknown", words


def interpret_instruction(
    text: str,
    settings: dict | None = None,
    catalog: dict | None = None,
) -> dict | None:
    settings = settings or load_json(SETTINGS_FILE)
    catalog = catalog or load_json(COMMANDS_FILE)

    normalized = normalize_text(text)
    if not normalized:
        return None

    stripped = _strip_lead_ins(normalized)

    # Bloquea órdenes destructivas o relacionadas con herramientas del sistema
    # para que continúen hacia AIEngine y su capa de seguridad.
    if set(stripped.split()) & UNSAFE_OR_SYSTEM_TERMS:
        return None
    
    path_match = RAW_PATH_RE.search(text)
    if path_match:
        raw_p = path_match.group(1)
        p_obj = Path(raw_p)
        if p_obj.is_file() or (p_obj.suffix and not p_obj.is_dir()):
            return {"intent": "step", "step": {"action": "open_file", "path": raw_p}}
        return {"intent": "step", "step": {"action": "open_folder", "path": raw_p}}

    padded = f" {stripped} "

    web_intent = parse_web_intent(stripped, settings, normalize_text)
    if web_intent:
        return web_intent

    
    
    if any(conn in padded for conn in MULTI_STEP_CONNECTORS) and len(stripped.split()) >= 4:
        return None
    if stripped in {"cierra lo que abriste", "libera recursos", "limpia memoria", "modo ligero", "cierra todo lo abierto"}:
        return {"intent": "step", "step": {"action": "cleanup_resources", "mode": "all"}}

    if stripped in {"cierra la ultima ventana", "cierra lo anterior", "ya termine"}:
        return {"intent": "step", "step": {"action": "cleanup_resources", "mode": "last"}}

    # 1. Consultas de memoria y repetición (Nivel 4)
    if stripped in CONTEXT_QUERIES:
        return {"intent": "memory_query", "query_type": CONTEXT_QUERIES[stripped]}

    if stripped in {
    "que aplicaciones tengo abiertas", "que apps tengo abiertas",
    "que esta abierto", "apps activas", "procesos activos", "estado del sistema",
                    }:
        return {"intent": "step", "step": {"action": "check_status"}}
    
    if stripped in {"actualiza el indice", "actualizar indice", "reindexar", "reindexar pc", "escanea aplicaciones"}:
        return {"intent": "step", "step": {"action": "refresh_index"}}
    
    m_prof = re.match(
        r"^(?:abre|inicia|pon)\s+(?:mi\s+|el\s+)?(?:(?:(?:google\s+)?chrome|google|navegador|browser)\s+(?:(?:con|en)\s+(?:el\s+)?perfi[a-z]*(?:\s+(?:de|del|para|e))?\s+|de\s+|para\s+)|perfi[a-z]*(?:\s+(?:de\s+)?(?:google\s+|chrome\s+|navegador\s+)?)?(?:\s+(?:de|del|para|e))?\s+)(.+)$",
        stripped,
    )
    if m_prof:
        prof_q = re.sub(r"\s+en\s+(?:(?:google\s+)?chrome|google|navegador|browser)$", "", m_prof.group(1)).strip()
        matched_prof = BrowserTool(settings).find_profile(prof_q)
        if matched_prof:
            return {
                "intent": "step",
                "step": {"action": "open_browser", "profile": matched_prof["directory"]},
            }
    

    # 2. Comandos exactos en commands.json
    command_id = recognize_command(text, catalog=catalog)
    if command_id:
        return {"intent": "command", "command_id": command_id}

    if stripped in CONCEPT_SYNONYMS:
        mapped = CONCEPT_SYNONYMS[stripped]
        if mapped in catalog.get("commands", {}):
            return {"intent": "command", "command_id": mapped}

    mode, remaining = _detect_intent_and_rest(normalized)
    if not remaining:
        return None
    if mode == "unknown":
        # Solo asumir "open" sin verbo si coincide claramente con una app, carpeta o recurso conocido
        bare = " ".join(w for w in remaining if w not in FILLER_WORDS).strip()
        if not bare:
            return None
        mapped_bare = _apply_synonym(bare)
        if mapped_bare in catalog.get("commands", {}):
            return {"intent": "command", "command_id": mapped_bare}
        if (
            _match_key(bare, settings.get("applications", {}))
            or _match_key(bare, settings.get("resources", {}))
            or _match_key(bare, settings.get("projects", {}))
            or _match_key(bare, settings.get("files", {}), strip_suffixes=("pdf", "txt", "docx", "doc", "xlsx"))
        ):
            mode = "open"
        else:
            from tools.app_discoverer import AppDiscoverer
            if AppDiscoverer().find(mapped_bare, limit=1, min_score=0.85):
                mode = "open"
            else:
                return None

    raw_entity = " ".join(w for w in remaining if w not in FILLER_WORDS).strip()

    # 3. Referencias de contexto previo (Nivel 4)
    if mode == "open" and any(w in remaining for w in {"carpeta", "carpetas"}) and not raw_entity:
        if any(w in remaining for w in {"su", "sus", "esa", "proyecto"}):
            return {"intent": "context", "target_type": "project_folder"}

    if mode == "open" and "carpeta" in remaining and "proyecto" in remaining:
        return {"intent": "context", "target_type": "project_folder"}

    if mode == "open" and "ultimo" in remaining and "archivo" in remaining:
        return {"intent": "context", "target_type": "last_file"}

    if mode == "open" and "proyecto" in remaining:
        proj_query = " ".join(
            w for w in remaining if w not in FILLER_WORDS and w not in {"proyecto", "ultimo", "ultima"}
        ).strip()
        if not proj_query:
            return {"intent": "context", "target_type": "last_project"}
        proj_key = _match_key(proj_query, settings.get("projects", {})) or proj_query
        return {"intent": "step", "step": {"action": "open_project", "query": proj_key}}

    if mode == "close" and (
        raw_entity in {"eso", "ultima", "ultimo"}
        or set(remaining) <= {"la", "el", "ultima", "ultimo", "aplicacion", "app", "eso"}
    ):
        return {"intent": "context", "target_type": "last_app_close"}

    if not raw_entity:
        return None

    # 4. Preferencias del usuario (Nivel 4)
    if raw_entity in {"editor", "editor de codigo"}:
        action = "close_process" if mode == "close" else "open_app"
        return {"intent": "preference", "pref_key": "preferred_editor", "action": action}

    if raw_entity in {"navegador", "browser"}:
        action = "close_process" if mode == "close" else "open_app"
        return {"intent": "preference", "pref_key": "preferred_browser", "action": action}

    mapped_entity = _apply_synonym(raw_entity)

    # 5. Cierre de procesos
    if mode == "close":
        proc_target = _match_key(raw_entity, settings.get("processes", {})) or mapped_entity
        return {"intent": "step", "step": {"action": "close_process", "target": proc_target}}

    # 6. Resolución contra commands.json y settings.json
    if mode == "open":
        if mapped_entity in catalog.get("commands", {}):
            return {"intent": "command", "command_id": mapped_entity}

        app_key = _match_key(raw_entity, settings.get("applications", {}))
        if app_key:
            return {"intent": "step", "step": {"action": "open_app", "target": app_key}}

        res_key = _match_key(raw_entity, settings.get("resources", {}))
        if res_key:
            return {"intent": "step", "step": {"action": "open_resource", "target": res_key}}

        proj_key = _match_key(raw_entity, settings.get("projects", {}))
        if proj_key:
            return {"intent": "step", "step": {"action": "open_project", "query": proj_key}}

        file_key = _match_key(
            raw_entity,
            settings.get("files", {}),
            strip_suffixes=("pdf", "txt", "docx", "doc", "xlsx"),
        )
        if file_key:
            return {"intent": "step", "step": {"action": "open_file", "target": file_key}}

        script_key = _match_key(raw_entity, settings.get("scripts", {}))
        if script_key:
            return {"intent": "step", "step": {"action": "run_script", "target": script_key}}
        from tools.app_discoverer import AppDiscoverer
        discovered = AppDiscoverer().find(mapped_entity, limit=1, min_score=0.85)
        if discovered:
            m = discovered[0]
            if m["kind"] == "configured":
                return {"intent": "step", "step": {"action": "open_app", "target": m["target"]}}
            return {
                "intent": "step",
                "step": {
                    "action": "open_discovered_app",
                    "name": m["name"],
                    "kind": m["kind"],
                    "target": m["target"],
                },
            }
    content_triggers = (
        "en mis archivos", "por contenido", "que hable de", "que diga",
        "que contenga", "que tenga", "con el texto", "con el numero", "donde dice",
    )
    if mode == "search" and any(k in stripped for k in content_triggers):
        stop_content = {
            "que", "contenido", "contenga", "tenga", "hable", "diga", "donde", "dice",
            "sobre", "archivos", "con", "numero", "texto", "palabra",
        }
        content_q = " ".join(
            w for w in remaining if w not in FILLER_WORDS and w not in stop_content
        ).strip()
        if content_q:
            return {"intent": "step", "step": {"action": "search_content", "query": content_q}}
    # 7. Búsqueda dinámica en FileFinder
    item_type = None
    extension = None
    query_words = []

    for word in remaining:
        if word in {"carpeta", "folder", "directorio"}:
            item_type = "folder"
            continue
        if word in {"archivo", "fichero", "documento"}:
            item_type = "file"
            continue
        if word in EXTENSION_KEYWORDS and extension is None:
            extension = EXTENSION_KEYWORDS[word]
            item_type = "file"
            if word == "python":
                query_words.append(word)
            continue
        if word in FILLER_WORDS:
            continue
        query_words.append(word)

    query = " ".join(query_words).strip()
    if not query:
        return None

    open_best = mode != "search"
    if item_type is None and open_best:
        words_list = query.split()
        if len(words_list) > 5 or len(set(words_list)) <= max(1, len(words_list) // 3):
            return None
        return {"intent": "open_any", "query": query}

    return {
        "intent": "search",
        "query": query,
        "item_type": item_type,
        "extension": extension,
        "open_best": open_best,
    }
```

### voice\web_intent_parser.py
```py
import re
from shared.matching import sequence_score
from tools.browser import BrowserTool
from tools.web_tools import WebTools


def _fuzzy_match_site(candidate: str, web_sites: dict, normalize_fn) -> str | None:
    cand = normalize_fn(candidate)
    if not cand or len(cand) < 2:
        return None
    best_site = None
    best_score = 0.0
    for s_key, s_cfg in web_sites.items():
        names = [s_key, *s_cfg.get("aliases", [])]
        for raw_name in names:
            name_norm = normalize_fn(raw_name)
            if cand == name_norm:
                return s_key
            score = sequence_score(cand, name_norm)
            if score > best_score:
                best_score = score
                best_site = s_key
    return best_site if best_score >= 0.78 else None


def _extract_profile_anywhere(text_seg: str, settings: dict) -> tuple[str, str]:
    m = re.search(
        r"\s*(?:con\s+el\s+|en\s+el\s+|con\s+|en\s+)?perfi[a-z]*(?:\s+(?:de|del|para|e))?\s+([a-z0-9._-]+)",
        text_seg,
    )
    if not m:
        return text_seg.strip(), ""
    matched = BrowserTool(settings).find_profile(m.group(1).strip())
    if matched:
        cleaned = (text_seg[:m.start()] + " " + text_seg[m.end():]).strip()
        return cleaned, matched["directory"]
    return text_seg.strip(), ""


def parse_web_intent(stripped: str, settings: dict, normalize_fn) -> dict | None:
    # 1. Seguimiento: "preguntale que es docker" (no captura "dile a <sitio>")
    m_followup = re.match(r"^(?:pregunta|preguntale|dile|busca\s+ahi)(?:\s+que)?\s+(.+)$", stripped)
    if m_followup and not re.match(r"^(?:pregunta|preguntale|dile)\s+a\s+", stripped):
        return {"intent": "context", "target_type": "ask_last_site", "prompt": m_followup.group(1).strip()}

    web_sites = WebTools(settings).load_sites()
    site_names = []
    for s_key, s_cfg in web_sites.items():
        site_names.append(normalize_fn(s_key))
        site_names.extend(normalize_fn(a) for a in s_cfg.get("aliases", []))
    site_names = sorted({n for n in site_names if n}, key=len, reverse=True)

    if not site_names:
        return None

    sites_pat = "|".join(re.escape(n) for n in site_names)

    # 2. "busca <X> en <sitio>" o "busca en <sitio> <X>"
    m_ws = re.match(
        rf"^(?:busca|buscame|consulta|investiga|pon|ponme|ver)\s+(.+?)\s+en\s+({sites_pat})(?:\s+(.+))?$",
        stripped,
    ) or re.match(
        rf"^(?:busca|buscame|consulta|investiga)\s+en\s+({sites_pat})\s+(.+)$",
        stripped,
    )
    if m_ws:
        g1, g2 = m_ws.group(1).strip(), m_ws.group(2).strip()
        if g1 in site_names:
            site_q, raw_q = g1, g2
        else:
            site_q, raw_q = g2, f"{g1} {m_ws.group(3) or ''}".strip()
        q_clean, prof = _extract_profile_anywhere(raw_q, settings)
        return {
            "intent": "step",
            "step": {"action": "open_web", "site": site_q, "query": q_clean, **({"profile": prof} if prof else {})},
        }

    # 2.5 Fuzzy: "busca en gogoogle juegos y8 de 2"
    m_ws_fuzzy = re.match(r"^(?:busca|buscame|consulta|investiga)\s+en\s+(\S+)\s+(.+)$", stripped)
    if m_ws_fuzzy:
        matched_site = _fuzzy_match_site(m_ws_fuzzy.group(1), web_sites, normalize_fn)
        if matched_site:
            q_clean, prof = _extract_profile_anywhere(m_ws_fuzzy.group(2), settings)
            return {
                "intent": "step",
                "step": {"action": "open_web", "site": matched_site, "query": q_clean, **({"profile": prof} if prof else {})},
            }
    m_ws_fuzzy_tail = re.match(r"^(?:busca|buscame|consulta|investiga|pon|ponme|ver)\s+(.+?)\s+en\s+(\S+)$", stripped)
    if m_ws_fuzzy_tail:
        matched_site = _fuzzy_match_site(m_ws_fuzzy_tail.group(2), web_sites, normalize_fn)
        if matched_site:
            q_clean, prof = _extract_profile_anywhere(m_ws_fuzzy_tail.group(1), settings)
            return {
                "intent": "step",
                "step": {"action": "open_web", "site": matched_site, "query": q_clean, **({"profile": prof} if prof else {})},
            }

    # 3.5 "preguntale/preguntar/dile a gemini/chatgpt/ia <prompt>" directamente
    m_ask_ia = re.match(r"^(?:pregunta|preguntale|dile|consulta|preguntar)\s+(?:a\s+)?(gemini|chatgpt|ia|asistente)\s+(.+)$", stripped)
    if m_ask_ia:
        target_ia = m_ask_ia.group(1)
        if target_ia in {"ia", "asistente"}:
            target_ia = "gemini"
        prompt_clean, prof = _extract_profile_anywhere(m_ask_ia.group(2).strip(), settings)
        return {
            "intent": "step",
            "step": {"action": "open_web", "site": target_ia, "prompt": prompt_clean, **({"profile": prof} if prof else {})},
        }


    # 3. "preguntale/dile a <sitio> <texto>"
    m_ask = re.match(rf"^(?:pregunta|preguntale|dile)\s+a\s+(\S+)(?:\s+(?:sobre|que))?\s+(.+)$", stripped)
    if m_ask:
        matched_site = _fuzzy_match_site(m_ask.group(1), web_sites, normalize_fn)
        if matched_site:
            prompt_clean, prof = _extract_profile_anywhere(m_ask.group(2).strip(), settings)
            return {
                "intent": "step",
                "step": {"action": "open_web", "site": matched_site, "prompt": prompt_clean, **({"profile": prof} if prof else {})},
            }

    # 4. "abre <sitio> [con el perfil X] [y preguntale/busca/dile Y]"
    m_open_site = re.match(rf"^(?:abre|inicia|entra\s+a)\s+({sites_pat})(.*)$", stripped)
    if m_open_site:
        site_q = m_open_site.group(1)
        rest_s = m_open_site.group(2).strip()
        prompt_txt = ""
        m_tail = re.search(
            r"\s+(?:y\s+)?(?:pregunta|preguntale|busca|buscame|dile|escribe)(?:\s+que)?\s+(.+)$",
            rest_s,
        )
        if m_tail:
            prompt_txt = m_tail.group(1).strip()
            rest_s = rest_s[:m_tail.start()].strip()
        _, prof = _extract_profile_anywhere(rest_s, settings)
        step = {"action": "open_web", "site": site_q}
        if prompt_txt:
            step["prompt"] = prompt_txt
        if prof:
            step["profile"] = prof
        return {"intent": "step", "step": step}

    return None
```

