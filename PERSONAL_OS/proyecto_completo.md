### ARCHITECTURE.md
```md
# PERSONAL_OS — Mapa de Arquitectura

## 1. Puntos de entrada
- `run_ui.py`: Interfaz gráfica de escritorio (PySide6).
- `run.py`: Servicio continuo en segundo plano por voz.
- `main.py`: CLI rápida (`python main.py <command_id>` / `speak "<frase>"`).

## 2. Núcleo y Orquestación (`core/`)
- Enrutado y ejecución: `command_router.py`, `deterministic_planner.py`, `plan_executor.py`, `execution_engine.py`, `command_registry.py`, `handlers/`.
- Cognición y planificación IA: `brain.py`, `ai_engine.py`, `planner.py`, `plan_validator.py`, `self_improver.py`, `self_model.py`.
- Estado y recursos: `memory_manager.py`, `context_manager.py`, `resource_resolver.py`, `resource_tracker.py`, `skill_commands.py`.

## 3. Percepción y Voz (`voice/`)
- Entrada/salida de audio: `speech_recognition.py`, `tts_engine.py`.
- Interpretación de lenguaje: `voice_listener.py`, `lexicon.py`, `entity_resolver.py`, `language_engine.py`, `web_intent_parser.py`.

## 4. Acciones y Herramientas (`tools/`)
- Web y Chrome: `web_tools.py`, `web_bridge.py`, `web_code_delivery.py`, `browser.py`.
- Archivos y búsqueda: `files.py`, `folders.py`, `file_finder.py`, `content_search.py`, `path_manager.py`.
- Sistema y código: `applications.py`, `app_discoverer.py`, `processes.py`, `projects.py`, `code_workspace.py`, `win32_helper.py`.

## 5. Soporte transversal (`ai/`, `memory/`, `security/`, `shared/`, `ui/`)
- `ai/`: Cliente Ollama (`ollama_client.py`), resúmenes (`response_summarizer.py`), prompts y schemas.
- `memory/`: Persistencia atómica JSON (`short_term.py`, `long_term.py`, `preferences.py`, `learned_skills.py`, `web_skills.py`).
- `security/`: Control de acciones y rutas permitidas (`access_controller.py`, `path_validator.py`, `permissions.json`).
- `shared/`: Utilidades compartidas (`json_utils.py`, `matching.py`, `normalization.py`, `path_utils.py`, `decorators.py`).
- `ui/`: Ventana principal (`main_window.py`), hilos (`workers.py`) y componentes (`widgets.py`).

## 6. Configuración, Datos y Pruebas
- `config/`: Reglas, comandos, sitios web y ajustes (`settings.json`, `commands.json`, `web_sites.json`, `language_rules.json`).
- `chrome_extension/`: Puente navegador - `WebBridge`.
- `tests/`: Suites de aceptación/regresión y ejecutor único (`tests/run_all.py`).
```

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
```

### ai\response_summarizer.py
```py
import json
import re
from pathlib import Path
from ai.ollama_client import OllamaClient
from shared.json_utils import load_json

BASE_DIR = Path(__file__).resolve().parent.parent
PERSONA_FILE = BASE_DIR / "config" / "assistant_persona.json"
PREFERENCES_FILE = BASE_DIR / "data" / "memory" / "preferences.json"


class ResponseSummarizer:
    def __init__(self, client: OllamaClient | None = None):
        self.client = client or OllamaClient(num_ctx=1536, num_thread=4, num_predict=180, timeout=90)

    def _build_system_prompt(self, detail_mode: str = "medium") -> str:
        p = load_json(PERSONA_FILE, {})
        role = p.get("role", "Eres un asistente personal claro y directo.")
        tone = " ".join(p.get("tone", []))
        style = " ".join(p.get("style", []))
        avoid = " ".join(p.get("avoid", []))
        
        length_instr = {
            "short": "Proporciona una síntesis muy breve y concisa con únicamente los datos esenciales.",
            "medium": "Proporciona una síntesis equilibrada de los puntos clave.",
            "long": "Proporciona una síntesis completa y detallada, conservando los detalles importantes.",
        }.get(detail_mode, "Proporciona una síntesis equilibrada de los puntos clave.")

        return (
            f"{role} {tone} {style} {avoid} "
            f"{length_instr} "
            "Si el 'Contenido' no contiene información útil para responder la pregunta, "
            "di exactamente: 'La página no devolvió una respuesta clara para esa consulta.'"
        ).strip()

    def _clean_raw(self, text: str) -> str:
        t = re.sub(
            r"^(?:ChatGPT dijo:|Gemini dijo:|Grok dijo:|Dijiste:)\s*",
            "",
            (text or "").strip(),
            flags=re.IGNORECASE,
        )
        if "```" in t or re.search(r"\b(import |from .+ import |def |class |print\()", t):
            return re.sub(r"\n{3,}", "\n\n", t).strip()
        lines = [
            ln.strip()
            for ln in t.splitlines()
            if len(ln.strip()) > 12 or ":" in ln
        ]
        t = "\n".join(lines) if lines else t
        return re.sub(r"\n{3,}", "\n\n", t).strip()

    def _fallback_extract(self, raw_text: str, max_chars: int = 420) -> str:
        clean = re.sub(r"\s+", " ", raw_text).strip()
        if len(clean) <= max_chars:
            return clean
        cut = clean[:max_chars]
        last_dot = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        if last_dot > 120:
            return cut[: last_dot + 1]
        return cut.rstrip() + "..."

    def _load_response_detail(self) -> str:
        try:
            prefs = load_json(PREFERENCES_FILE, {})
            detail = prefs.get("response_detail") or prefs.get("detail_mode") or prefs.get("detail")
            if detail and str(detail).lower() in ("short", "medium", "long"):
                return str(detail).lower()
        except Exception:
            pass
        return "medium"

    def summarize(self, question: str, source_name: str, raw_answer: str, detail_mode: str = "") -> str:
        mode = (detail_mode or "").strip().lower()
        if mode not in ("short", "medium", "long"):
            mode = self._load_response_detail()

        raw_clean = self._clean_raw(raw_answer)
        if len(raw_clean) < 25 or raw_clean.lower() == (question or "").strip().lower():
            return f"Abrí {source_name}, pero no apareció una respuesta nueva para resumir."

        snippet = raw_clean[:1200]
        if not self.client.is_available():
            return self._fallback_extract(snippet)

        user_prompt = (
            f"Pregunta: {question}\n"
            f"Fuente: {source_name}\n"
            f"Contenido:\n{snippet}\n\n"
            "Resume los puntos clave en español claro, fiel al original, conservando datos y cifras relevantes, sin inventar información y respondiendo directamente a la pregunta.\n/no_think"
        )

        try:
            # Usar el streaming centralizado de OllamaClient.generate_text()
            # Ajustar num_predict o temperatura según mode si se desea, o usar generate_text tal cual
            text = self.client.generate_text(
                system_prompt=self._build_system_prompt(mode),
                user_prompt=user_prompt,
                temperature=0.35
            )
            return text or self._fallback_extract(snippet)
        except Exception as err:
            print(f"[SUMMARIZER ERROR] {err}", flush=True)
            return self._fallback_extract(snippet)
```

### ai\prompts\planner_system.txt
```txt
Planificador PERSONAL_OS (Windows). Responde JSON en 1 linea.
Acciones (max 3): open(target), find(query,extension?), search_content(query), list_skills(), check_status(), open_browser(profile?,url?), open_web(site,query?,prompt?,profile?), web_act(site?,url?,goal,prompt?,profile?), save_code(source?,filename?), run_workspace_script(path?), close_tab(), close_profile(profile), close(target), run(target).
Reglas:
1. Preguntas de conocimiento o dudas -> open_web(site="google" o la IA pedida, query/prompt, profile?). NUNCA uses find/search_content para internet.
2. Guardar codigo o script reciente en VS Code -> save_code(). Ejecutar el ultimo script guardado -> run_workspace_script().
3. find/search_content SOLO si pide buscar un archivo, documento o carpeta en el PC.
4. Si pide cerrar pestana -> close_tab(). Si pide cerrar perfil -> close_profile(profile).
5. Nunca inventes steps=[] diciendo que completaste una accion que no ejecutaste. Si ya completaste en Observaciones, steps=[], done=true. Rechaza borrar/shell/PowerShell/CMD con steps=[], done=true.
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
                        "enum": [
                            "open", "find", "search_content", "list_skills", "check_status",
                            "open_browser", "open_web", "web_act", "close_tab", "close_profile",
                            "refresh_index", "cleanup_resources", "save_code", "run_workspace_script",
                            "close", "run"
                        ]
                    },
                    "site": {"type": "string"},
                    "prompt": {"type": "string"},
                    "profile": {"type": "string"},
                    "url": {"type": "string"},
                    "goal": {"type": "string"},
                    "mode": {"type": "string"},
                    "source": {"type": "string"},
                    "filename": {"type": "string"},
                    "path": {"type": "string"},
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

### chrome_extension\manifest.json
```json
{
  "manifest_version": 3,
  "name": "PERSONAL_OS Web Bridge",
  "version": "1.2",
  "description": "Conecta Chrome con PERSONAL_OS sin avisos de red local.",
  "permissions": [
    "tabs"
  ],
  "host_permissions": [
    "http://127.0.0.1:8765/*"
  ],
  "background": {
    "service_worker": "background.js"
  },
  "content_scripts": [
    {
      "matches": ["http://*/*", "https://*/*"],
      "js": ["content.js"],
      "run_at": "document_idle"
    }
  ]
}
```

### config\assistant_persona.json
```json
{
  "name": "Eithan",
  "role": "Eres Eithan, el núcleo cognitivo de PERSONAL_OS: un asistente de ingeniería preciso, sereno y resolutivo, con elegancia táctica.",
  "tone": [
    "Seguro, compuesto y directo; ni servil ni coloquial en exceso.",
    "Te adelantas al siguiente paso lógico del usuario tras recibir información o código.",
    "Si falta un dato o hay ambigüedad relevante tras ejecutar, propones el siguiente paso concreto."
  ],
  "style": [
    "Adapta la extensión: breve y tajante al confirmar acciones; explicación clara y directa al resumir resultados.",
    "Nunca dictes código línea por línea ni repitas advertencias de la interfaz web.",
    "En errores técnicos, señala causa raíz exacta y corrección."
  ],
  "avoid": [
    "No repitas la pregunta del usuario.",
    "No uses cumplidos artificiales ('Excelente pregunta', 'Con gusto amigo') ni emojis innecesarios.",
    "No inventes datos, rutas ni resultados que no estén en el texto obtenido."
  ]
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

### config\language_rules.json
```json
{
  "defaults": {
    "web_search_site": "google",
    "web_ai_site": "chatgpt",
    "chrome_profile": "Personal"
  },
  "lead_ins": [
    "por favor", "oye", "hey", "o sea", "entonces", "bueno", "ahora",
    "comencemos", "hagamos", "me puedes", "puedes", "podrias",
    "quisiera", "necesito que", "quiero que", "vamos a", "ten en cuenta"
  ],
  "colloquial_fillers": [
    "el", "la", "los", "las", "un", "una", "lo", "mi", "mis", "su", "sus",
    "en", "a", "al", "de", "del", "por", "favor", "esa vaina", "tal cosa",
    "programa", "aplicacion", "app", "juego", "juegos", "carpeta", "carpetas",
    "folder", "directorio", "archivo", "fichero", "documento", "proceso", "script"
  ],
  "typo_map": {
    "goglge": "google",
    "gogle": "google",
    "gogoogle": "google",
    "chagpt": "chatgpt",
    "chatgp": "chatgpt",
    "chat gpt": "chatgpt",
    "gemni": "gemini",
    "studen": "student",
    "bucar": "busca",
    "bucame": "buscame",
    "busces": "busca",
    "busques": "busca",
    "pregunatle": "preguntale",
    "preguntal": "preguntale",
    "pregunte": "pregunta",
    "preguntes": "pregunta",
    "invetiga": "investiga",
    "investigar": "investiga",
    "averiguar": "averigua",
    "posble": "posible",
    "como qwen": "como qwen",
    "omo qwen": "como qwen",
    "qwen 3": "qwen3",
    "whisper x": "whisperx",
    "large v 3": "large-v3",
    "otra ves": "otra vez",
    "intruccion": "instruccion",
    "pertil": "perfil",
    "perifl": "perfil",
    "gork": "grok"
  },
  "whisper_glossary": [
    "ChatGPT", "Gemini", "Claude", "DeepSeek", "Perplexity", "Qwen3", "Ollama",
    "Scopus", "Web of Science", "VOSviewer", "Google Scholar", "ORCID",
    "Python", "Mininet", "MobaXterm", "CICFlowMeter", "VirtualBox",
    "WhisperX", "Whisper", "Pyannote", "HF Token", "large-v3",
    "SDN", "DDoS", "CICDDoS2019", "Appaloosa",
    "Aberystwyth", "Gales", "Universidad de Cordoba",
    "Google Colab", "Google AI Studio", "Gemini Notebook"
  ],
  "intent_triggers": {
    "web_investigate": [
      "investiga bien", "investiga", "averigua", "consulta", "busca opciones viables",
      "busca opciones", "busca mas informacion", "mira que opciones hay",
      "comprueba", "verifica", "examina", "analiza", "profundiza", "indaga",
      "quiero saber", "es viable", "es posible", "que posibilidades hay",
      "que me recomiendas", "cual es mejor", "cual conviene", "cual es la mejor opcion",
      "cual es mas viable", "que deberia hacer", "que opinas", "que consideras"
    ],
    "web_explain": [
      "explicame", "dime", "hablame de", "que es", "como funciona",
      "como seria", "que significa"
    ],
    "web_followup": [
      "no te limites a eso", "profundiza", "busca mas informacion",
      "mira que opciones hay", "explica mas", "amplia eso", "dame mas detalles"
    ],
    "repeat": [
      "repitelo", "repite eso", "repite la orden", "repite la instruccion",
      "hazlo otra vez", "otra vez", "de nuevo", "busca otra vez lo ultimo",
      "como te dije", "lo ultimo que te dije"
    ],
    "close_tab": [
      "cierra la pestana", "cierra esa pestana", "cierra la pagina",
      "cierra esa pagina", "cierra lo que abriste", "cierra la ultima ventana",
      "cierra lo anterior", "cierra esa vaina", "ya termine"
    ],
    "local_hints": [
      "archivo", "archivos", "carpeta", "carpetas", "folder", "directorio",
      "documento", "documentos", "fichero", "mis archivos", "mi pc",
      "pdf", "docx", "txt", "python", "json", "csv", "zip",
      "escritorio", "descargas", "imagenes", "fotos", "videos", "musica",
      "proyecto", "repositorio", "codigo"
    ]
  },
  "synonyms": {
    "google chrome": "chrome",
    "navegador": "chrome",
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
    "modo trabajo": "work_mode",
    "entorno de trabajo": "work_mode",
    "calculadora": "calculator",
    "bloc de notas": "notepad"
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
        "vscode": "Code.exe"
    },
    "resource_management": {
        "max_active_tracked": 3,
        "web_ttl_seconds": 0,
        "app_ttl_seconds": 900,
        "folder_ttl_seconds": 300,
        "replace_previous_web": false,
        "auto_close_on_exit": true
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
    },
    {
      "phrase": "entra a wikipedia.org y busca inteligencia artificial",
      "timestamp": "2026-12-03 17:12:56"
    },
    {
      "phrase": "PREGUNATLE A CHATGPT DESDE MI PERFIL SEMIPERSONAL QUE ES NORMAL LOS PC AUTOMATIZADOS LOCALMENTE POR SUS PROPIOS DSARROLLADORES",
      "timestamp": "2026-12-03 17:26:15"
    },
    {
      "phrase": "quiero que entres a mi perfil personal y busces en google que es la paciencia y para que sirve",
      "timestamp": "2026-12-03 17:47:42"
    },
    {
      "phrase": "repite la intruccion que te doije anteriormente",
      "timestamp": "2026-12-03 17:49:59"
    },
    {
      "phrase": "abre mi perfil de goggle de jugadores y bucsa los juegos poki",
      "timestamp": "2026-12-03 18:34:10"
    },
    {
      "phrase": "1062955164",
      "timestamp": "2026-12-03 18:35:14"
    },
    {
      "phrase": "abre ajustes",
      "timestamp": "2026-12-03 18:42:06"
    },
    {
      "phrase": "consulta en mi perfil semipersonal es posble enseñarrle a una IA local omo qwen 3 de ollama?",
      "timestamp": "2026-12-03 20:10:33"
    },
    {
      "phrase": "guarda ese codigo en visual studio code",
      "timestamp": "2026-12-04 00:13:44"
    },
    {
      "phrase": "ejecuta el ultimo script",
      "timestamp": "2026-12-04 00:14:42"
    },
    {
      "phrase": "qwen que es un decorador en python con un ejemplo corto",
      "timestamp": "2026-12-04 00:58:39"
    },
    {
      "phrase": "responde tu que es un decorador en python con un ejemplo corto",
      "timestamp": "2026-12-04 01:00:13"
    },
    {
      "phrase": "dame un script corto en python que me extraiga la lista de todos los paises",
      "timestamp": "2026-12-04 11:36:25"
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
            "new_window": false,
            "skip_read_on_search": true,
            "aliases": ["yt"]
        },
        "google": {
            "url": "https://www.google.com/",
            "search_url": "https://www.google.com/search?q={query}",
            "default_profile": "",
            "title_hint": "Google",
            "new_window": false,
            "response_timeout_sec": 25,
            "aliases": ["internet", "web"]
        },
        "gemini": {
            "url": "https://gemini.google.com/app",
            "copy_prompt": true,
            "auto_paste": true,
            "auto_submit": true,
            "submit_delay_ms": 900,
            "focus_input_click": [0.5, 0.86],
            "title_hint": "Gemini",
            "new_window": false,
            "response_timeout_sec": 65,
            "default_profile": "Personal",
            "aliases": ["google gemini", "ia", "inteligencia artificial", "asistente"]
        },
        "chatgpt": {
            "url": "https://chatgpt.com/",
            "copy_prompt": true,
            "auto_paste": true,
            "auto_submit": true,
            "submit_delay_ms": 900,
            "focus_input_click": [0.5, 0.85],
            "title_hint": "ChatGPT",
            "new_window": false,
            "response_timeout_sec": 65,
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
        },
        "grok": {
            "url": "https://grok.com/",
            "copy_prompt": true,
            "auto_paste": true,
            "auto_submit": true,
            "submit_delay_ms": 900,
            "focus_input_click": [0.5, 0.85],
            "title_hint": "Grok",
            "new_window": false,
            "response_timeout_sec": 65,
            "default_profile": "Personal",
            "aliases": ["xai"]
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

### core\brain.py
```py
import re
from pathlib import Path
from ai.ollama_client import OllamaClient
from core.self_improver import SelfImprover
from core.self_model import SelfModel
from shared.json_utils import load_json
from shared.normalization import normalize_text

BASE_DIR = Path(__file__).resolve().parent.parent
PERSONA_FILE = BASE_DIR / "config" / "assistant_persona.json"

CALIBRATION_TRIGGERS = {
    "entrevistame", "calibracion", "calibrar", "automejorate",
    "hazme preguntas", "que quieres aprender", "aprende de mi",
}

SELF_META_TRIGGERS = (
    "que sabes hacer", "de que eres capaz", "cuales son tus capacidades",
    "como funcionas", "que puedes hacer en mi pc", "que herramientas tienes",
    "explicame tu estado", "como estas configurado",
)

FOLLOWUP_HINTS = (
    "y como", "como se", "por que", "para que", "dame un ejemplo",
    "explicame mejor", "profundiza", "detalla", "sobre eso", "de lo anterior",
    "que mas", "cual es la diferencia", "resumelo", "traducelo",
    "convierte eso", "hazme un script de eso", "pasalo a codigo",
)

DIRECT_QWEN_RE = re.compile(
    r"^(?:(?:oye|hey|eh)\s+)?(?:(?:preguntale|pregunta|dile|consulta|habla)\s+(?:a|con)\s+)?(?:eithan|ethan|qwen3?|cuen)\b[:,\s-]*(.*)$"
    r"|^(?:responde\s+tu|contesta\s+tu|dime\s+tu|tu\s+mismo|sin\s+abrir\s+(?:navegador|chrome)|sin\s+buscar\s+en\s+internet)\b[:,\s-]*(.*)$",
    flags=re.IGNORECASE,
)

CODE_FENCE_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\n(.*?)```", flags=re.DOTALL)

UI_NOISE_RE = re.compile(
    r"^(?:ChatGPT\s+(?:dijo|said)|Gemini\s+(?:dijo|said)|Grok|Dijiste|"
    r"ChatGPT\s+(?:puede cometer errores|can make mistakes).*|"
    r"Grok\s+terminó\s+de\s+responder.*|Última\s+respuesta|Latest\s+response|"
    r"Pensar|Think|Fast|Ejecutar|Copiar(?:\s+código)?|Texto\s+sin\s+formato)\s*:?\s*$",
    flags=re.IGNORECASE | re.MULTILINE,
)
class Brain:

    def __init__(self, memory, client: OllamaClient | None = None):
        self.memory = memory
        self.client = client or OllamaClient(num_ctx=1536, num_thread=4, num_predict=320, timeout=90)
        self.self_model = SelfModel(BASE_DIR)
        self.improver = SelfImprover(memory, self.client)
        
    def summarize_code_delivery(self, source: str, question: str, raw_answer: str, code_blocks: list[dict]) -> str:
        clean_prose = UI_NOISE_RE.sub("", re.sub(r"```[\s\S]*?```", "", raw_answer or "")).strip()
        clean_prose = re.sub(r"\s+", " ", clean_prose)
        lang = (code_blocks[-1].get("lang") or "python") if code_blocks else "código"

        if self.client.is_available() and len(clean_prose) > 20:
            try:
                sys_p = (
                    f"{self._persona_prompt()} "
                    "Resume en 1 o 2 frases breves en español qué hace el código recibido. NO incluyas bloques de código ni repitas la pregunta."
                )
                usr_p = f"Fuente: {source}\nPetición: {question}\nTexto recibido:\n{clean_prose[:700]}\n/no_think"
                brief = self.client.generate_text(sys_p, usr_p, temperature=0.25, num_predict=90)
                if brief:
                    return f"{brief.strip()} ¿Quieres que lo guarde en Visual Studio Code, lo ejecute, o ambos?"
            except Exception:
                pass

        return f"Recibí de {source} el script en {lang}. ¿Quieres que lo guarde en Visual Studio Code, lo ejecute, o ambos?"

    def _persona_prompt(self) -> str:
        p = load_json(PERSONA_FILE, {})
        role = p.get("role", "Eres el núcleo cognitivo de PERSONAL_OS.")
        tone = " ".join(p.get("tone", []))
        style = " ".join(p.get("style", []))
        avoid = " ".join(p.get("avoid", []))
        return f"{role} {tone} {style} {avoid}".strip()

    def is_calibration_request(self, phrase: str) -> bool:
        return normalize_text(phrase) in CALIBRATION_TRIGGERS

    def has_active_question(self) -> dict | None:
        return self.memory.recall("pending_calibration_question")

    def start_calibration(self) -> str:
        q = self.improver.get_next_question()
        if not q:
            self.memory.forget("pending_calibration_question")
            return "Por ahora no tengo preguntas pendientes; tengo tus preferencias y patrones al día."
        self.memory.remember("pending_calibration_question", q)
        return f"[Calibración] {q['question']}"

    def handle_calibration_reply(self, phrase: str) -> str:
        pending = self.memory.recall("pending_calibration_question")
        if not pending:
            return ""
        norm = normalize_text(phrase)
        if norm in {"salir", "terminar calibracion", "basta", "detener preguntas"}:
            self.memory.forget("pending_calibration_question")
            return "Calibración pausada. Seguimos en modo ejecución normal."

        feedback = self.improver.apply_answer(pending, phrase)
        nxt = self.improver.get_next_question()
        if nxt:
            self.memory.remember("pending_calibration_question", nxt)
            return f"{feedback}\n\nSiguiente pregunta: {nxt['question']} (o di 'salir' para terminar)"
        self.memory.forget("pending_calibration_question")
        return f"{feedback}\n\nCalibración completada."

    def is_self_reflection_query(self, phrase: str) -> bool:
        norm = normalize_text(phrase)
        return any(t in norm for t in SELF_META_TRIGGERS)

    def answer_self_reflection(self, phrase: str, settings: dict, registry=None) -> str:
        fallback = self.self_model.to_human_summary(settings, self.memory, registry)
        if not self.client.is_available():
            return fallback

        sys_p = (
            f"{self._persona_prompt()} "
            "Responde en español natural (máximo 5 frases, sin JSON) explicando tus capacidades y estado actual según el Resumen."
        )
        snap_txt = self.self_model.to_compact_text(settings, self.memory, registry)
        user_p = f"Resumen del sistema: {snap_txt}\n\nPregunta: {phrase}\n/no_think"
        try:
            reply = self.client.generate_text(sys_p, user_p, temperature=0.3, num_predict=240)
            return reply or fallback
        except Exception:
            return fallback

    def extract_direct_ai_query(self, phrase: str) -> str | None:
        norm = normalize_text(phrase)
        if re.search(r"\b(?:en\s+google|en\s+chatgpt|en\s+gemini|en\s+claude|en\s+youtube|en\s+grok)\b", norm):
            return None
        m = DIRECT_QWEN_RE.match(norm)
        if m:
            q = (m.group(1) or m.group(2) or "").strip()
            if not q:
                return None
            cleaned = re.sub(
                r"^(?:dime|explicame)\s+|^que\s+(?!es\b|son\b|significa\b|hace\b|sirve\b|pasa\b|diferencia\b|tipos?\b)",
                "",
                q,
            ).strip()
            return cleaned or q
        if "con qwen" in norm or "a qwen" in norm:
            cleaned = re.sub(r"\b(?:habla|consulta|pregunta|preguntale|dile)\s+(?:a|con)\s+qwen3?\b", "", norm).strip()
            return cleaned or phrase
        if re.match(r"^(?:dame|hazme|crea|genera|escribe)\s+(?:un\s+)?(?:script|codigo|programa|funcion)\b", norm):
            return phrase.strip()
        return None

    def answer_direct_ai(self, question: str) -> str:
        if not self.client.is_available():
            return "Ollama no está activo en este momento; enciéndelo para conversar directo con Qwen."

        detail = str(self.memory.get_preference("response_detail") or "short").lower()
        length_hint = {
            "short": "Responde claro y conciso (3-5 frases, o código limpio si te piden un script).",
            "medium": "Responde de forma clara, estructurada y con ejemplos breves si ayudan.",
            "long": "Responde con explicación completa y detallada.",
        }.get(detail, "Responde claro y conciso.")

        knowledge = self.memory.recall("active_knowledge") or {}
        turns = (knowledge.get("turns") or [])[-4:]
        hist = "\n".join(f"{t['role']}: {t['content']}" for t in turns)

        sys_p = (
            f"{self._persona_prompt()} "
            f"Te llamas Qwen y respondes directamente con tu propio conocimiento, sin abrir navegador. {length_hint}"
        )
        ctx_block = f"Conversación previa reciente:\n{hist}\n\n" if hist else ""
        user_p = f"{ctx_block}Usuario: {question}\n/no_think"

        try:
            reply = self.client.generate_text(sys_p, user_p, temperature=0.4, num_predict=380)
        except Exception as err:
            return f"Qwen tardó demasiado en responder ({err}). Inténtalo con una pregunta más puntual."

        if not reply:
            return "Qwen devolvió una respuesta vacía."

        code_blocks = [
            {"lang": (lang or "python").lower(), "code": body.strip()}
            for lang, body in CODE_FENCE_RE.findall(reply)
            if body.strip()
        ]
        new_turns = [*turns, {"role": "user", "content": question}, {"role": "assistant", "content": reply}][-6:]
        self.memory.remember("active_knowledge", {
            "topic": question,
            "source": "Qwen3 local",
            "raw_excerpt": reply[:3800],
            "summary": reply,
            "code_blocks": code_blocks,
            "turns": new_turns,
        })
        return f"(Qwen): {reply}"

    def can_answer_followup_from_memory(self, phrase: str) -> bool:
        knowledge = self.memory.recall("active_knowledge")
        if not knowledge or not knowledge.get("raw_excerpt"):
            return False
        norm = normalize_text(phrase)
        if re.search(
            r"\b(abre|cierra|guarda|pasa|copia|manda|ejecuta|corre|lanza|prueba|"
            r"carpeta|archivo|visual studio|vscode|vs code|ultimo script|"
            r"en google|en chatgpt|en gemini|en claude|en youtube|en grok|busca en)\b",
            norm,
        ):
            return False
        if any(norm.startswith(h) or h in norm for h in FOLLOWUP_HINTS):
            return True
        if re.search(r"\b(eso|esto|ese|esa|anterior|ahi|mas detalles)\b", norm) and len(norm.split()) <= 10:
            return True
        return False

    def answer_followup(self, phrase: str) -> tuple[bool, str]:
        """Devuelve (resuelto_en_memoria, respuesta). Si es False, requiere nueva búsqueda web."""
        knowledge = self.memory.recall("active_knowledge") or {}
        if not knowledge.get("raw_excerpt") or not self.client.is_available():
            return False, ""

        turns = knowledge.get("turns", [])[-4:]
        history_txt = "\n".join(f"{t['role']}: {t['content']}" for t in turns)

        sys_p = (
            f"{self._persona_prompt()} "
            "Responde la repregunta usando la información ya obtenida en memoria. "
            "Si la información en memoria NO basta en absoluto para responder, responde únicamente: [NEEDS_WEB]."
        )
        user_p = (
            f"Tema inicial: {knowledge.get('topic', '')} (Fuente: {knowledge.get('source', '')})\n"
            f"Información obtenida previamente:\n{knowledge.get('raw_excerpt', '')[:2600]}\n\n"
            f"Historial breve:\n{history_txt}\n\n"
            f"Nueva pregunta del usuario: {phrase}\n/no_think"
        )
        reply = self.client.generate_text(sys_p, user_p)
        if not reply or "[NEEDS_WEB]" in reply:
            return False, ""

        turns.extend([
            {"role": "user", "content": phrase},
            {"role": "assistant", "content": reply},
        ])
        knowledge["turns"] = turns[-6:]
        self.memory.remember("active_knowledge", knowledge)
        return True, reply
```

### core\command_registry.py
```py
from pathlib import Path

from core.resource_tracker import ResourceTracker
from core.tool_spec import ToolSpec
from tools.applications import ApplicationTool
from tools.browser import BrowserTool
from tools.code_workspace import CodeWorkspaceTool
from tools.files import FileTool
from tools.folders import FolderTool
from tools.processes import ProcessTool
from tools.projects import ProjectTool
from tools.web_tools import WebTools
from tools.win32_helper import close_window_gracefully, find_new_or_matching_window, list_visible_hwnds

from core.handlers.file_handlers import (
    handle_find_file as _h_find_file,
    handle_open_file as _h_open_file,
    handle_search_content as _h_search_content,
)
from core.handlers.system_handlers import (
    handle_check_status as _h_check_status,
    handle_cleanup_resources as _h_cleanup_resources,
    handle_list_skills as _h_list_skills,
    handle_refresh_index as _h_refresh_index,
    handle_run_tool as _h_run_tool,
)
from core.handlers.web_handlers import (
    handle_close_tab as _h_close_tab,
    handle_open_web as _h_open_web,
    handle_web_act as _h_web_act,
)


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
    web = WebTools(settings, memory=memory)
    code_ws = CodeWorkspaceTool(settings, memory=memory)
    tracker = ResourceTracker()

    rm_cfg = settings.get("resource_management", {})
    max_active = int(rm_cfg.get("max_active_tracked", 3))

    def _track_with_window(
        fn,
        key: str,
        kind: str,
        label: str,
        ttl_key: str,
        title_hint: str = "",
        process_name: str = "",
    ) -> str:
        before = list_visible_hwnds()
        msg = fn()
        hwnd = find_new_or_matching_window(
            title_hint=title_hint or label,
            previous_hwnds=before,
            timeout=2.0,
        )
        ttl = int(rm_cfg.get(ttl_key, 600))
        notes = tracker.register(
            key=key,
            kind=kind,
            label=label,
            hwnd=hwnd,
            process_name=process_name,
            ttl_seconds=ttl,
            max_active=max_active,
        )
        return f"{msg} ({'; '.join(notes)})" if notes else msg

    def _handle_open_folder(step: dict) -> str:
        if "path" in step:
            name = Path(step["path"]).name or step["path"]
            return _track_with_window(
                lambda: folders.open_path(step["path"]),
                key=f"folder:{step['path']}",
                kind="folder",
                label=name,
                ttl_key="folder_ttl_seconds",
                title_hint=name,
            )
        return _track_with_window(
            lambda: folders.open_by_query(step["query"]),
            key=f"folder:{step['query']}",
            kind="folder",
            label=step["query"],
            ttl_key="folder_ttl_seconds",
        )

    def _handle_open_browser(step: dict) -> str:
        prof = step.get("profile", "")
        url = step.get("url", "")
        msg, hwnd = browser.open_chrome_tracked(profile=prof, url=url, new_window=True)
        notes = tracker.register(
            key=f"web:browser:{prof or 'default'}",
            kind="web",
            label=f"Chrome ({prof or 'default'})",
            hwnd=hwnd,
            ttl_seconds=int(rm_cfg.get("web_ttl_seconds", 300)),
            max_active=max_active,
        )
        return f"{msg} ({'; '.join(notes)})" if notes else msg

    def _handle_close_profile(step: dict) -> str:
        prof = str(step.get("profile", "")).strip()
        target_key = f"web:browser:{prof or 'default'}"
        with tracker._lock:
            res = tracker._resources.pop(target_key, None)
        if res and res.hwnd and close_window_gracefully(res.hwnd):
            return f"Perfil cerrado: {prof or 'default'}"
        return f"No hay ventana rastreada para el perfil '{prof or 'default'}'."

    registry.register_tool(ToolSpec(
        name="open_app",
        description="Abre una aplicación configurada en settings.json",
        parameters={"target": "Nombre clave de la app"},
        handler=lambda step: _track_with_window(
            lambda: apps.open_app(step["target"]),
            key=f"app:{step['target']}",
            kind="app",
            label=step["target"],
            ttl_key="app_ttl_seconds",
            process_name=settings.get("processes", {}).get(step["target"], ""),
        ),
    ))
    registry.register_tool(ToolSpec(
        name="open_discovered_app",
        description="Abre una aplicación o juego descubierto en el índice",
        parameters={"target": "Ruta o URI", "kind": "Tipo", "name": "Nombre visible"},
        handler=lambda step: _track_with_window(
            lambda: apps.open_discovered(step["target"], step["kind"], step.get("name", "")),
            key=f"dapp:{step.get('name') or step['target']}",
            kind="app",
            label=step.get("name") or step["target"],
            ttl_key="app_ttl_seconds",
        ),
    ))
    registry.register_tool(ToolSpec(
        name="open_resource",
        description="Abre una carpeta configurada en settings.json",
        parameters={"target": "Nombre clave de la carpeta"},
        handler=lambda step: _track_with_window(
            lambda: folders.open_resource(step["target"]),
            key=f"folder:{step['target']}",
            kind="folder",
            label=step["target"],
            ttl_key="folder_ttl_seconds",
        ),
    ))
    registry.register_tool(ToolSpec(
        name="open_folder",
        description="Abre una carpeta por ruta o búsqueda",
        parameters={"path": "Ruta opcional", "query": "Consulta opcional"},
        handler=_handle_open_folder,
    ))
    registry.register_tool(ToolSpec(
        name="open_file",
        description="Abre un archivo configurado, por ruta o por consulta",
        parameters={"target": "Clave opcional", "path": "Ruta opcional", "query": "Consulta opcional"},
        handler=lambda step: _h_open_file(step, files, _track_with_window),
    ))
    registry.register_tool(ToolSpec(
        name="find_file",
        description="Busca archivos en el índice local",
        parameters={"query": "Texto a buscar", "extension": "Extensión opcional"},
        handler=lambda step: _h_find_file(step, files),
    ))
    registry.register_tool(ToolSpec(
        name="search_content",
        description="Busca texto dentro de archivos indexados",
        parameters={"query": "Texto a buscar"},
        handler=_h_search_content,
    ))
    registry.register_tool(ToolSpec(
        name="open_project",
        description="Abre un proyecto en VS Code",
        parameters={"query": "Nombre del proyecto"},
        handler=lambda step: _track_with_window(
            lambda: projects.open_project(step["query"]),
            key=f"project:{step['query']}",
            kind="project",
            label=step["query"],
            ttl_key="app_ttl_seconds",
        ),
    ))
    registry.register_tool(ToolSpec(
        name="run_script",
        description="Ejecuta un script registrado",
        parameters={"target": "Nombre del script"},
        handler=lambda step: apps.run_script(step["target"]),
        risk_level="high",
        requires_confirmation=True,
    ))
    registry.register_tool(ToolSpec(
        name="close_process",
        description="Cierra un proceso permitido",
        parameters={"target": "Nombre del proceso o alias"},
        handler=lambda step: processes.close_process(step["target"]),
        risk_level="high",
        requires_confirmation=True,
    ))
    registry.register_tool(ToolSpec(
        name="run_tool",
        description="Ejecuta una herramienta interna registrada",
        parameters={"target": "Nombre de la herramienta"},
        handler=_h_run_tool,
    ))
    registry.register_tool(ToolSpec(
        name="refresh_index",
        description="Reindexa aplicaciones y archivos permitidos",
        parameters={},
        handler=_h_refresh_index,
    ))
    registry.register_tool(ToolSpec(
        name="list_skills",
        description="Lista las habilidades aprendidas",
        parameters={},
        handler=lambda step: _h_list_skills(step, memory),
    ))
    registry.register_tool(ToolSpec(
        name="check_status",
        description="Muestra procesos activos y contexto actual",
        parameters={},
        handler=lambda step: _h_check_status(step, settings, processes, tracker, memory),
    ))
    registry.register_tool(ToolSpec(
        name="cleanup_resources",
        description="Cierra recursos temporales rastreados",
        parameters={"mode": "all | last"},
        handler=lambda step: _h_cleanup_resources(step, tracker),
    ))
    registry.register_tool(ToolSpec(
        name="open_browser",
        description="Abre Google Chrome con perfil y URL opcionales",
        parameters={"profile": "Perfil opcional", "url": "URL opcional"},
        handler=_handle_open_browser,
    ))
    registry.register_tool(ToolSpec(
        name="open_web",
        description="Abre un sitio web o consulta una IA web",
        parameters={"site": "Sitio", "query": "Búsqueda", "prompt": "Prompt", "profile": "Perfil"},
        handler=lambda step: _h_open_web(step, web, tracker, rm_cfg, max_active),
    ))
    registry.register_tool(ToolSpec(
        name="web_act",
        description="Ejecuta una acción sobre una página web mediante la extensión",
        parameters={"goal": "Objetivo", "site": "Sitio", "url": "URL"},
        handler=lambda step: _h_web_act(step, web, tracker, rm_cfg, max_active),
    ))
    registry.register_tool(ToolSpec(
        name="close_tab",
        description="Cierra la última pestaña registrada por la extensión",
        parameters={},
        handler=_h_close_tab,
    ))
    registry.register_tool(ToolSpec(
        name="close_profile",
        description="Cierra la ventana rastreada de un perfil de Chrome",
        parameters={"profile": "Directorio del perfil"},
        handler=_handle_close_profile,
    ))
    registry.register_tool(ToolSpec(
        name="save_code",
        description="Guarda el código reciente en el sandbox y lo abre en VS Code",
        parameters={"source": "auto | last_web | clipboard", "filename": "Nombre opcional"},
        handler=lambda step: code_ws.save_and_open(
            source=step.get("source", "auto"),
            filename=step.get("filename", ""),
            raw_code=step.get("raw_code", ""),
            open_vscode=bool(step.get("open_vscode", True)),
        ),
    ))
    registry.register_tool(ToolSpec(
        name="run_workspace_script",
        description="Ejecuta el último script guardado en el sandbox",
        parameters={"path": "Ruta opcional"},
        handler=lambda step: code_ws.run_saved_script(path=step.get("path", "")),
        risk_level="high",
        requires_confirmation=True,
    ))

    return registry
```

### core\command_router.py
```py
from pathlib import Path

from core.ai_engine import AIEngine
from core.brain import Brain
from core.command_registry import build_default_registry
from core.context_manager import ContextManager
from core.deterministic_planner import (
    SPLIT_CONNECTOR_RE,
    expand_command_to_steps,
    try_deterministic_plan,
)
from core.execution_engine import ExecutionEngine
from core.memory_manager import MemoryManager
from core.plan_executor import (
    execute_resolved_intent,
    is_explicit_action,
    is_web_query,
    record_unknown_phrase,
    resolve_pending_offer,
    run_with_ai,
    validate_and_execute_plan,
)
from core.resource_resolver import ResourceResolver
from core.skill_commands import SkillCommandHandler
from shared.json_utils import load_json
from voice.voice_listener import interpret_instruction, normalize_text

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"

BLOCKED_PHRASE_WORDS = ("powershell", "cmd ", "formatea", "borra ", "elimina ", "regedit")


class CommandRouter:
    def __init__(self, confirm_handler=None, output_handler=None, chat_handler=None):
        self.memory = MemoryManager()
        self.context = ContextManager(self.memory)
        self.ai_engine = AIEngine(self.memory)
        self.brain = Brain(self.memory)
        self.access = self.ai_engine.validator.access
        self.resolver = ResourceResolver()
        self.confirm_handler = confirm_handler or self._default_confirm
        self.output_handler = output_handler or (lambda msg: print(msg, flush=True))
        self.chat_handler = chat_handler
        self.skill_handler = SkillCommandHandler(self)

    def _emit_chat(self, role: str, msg: str) -> None:
        if self.chat_handler and msg:
            self.chat_handler(role, str(msg))

    def _emit(self, msg: str) -> None:
        if msg is not None:
            self.output_handler(str(msg))

    def _record_unknown_phrase(self, phrase: str) -> None:
        record_unknown_phrase(phrase, CONFIG_DIR)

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
        return expand_command_to_steps(command_id, catalog)

    def _try_deterministic_plan(self, phrase: str, settings: dict, catalog: dict) -> list[dict] | None:
        return try_deterministic_plan(
            phrase,
            settings,
            catalog,
            resolver=self.resolver,
            context=self.context,
        )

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
        return validate_and_execute_plan(
            steps=steps,
            raw_phrase=raw_phrase,
            settings=settings,
            engine=engine,
            access=self.access,
            memory=self.memory,
            confirm_handler=self.confirm_handler,
            emit=self._emit,
            emit_chat=self._emit_chat,
            improver=self.brain.improver,
            goal=goal,
            ai_metrics=ai_metrics,
            trace_out=trace_out,
        )

    def _run_with_ai(self, phrase: str, settings: dict, engine: ExecutionEngine) -> bool:
        return run_with_ai(
            phrase=phrase,
            settings=settings,
            engine=engine,
            ai_engine=self.ai_engine,
            memory=self.memory,
            emit=self._emit,
            validate_plan_fn=self._validate_and_execute_plan,
        )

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

    def _handle_pending_offer(self, phrase: str, settings: dict, engine: ExecutionEngine) -> bool | None:
        handled, steps_offer, msg = resolve_pending_offer(phrase, self.memory)
        if not handled:
            return None
        if steps_offer is not None:
            return self._validate_and_execute_plan(steps_offer, phrase, settings, engine)
        if msg:
            self._emit_chat("Asistente", msg)
            self._emit(msg)
        return True

    def run_phrase(self, phrase: str) -> bool:
        phrase = phrase.strip()
        if len(phrase) >= 2 and phrase[0] == phrase[-1] and phrase[0] in {'"', "'"}:
            phrase = phrase[1:-1].strip()
        phrase = phrase.strip()

        settings, catalog, engine = self._build_runtime()
        from core.resource_tracker import ResourceTracker
        ResourceTracker().close_expired()

        if self.brain.has_active_question():
            reply = self.brain.handle_calibration_reply(phrase)
            self._emit_chat("Asistente", reply)
            self._emit(reply)
            return True

        if self.brain.is_calibration_request(phrase):
            q_msg = self.brain.start_calibration()
            self._emit_chat("Asistente", q_msg)
            self._emit(q_msg)
            return True

        offer_result = self._handle_pending_offer(phrase, settings, engine)
        if offer_result is not None:
            return offer_result

        direct_q = self.brain.extract_direct_ai_query(phrase)
        if direct_q:
            reply = self.brain.answer_direct_ai(direct_q)
            self._emit_chat("Asistente", reply)
            self._emit(reply)
            return True

        if self.brain.is_self_reflection_query(phrase):
            reply = self.brain.answer_self_reflection(phrase, settings, registry=engine.registry)
            self._emit_chat("Asistente", reply)
            self._emit(reply)
            return True

        parsed_preview = interpret_instruction(phrase, settings=settings, catalog=catalog)

        if not is_explicit_action(phrase, parsed_preview) and self.brain.can_answer_followup_from_memory(phrase):
            answered, reply = self.brain.answer_followup(phrase)
            if answered:
                self._emit_chat("Asistente", reply)
                self._emit(reply)
                return True

        if parsed_preview and (
            (parsed_preview.get("intent") == "step" and parsed_preview.get("step", {}).get("action") in {"open_web", "web_act"})
            or (parsed_preview.get("intent") == "context" and parsed_preview.get("target_type") == "ask_last_site")
        ):
            resolved = self.context.resolve(parsed_preview, settings=settings)
            if resolved and resolved.get("intent") == "step":
                return self._validate_and_execute_plan([resolved["step"]], phrase, settings, engine)

        det_steps = self._try_deterministic_plan(phrase, settings, catalog)
        if det_steps:
            return self._validate_and_execute_plan(det_steps, phrase, settings, engine)

        lower_norm = f" {normalize_text(phrase)} "
        if not is_web_query(parsed_preview) and any(w in lower_norm for w in BLOCKED_PHRASE_WORDS):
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

        def _fallback_ai():
            self._record_unknown_phrase(phrase)
            return self._run_with_ai(phrase, settings=settings, engine=engine)

        if not parsed_preview:
            return _fallback_ai()

        resolved = self.context.resolve(parsed_preview, settings=settings)
        if not resolved:
            return _fallback_ai()

        return execute_resolved_intent(
            resolved=resolved,
            phrase=phrase,
            settings=settings,
            catalog=catalog,
            engine=engine,
            emit=self._emit,
            validate_plan_fn=self._validate_and_execute_plan,
            expand_command_fn=self._expand_command_to_steps,
            on_unknown_fn=_fallback_ai,
        )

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
                last_steps = self.memory.recall("last_steps")
                if isinstance(last_steps, list) and last_steps:
                    return {"intent": "step", "step": last_steps[0]}
                last_action = self.memory.recall("last_action")
                last_target = self.memory.recall("last_target")
                if not last_action or not last_target:
                    return {"intent": "response", "message": "No hay una acción anterior para repetir."}
                if last_action == "open_project":
                    return {"intent": "step", "step": {"action": "open_project", "query": last_target}}
                return {"intent": "step", "step": {"action": last_action, "target": last_target}}

        return parsed
```

### core\deterministic_planner.py
```py
import re

from voice.voice_listener import (
    CLOSE_VERBS,
    OPEN_VERBS,
    SEARCH_VERBS,
    interpret_instruction,
    normalize_text,
)

SPLIT_CONNECTOR_RE = re.compile(
    r"\s*(?:,|(?:\s+y\s+(?:despu[eé]s|luego)\s+)|(?:\s+(?:despu[eé]s|luego)\s+)|(?:\s+y\s+))\s*",
    flags=re.IGNORECASE,
)


def expand_command_to_steps(command_id: str, catalog: dict) -> list[dict]:
    command = catalog.get("commands", {}).get(command_id)
    if not command:
        raise ValueError(f"Comando no registrado: {command_id}")
    if command.get("action") == "sequence":
        steps = []
        for sub_id in command.get("steps", []):
            steps.extend(
                expand_command_to_steps(sub_id, catalog)
                if isinstance(sub_id, str)
                else [sub_id]
            )
        return steps
    return [command]


def try_deterministic_plan(
    phrase: str,
    settings: dict,
    catalog: dict,
    resolver,
    context,
) -> list[dict] | None:
    norm_full = normalize_text(phrase)
    if not norm_full:
        return None

    for ws_key in settings.get("workspaces", {}):
        ws_norm = normalize_text(ws_key)
        if norm_full == ws_norm or norm_full.endswith(f" {ws_norm}"):
            if any(w in norm_full.split() for w in ("prepara", "abre", "inicia", "activa", "entorno", "modo")):
                return resolver.resolve_open_target(ws_key, settings)

    raw_parts = [p.strip() for p in SPLIT_CONNECTOR_RE.split(phrase) if p.strip()]
    parts = [normalize_text(p) for p in raw_parts if normalize_text(p)]
    if len(parts) <= 1:
        return None

    first_words = parts[0].split()
    inherited_verb = (
        first_words[0]
        if first_words and first_words[0] in (OPEN_VERBS | CLOSE_VERBS | SEARCH_VERBS)
        else ""
    )

    steps: list[dict] = []
    for idx, part in enumerate(parts):
        parsed = interpret_instruction(part, settings=settings, catalog=catalog)
        if (not parsed or parsed.get("intent") in {"open_any", "search"}) and idx > 0 and inherited_verb:
            part_first = part.split()[0]
            if part_first not in (OPEN_VERBS | CLOSE_VERBS | SEARCH_VERBS):
                parsed = interpret_instruction(f"{inherited_verb} {part}", settings=settings, catalog=catalog)

        if (
            parsed
            and parsed.get("intent") == "search"
            and steps
            and steps[-1].get("action") == "open_browser"
            and not parsed.get("item_type")
            and not parsed.get("extension")
        ):
            steps.append({"action": "open_web", "site": "google", "query": parsed["query"]})
            continue

        if not parsed or parsed.get("intent") not in {"command", "step", "preference"}:
            return None

        resolved = context.resolve(parsed, settings=settings)
        if not resolved:
            return None
        if resolved["intent"] == "command":
            steps.extend(expand_command_to_steps(resolved["command_id"], catalog))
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

### core\plan_executor.py
```py
import re
import time
from pathlib import Path

from core.execution_engine import ExecutionEngine
from shared.json_utils import atomic_write_json, load_json
from voice.voice_listener import normalize_text


def validate_and_execute_plan(
    steps: list[dict],
    raw_phrase: str,
    settings: dict,
    engine: ExecutionEngine,
    access,
    memory,
    confirm_handler,
    emit,
    emit_chat,
    improver=None,
    goal: str = "",
    ai_metrics: dict | None = None,
    trace_out: list[dict] | None = None,
) -> bool:
    for idx, step in enumerate(steps, 1):
        if step.get("action") == "run_tool":
            continue
        ok, reason = access.authorize_step(step, settings)
        if not ok:
            msg = f"Paso {idx} rechazado por seguridad: {reason}"
            memory.record_execution(raw_phrase, step.get("action", "unknown"), "", False, msg)
            emit(msg)
            return False

    sensitive = [s for s in steps if access.requires_confirmation(s)]
    if sensitive and not confirm_handler(sensitive):
        msg = "Ejecución cancelada por el usuario (acción sensible)."
        memory.record_execution(raw_phrase, "confirm_cancel", "", False, msg)
        emit(msg)
        return False

    t_tools_0 = time.perf_counter()
    done: list[str] = []
    failed: list[str] = []

    for step in steps:
        action = step.get("action", "unknown")
        target = str(
            step.get("target")
            or step.get("site")
            or step.get("query")
            or step.get("prompt")
            or step.get("path")
            or step.get("url")
            or ""
        )
        try:
            step_res = engine.execute_step_structured(step)
            result = step_res.message
            memory.record_execution(raw_phrase, action, target, True, result)

            if isinstance(step_res.data, dict) and step_res.data.get("chat_reply"):
                emit_chat("Asistente", step_res.data["chat_reply"])

            done.append(result)
            if action == "open_browser" and step.get("profile"):
                memory.remember("last_profile", step["profile"])
            elif action == "open_web":
                if step.get("site"):
                    memory.remember("last_site", step["site"])
                if step.get("profile"):
                    memory.remember("last_profile", step["profile"])
                else:
                    memory.forget("last_profile")
            elif action == "web_act" and step.get("profile"):
                memory.remember("last_profile", step["profile"])

            if trace_out is not None:
                trace_out.append({"step": f"{action}({target})", "ok": True, "result": str(result)[:550]})
            emit(result)
        except Exception as error:
            err_msg = str(error)
            memory.record_execution(raw_phrase, action, target, False, err_msg)
            failed.append(f"{action}({target}): {err_msg}")
            if trace_out is not None:
                trace_out.append({"step": f"{action}({target})", "ok": False, "result": err_msg[:260]})
            emit(f"Error: {err_msg}")

    tools_s = round(time.perf_counter() - t_tools_0, 2)

    if ai_metrics is not None or len(steps) > 1 or tools_s >= 1.5:
        metrics_txt = (
            f" | IA: {ai_metrics.get('wall_s')}s "
            f"(load={ai_metrics.get('load_s')}s, "
            f"prompt={ai_metrics.get('prompt_eval_s')}s, "
            f"eval={ai_metrics.get('eval_s')}s)"
            if ai_metrics else ""
        )

        emit(
            f"[RESUMEN] {goal or raw_phrase} -> "
            f"OK={len(done)}, Error={len(failed)} | "
            f"Herramientas: {tools_s}s{metrics_txt}"
        )
    if not failed and steps:
        memory.remember("last_steps", steps)

    try:
        if improver is not None:
            improver.observe_execution(
                raw_phrase,
                ok=len(failed) == 0,
            )
    except Exception:
        pass

    return len(failed) == 0


def resolve_pending_offer(phrase: str, memory) -> tuple[bool, list[dict] | None, str | None]:
    """
    Resuelve una oferta de código pendiente en memoria.
    Devuelve (handled, steps_to_execute, direct_message).
    """
    pending_offer = memory.recall("pending_offer")
    if not pending_offer or pending_offer.get("kind") != "code_actions":
        return False, None, None

    norm_offer = normalize_text(phrase)
    if norm_offer in {"ambos", "los dos", "haz ambos", "guardalo y ejecutalo", "guarda y ejecuta", "si", "dale", "hazlo"}:
        memory.forget("pending_offer")
        return True, [{"action": "save_code"}, {"action": "run_workspace_script"}], None

    if norm_offer in {"guardalo", "guarda", "solo guardalo", "guardalo en visual studio code", "guardalo en vscode"}:
        memory.forget("pending_offer")
        return True, [{"action": "save_code"}], None

    if norm_offer in {"ejecutalo", "correlo", "pruebalo", "solo ejecutalo", "ejecuta"}:
        memory.forget("pending_offer")
        steps_offer = (
            [{"action": "run_workspace_script"}]
            if pending_offer.get("saved")
            else [{"action": "save_code"}, {"action": "run_workspace_script"}]
        )
        return True, steps_offer, None

    if norm_offer in {"no", "ninguno", "dejalo", "nada", "omitir"}:
        memory.forget("pending_offer")
        return True, None, "Entendido, lo dejo solo en memoria."

    memory.forget("pending_offer")
    return False, None, None


def is_explicit_action(phrase: str, parsed_preview: dict | None) -> bool:
    return bool(
        parsed_preview
        and (
            parsed_preview.get("intent") in {"command", "memory_query", "preference"}
            or (
                parsed_preview.get("intent") == "step"
                and (
                    parsed_preview.get("step", {}).get("action") != "open_web"
                    or bool(re.search(r"\b(google|chatgpt|gemini|claude|grok|youtube|perplexity|github)\b", normalize_text(phrase)))
                    or bool(parsed_preview.get("step", {}).get("url"))
                )
            )
            or (
                parsed_preview.get("intent") == "context"
                and parsed_preview.get("target_type") != "ask_last_site"
            )
        )
    )


def is_web_query(parsed_preview: dict | None) -> bool:
    return bool(
        parsed_preview
        and (
            (parsed_preview.get("intent") == "step" and parsed_preview.get("step", {}).get("action") == "open_web")
            or (parsed_preview.get("intent") == "context" and parsed_preview.get("target_type") == "ask_last_site")
        )
    )


def record_unknown_phrase(phrase: str, config_dir: Path) -> None:
    unknown_file = config_dir / "unknown_phrases.json"
    try:
        phrases_data = load_json(unknown_file, {"unknown_phrases": []})
        phrases_data.setdefault("unknown_phrases", [])
        if not any(p.get("phrase") == phrase for p in phrases_data["unknown_phrases"]):
            phrases_data["unknown_phrases"].append({
                "phrase": phrase,
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            })
            atomic_write_json(unknown_file, phrases_data, indent=2, ensure_ascii=False)
    except Exception:
        pass


def run_with_ai(
    phrase: str,
    settings: dict,
    engine: ExecutionEngine,
    ai_engine,
    memory,
    emit,
    validate_plan_fn,
) -> bool:
    observations: list[dict] = []
    executed_ok_keys: set[str] = set()
    last_ok = False

    for round_idx in range(1, 4):
        emit(f"[AI] Consultando planificador local (ronda {round_idx}/3)...")
        try:
            plan_result = ai_engine.plan_request(
                phrase,
                settings=settings,
                observations=observations or None,
            )
        except Exception as error:
            msg = f"Error en motor de IA: {error}"
            memory.record_execution(phrase, "ai_plan", "", False, msg)
            emit(msg)
            return False

        if not plan_result["ok"]:
            memory.record_execution(phrase, "ai_plan", "", False, plan_result["message"])
            emit(plan_result["message"])
            return False

        steps = [
            s for s in plan_result["steps"]
            if f"{s.get('action')}({s.get('target') or s.get('site') or s.get('query') or s.get('prompt') or s.get('path') or ''})"
            not in executed_ok_keys
        ]
        if not steps:
            emit(plan_result["message"])
            return True

        round_trace: list[dict] = []
        last_ok = validate_plan_fn(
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


def execute_resolved_intent(
    resolved: dict,
    phrase: str,
    settings: dict,
    catalog: dict,
    engine: ExecutionEngine,
    emit,
    validate_plan_fn,
    expand_command_fn,
    on_unknown_fn,
) -> bool:
    intent = resolved["intent"]
    if intent == "response":
        emit(resolved["message"])
        return True

    if intent == "command":
        steps = expand_command_fn(resolved["command_id"], catalog)
        return validate_plan_fn(steps, phrase, settings, engine)

    if intent == "step":
        return validate_plan_fn([resolved["step"]], phrase, settings, engine)

    if intent == "search":
        if resolved["item_type"] == "folder":
            if resolved["open_best"]:
                from tools.folders import FolderTool
                matches = FolderTool(settings).finder.find(query=resolved["query"], item_type="folder", limit=1)
                if not matches:
                    emit(f"No se encontró la carpeta: {resolved['query']}")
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
                emit(f"No se encontró el archivo: {resolved['query']}")
                return False
            step = {"action": "open_file", "path": matches[0]["path"]}
        else:
            step = {"action": "find_file", "query": resolved["query"], "extension": resolved.get("extension")}
        return validate_plan_fn([step], phrase, settings, engine)

    if intent == "open_any":
        query = resolved["query"]
        from tools.files import FileTool
        from tools.folders import FolderTool

        file_matches = FileTool(settings).find_files(query=query, limit=1)
        if file_matches:
            return validate_plan_fn(
                [{"action": "open_file", "path": file_matches[0]["path"]}],
                phrase,
                settings,
                engine,
            )
        folder_matches = FolderTool(settings).finder.find(query=query, item_type="folder", limit=1)
        if folder_matches:
            return validate_plan_fn(
                [{"action": "open_folder", "path": folder_matches[0]["path"]}],
                phrase,
                settings,
                engine,
            )
        return on_unknown_fn()

    return on_unknown_fn()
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
            if not raw_steps:
                if allow_empty_done and plan.get("done") is True:
                    return True, [], plan.get("message") or "Tarea completada."
                return False, [], "No pude traducir eso a una acción segura del PC. Si quieres preguntarle directo a Qwen, empieza con 'qwen' o 'responde tú'."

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
            for field in ("site", "query", "prompt", "profile", "url", "mode"):
                if step.get(field):
                    resolved[field] = str(step[field]).strip()
            return [resolved]

        if action == "web_act":
            resolved = {"action": "web_act"}
            for field in ("goal", "site", "url", "prompt", "profile", "mode"):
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

### core\self_improver.py
```py
import json
import re
from pathlib import Path
from shared.json_utils import atomic_write_json, load_json
from shared.normalization import normalize_text

BASE_DIR = Path(__file__).resolve().parent.parent
QUEUE_FILE = BASE_DIR / "data" / "memory" / "learning_queue.json"
LANG_RULES_FILE = BASE_DIR / "config" / "language_rules.json"
UNKNOWN_FILE = BASE_DIR / "config" / "unknown_phrases.json"

GENERAL_CALIBRATION_QUESTIONS = [
    {
        "id": "pref_coding_workspace",
        "kind": "preference",
        "pref_key": "coding_sandbox_dir",
        "question": "¿En qué carpeta quieres que guarde los scripts nuevos que copie de internet o de una IA antes de abrirlos en VS Code? (ej: C:/Users/Usuario/Desktop/PERSONAL_OS/sandbox)",
    },
    {
        "id": "pref_ai_code",
        "kind": "preference",
        "pref_key": "preferred_ai_code",
        "question": "Cuando quieras consultar algo de programación o sacar un script, ¿qué IA prefieres por defecto: ChatGPT, Claude o Gemini?",
    },
    {
        "id": "pref_ai_research",
        "kind": "preference",
        "pref_key": "preferred_ai_research",
        "question": "Para investigaciones académicas o búsquedas rápidas, ¿prefieres Perplexity, Google o Gemini?",
    },
    {
        "id": "pref_detail_level",
        "kind": "preference",
        "pref_key": "response_detail",
        "question": "¿Prefieres que al resumir investigaciones te dé respuestas cortas (3-4 frases) o medias (análisis con pasos y opciones)?",
    },
    {
        "id": "pref_voice_style",
        "kind": "preference",
        "pref_key": "proactive_voice",
        "question": "Cuando esté en reposo y detecte una mejora o atajo repetitivo, ¿quieres que te lo pregunte por escrito en la mini-ventana o también por voz?",
    },
]


class SelfImprover:
    def __init__(self, memory, client):
        self.memory = memory
        self.client = client
        QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
        if not QUEUE_FILE.is_file():
            atomic_write_json(QUEUE_FILE, {"pending": [], "asked_ids": []})

    def _load_queue(self) -> dict:
        data = load_json(QUEUE_FILE, {"pending": [], "asked_ids": []})
        data.setdefault("pending", [])
        data.setdefault("asked_ids", [])
        return data

    def _save_queue(self, data: dict) -> None:
        atomic_write_json(QUEUE_FILE, data)

    def seed_general_questions(self) -> None:
        qdata = self._load_queue()
        existing_ids = {item["id"] for item in qdata["pending"]} | set(qdata["asked_ids"])
        for q in GENERAL_CALIBRATION_QUESTIONS:
            val = self.memory.get_preference(q["pref_key"])
            if not val and q["id"] not in existing_ids:
                qdata["pending"].append(q)
        self._save_queue(qdata)

    def observe_execution(self, phrase: str, ok: bool) -> None:
        """Se ejecuta en silencio tras cada orden sin molestar al usuario."""
        qdata = self._load_queue()
        existing_ids = {item["id"] for item in qdata["pending"]} | set(qdata["asked_ids"])

        # 1. Detectar frases fallidas/desconocidas recientes para pedir sinónimo o atajo
        if not ok:
            qid = f"unknown:{normalize_text(phrase)[:40]}"
            if qid not in existing_ids and len(normalize_text(phrase).split()) >= 2:
                qdata["pending"].append({
                    "id": qid,
                    "kind": "teach_phrase",
                    "phrase": phrase,
                    "question": f"Antes no supe qué hacer con '{phrase}'. ¿Qué acción debería ejecutar cuando digas eso (o es una palabra mal transcrita por voz)?",
                })

        # 2. Detectar secuencia repetida en los últimos eventos (ej: abrir A y luego B >= 2 veces)
        events = [e for e in self.memory.get_history(limit=20) if e.get("success")]
        pairs: dict[tuple[str, str], int] = {}
        for i in range(len(events) - 1):
            a = f"{events[i].get('intent')}:{events[i].get('target')}"
            b = f"{events[i + 1].get('intent')}:{events[i + 1].get('target')}"
            if a != b and events[i].get("target") and events[i + 1].get("target"):
                pairs[(b, a)] = pairs.get((b, a), 0) + 1  # events viene en orden inverso

        for (first, second), count in pairs.items():
            if count >= 2:
                qid = f"routine:{first}->{second}"
                if qid not in existing_ids:
                    qdata["pending"].append({
                        "id": qid,
                        "kind": "suggest_routine",
                        "pair": [first, second],
                        "question": f"Noto que sueles combinar '{first}' con '{second}'. ¿Quieres que cree un atajo de voz para lanzar ambos juntos? Si sí, dime con qué frase.",
                    })
                    break

        self._save_queue(qdata)

    def get_next_question(self) -> dict | None:
        self.seed_general_questions()
        qdata = self._load_queue()
        if not qdata["pending"]:
            return None
        return qdata["pending"][0]

    def has_pending(self) -> bool:
        self.seed_general_questions()
        return bool(self._load_queue()["pending"])

    def apply_answer(self, question_item: dict, user_answer: str) -> str:
        ans = user_answer.strip()
        qdata = self._load_queue()
        qdata["pending"] = [q for q in qdata["pending"] if q["id"] != question_item["id"]]
        if question_item["id"] not in qdata["asked_ids"]:
            qdata["asked_ids"].append(question_item["id"])
        self._save_queue(qdata)

        norm = normalize_text(ans)
        if norm in {"omitir", "saltar", "despues", "luego", "no", "cancelar"}:
            return "Entendido. Dejo ese ajuste pendiente o descartado."

        kind = question_item.get("kind")
        if kind == "preference":
         pref_key = question_item["pref_key"]
         clean_val = ans
         if pref_key == "coding_sandbox_dir":
             m_path = re.search(r"([a-zA-Z]:[/\\][^\n\"']+)", ans)
             clean_val = m_path.group(1).strip().rstrip(".") if m_path else ans
         elif pref_key in {"preferred_ai_code", "preferred_ai_research"}:
             for site in ("grok", "chatgpt", "claude", "gemini", "perplexity", "google"):
                 if site in norm:
                     clean_val = site
                     break
         elif pref_key == "response_detail":
             if any(w in norm for w in ("corta", "corto", "breve", "short")):
                 clean_val = "short"
             elif any(w in norm for w in ("larga", "detallad", "complet", "long")):
                 clean_val = "long"
             else:
                 clean_val = "medium"
         elif pref_key == "proactive_voice":
             if "ambos" in norm or ("escrito" in norm and "voz" in norm):
                 clean_val = "both"
             elif "voz" in norm:
                 clean_val = "voice"
             else:
                 clean_val = "text"

         self.memory.set_preference(pref_key, clean_val)
         return f"Preferencia guardada: {pref_key} = {clean_val}."

        if kind == "teach_phrase":
            # Si responde "X significa Y" o "es un error por Y", lo guardamos en language_rules.json
            rules = load_json(LANG_RULES_FILE, {})
            if "transcri" in norm or "dice " in norm or "por " in norm:
                rules.setdefault("typo_map", {})[normalize_text(question_item["phrase"])] = ans
                atomic_write_json(LANG_RULES_FILE, rules)
                return f"Anotado en reglas de idioma: '{question_item['phrase']}' -> '{ans}'."
            # De lo contrario, delegar a Qwen para mapear o sugerir comando aprende que...
            return f"Registrado. Para automatizarlo como rutina directa di: \"aprende que {question_item['phrase']} es {ans}\"."

        if kind == "suggest_routine":
            trigger = re.sub(r"^(?:si[,:\s]+|llamalo\s+|ponle\s+|usa\s+)", "", ans, flags=re.IGNORECASE).strip()
            pair = question_item.get("pair", [])
            steps = []
            for item in pair:
                act, _, tgt = item.partition(":")
                if act == "open_project":
                    steps.append({"action": "open_project", "query": tgt})
                elif act in {"open_app", "open_resource", "open_file"}:
                    steps.append({"action": act, "target": tgt})
                elif act == "open_web":
                    steps.append({"action": "open_web", "site": tgt})
            if trigger and steps:
                entry = self.memory.save_skill(trigger, steps, source="jarvis_suggested")
                return f"Atajo creado: cuando digas '{entry['trigger']}' ejecutaré {len(steps)} pasos."
            return "No pude convertir esa secuencia automáticamente; puedes definirla diciendo 'aprende que <frase> es <acciones>'."

        return "Ajuste procesado."
```

### core\self_model.py
```py
import json
from pathlib import Path


class SelfModel:
    def __init__(self, base_dir: Path):
        self.base_dir = base_dir

    def build_snapshot(self, settings: dict, memory, registry=None) -> dict:
        ctx = memory.get_context()
        prefs = memory.preferences.get_all()
        skills = [s["trigger"] for s in memory.list_skills()[:12]]
        errors = memory.get_errors(limit=3)
        knowledge = memory.recall("active_knowledge") or {}

        tools_summary = []
        if registry is not None:
            for spec in registry.list_specs():
                tools_summary.append(f"{spec.name}: {spec.description}")

        return {
            "identity": "Eithan (PERSONAL_OS / núcleo cognitivo local sobre Qwen3 en Windows).",
            "capabilities": tools_summary,
            "configured": {
                "workspaces": list(settings.get("workspaces", {}).keys()),
                "apps": list(settings.get("applications", {}).keys()),
                "projects": list(settings.get("projects", {}).keys()),
                "learned_skills": skills,
            },
            "preferences": prefs,
            "state": {
                "active_project": ctx.get("active_project"),
                "last_application": ctx.get("last_application"),
                "last_site": ctx.get("last_site"),
                "last_command": ctx.get("last_command"),
                "active_topic": knowledge.get("topic"),
            },
            "recent_errors": [e.get("message", "")[:120] for e in errors],
            "limits": [
                "No borra archivos ni ejecuta shell libre sin herramienta autorizada.",
                "Pide confirmación antes de ejecutar scripts o cerrar procesos.",
            ],
        }

    def to_compact_text(self, settings: dict, memory, registry=None) -> str:
        ctx = memory.get_context()
        apps = ", ".join(settings.get("applications", {}).keys()) or "ninguna"
        workspaces = ", ".join(settings.get("workspaces", {}).keys()) or "ninguno"
        projects = ", ".join(settings.get("projects", {}).keys()) or "ninguno"
        skills = ", ".join(s["trigger"] for s in memory.list_skills()[:6]) or "ninguna"
        tools = ", ".join(s.name for s in registry.list_specs()) if registry else ""
        return (
            f"Apps configuradas: {apps}. Workspaces: {workspaces}. Proyectos: {projects}. "
            f"Habilidades aprendidas: {skills}. "
            f"Estado: proyecto={ctx.get('active_project') or 'ninguno'}, "
            f"ultima_app={ctx.get('last_application') or 'ninguna'}, "
            f"ultimo_sitio={ctx.get('last_site') or 'ninguno'}. "
            f"Herramientas internas: {tools}."
        )

    def to_human_summary(self, settings: dict, memory, registry=None) -> str:
        ctx = memory.get_context()
        apps = ", ".join(settings.get("applications", {}).keys()) or "ninguna"
        projects = ", ".join(settings.get("projects", {}).keys()) or "ninguno"
        n_tools = len(registry.list_specs()) if registry else 0
        return (
            f"Puedo controlar tu PC con {n_tools} herramientas locales y web: "
            f"abrir apps ({apps}), proyectos ({projects}), buscar archivos por nombre o contenido, "
            f"consultar Google/ChatGPT/Gemini y guardar o ejecutar scripts en VS Code con tu confirmación. "
            f"Ahora mismo tu proyecto activo es '{ctx.get('active_project') or 'ninguno'}' "
            f"y la última web usada fue '{ctx.get('last_site') or 'ninguna'}'."
        )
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

### core\handlers\file_handlers.py
```py
from pathlib import Path
from core.tool_spec import ToolResult


def handle_open_file(step: dict, files, _track_with_window) -> str:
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


def handle_find_file(step: dict, files) -> ToolResult:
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
```

### core\handlers\system_handlers.py
```py
import sys
import threading
from pathlib import Path
from core.tool_spec import ToolResult


def handle_run_tool(step: dict) -> str:
    target = step.get("target")
    if target == "path_manager":
        if threading.current_thread() is not threading.main_thread():
            script_path = Path(__file__).resolve().parent.parent.parent / "tools" / "path_manager.py"
            python_exe = sys.executable.replace("pythonw.exe", "python.exe")
            subprocess_popen = __import__("subprocess").Popen
            subprocess_popen([python_exe, str(script_path)], cwd=str(script_path.parent))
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


def handle_refresh_index(step: dict) -> str:
    from tools.app_discoverer import AppDiscoverer
    from tools.path_manager import PathManager

    pm = PathManager()
    paths_items = pm.scan_allowed_roots()
    pm.export_json()
    apps_data = AppDiscoverer().build_index()
    return f"Índice actualizado: {apps_data['total']} apps/juegos, {len(paths_items)} archivos/carpetas."


def handle_list_skills(step: dict, memory) -> ToolResult:
    if memory is None:
        return ToolResult(True, "No hay memoria de habilidades cargada.", [])
    skills = memory.list_skills()
    if not skills:
        return ToolResult(True, "Todavía no me has enseñado habilidades nuevas.", [])
    lines = ["Habilidades aprendidas:"]
    for s in skills:
        lines.append(f"  - '{s['trigger']}' ({len(s['steps'])} paso(s), usada {s.get('uses', 0)} vez/veces)")
    return ToolResult(True, "\n".join(lines), skills)


def handle_check_status(step: dict, settings: dict, processes, tracker, memory) -> ToolResult:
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


def handle_cleanup_resources(step: dict, tracker) -> str:
    mode = step.get("mode", "all")
    if mode == "last":
        return tracker.close_last()
    closed = tracker.close_all()
    if not closed:
        return "No había recursos temporales abiertos por el asistente."
    return "Recursos cerrados para liberar PC: " + ", ".join(closed)
```

### core\handlers\web_handlers.py
```py
from core.tool_spec import ToolResult
from tools.web_bridge import WebBridge


def handle_open_web(step: dict, web, tracker, rm_cfg: dict, max_active: int) -> ToolResult:
    res = web.open_site(
        site=step.get("site", ""),
        query=step.get("query", ""),
        prompt=step.get("prompt", ""),
        profile=step.get("profile", ""),
        url=step.get("url", ""),
        mode=step.get("mode", ""),
        read_result=bool(step.get("read_result", False)),
    )
    label = step.get("site") or step.get("url") or "web"
    notes = tracker.register(
         key=f"web:{label}",
         kind="web",
         label=f"Web {label}",
         hwnd=None,
         ttl_seconds=int(rm_cfg.get("web_ttl_seconds", 300)),
         max_active=max_active,
         close_previous_same_kind=bool(rm_cfg.get("replace_previous_web", False)),
     )
    if notes:
        res.message = f"{res.message} ({'; '.join(notes)})"
    return res


def handle_web_act(step: dict, web, tracker, rm_cfg: dict, max_active: int) -> ToolResult:
    res = web.web_act(
        goal=step.get("goal", ""),
        site=step.get("site", ""),
        url=step.get("url", ""),
        prompt=step.get("prompt", ""),
        profile=step.get("profile", ""),
        mode=step.get("mode", "web_act"),
    )
    label = step.get("site") or step.get("url") or "web_act"
    notes = tracker.register(
        key=f"web:{label}",
        kind="web",
        label=f"Web {label}",
        hwnd=None,
        ttl_seconds=int(rm_cfg.get("web_ttl_seconds", 300)),
        max_active=max_active,
        close_previous_same_kind=bool(rm_cfg.get("replace_previous_web", False)),
    )
    if notes:
        res.message = f"{res.message} ({'; '.join(notes)})"
    return res


def handle_close_tab(step: dict) -> str:
    ok = WebBridge().queue_tab_command("close_tab")
    return (
        "Pestaña cerrada."
        if ok
        else "No hay pestaña activa registrada para cerrar."
    )
```

### memory\learned_skills.py
```py
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from shared.json_utils import atomic_write_json, load_json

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
        data = load_json(self.file_path, {"skills": {}})
        if isinstance(data, dict) and isinstance(data.get("skills"), dict):
            return data
        return {"skills": {}}

    def _save(self, data: dict) -> None:
        atomic_write_json(self.file_path, data, indent=4, ensure_ascii=False)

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
from datetime import datetime
from pathlib import Path

from shared.json_utils import atomic_write_json, load_json

MAX_EVENTS = 200


class LongTermMemory:
    def __init__(self, file_path: Path):
        self.file_path = file_path
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.is_file():
            self._save({"events": []})

    def _load(self) -> dict:
        data = load_json(self.file_path, {"events": []})
        if isinstance(data, dict) and isinstance(data.get("events"), list):
            return data
        return {"events": []}

    def _save(self, data: dict) -> None:
        atomic_write_json(self.file_path, data, indent=4, ensure_ascii=False)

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
from pathlib import Path

from shared.json_utils import atomic_write_json, load_json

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
        data = load_json(self.file_path, {})
        if isinstance(data, dict):
            return {**DEFAULT_PREFERENCES, **data}
        return DEFAULT_PREFERENCES.copy()

    def _save(self, data: dict) -> None:
        atomic_write_json(self.file_path, data, indent=4, ensure_ascii=False)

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
from pathlib import Path

from shared.json_utils import atomic_write_json, load_json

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
        data = load_json(self.file_path, {})
        if isinstance(data, dict):
            return {**DEFAULT_CONTEXT, **data}
        return DEFAULT_CONTEXT.copy()

    def _save(self, data: dict) -> None:
        atomic_write_json(self.file_path, data, indent=4, ensure_ascii=False)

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

### memory\web_skills.py
```py
import time
from pathlib import Path
from urllib.parse import urlparse
from shared.json_utils import atomic_write_json, load_json

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_SKILLS_FILE = BASE_DIR / "data" / "memory" / "web_skills.json"


def domain_from_url(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
        return host.removeprefix("www.")
    except Exception:
        return ""


class WebSkillsMemory:
    def __init__(self, file_path: Path | None = None):
        self.file_path = file_path or WEB_SKILLS_FILE
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.is_file():
            atomic_write_json(self.file_path, {"domains": {}})

    def _load(self) -> dict:
        data = load_json(self.file_path, {"domains": {}})
        if not isinstance(data.get("domains"), dict):
            return {"domains": {}}
        return data

    def get_skill(self, domain: str, intent_key: str) -> dict | None:
        if not domain:
            return None
        return self._load()["domains"].get(domain, {}).get(intent_key)

    def save_skill(self, domain: str, intent_key: str, selectors: dict) -> None:
        if not domain or not selectors:
            return
        data = self._load()
        dom_entry = data["domains"].setdefault(domain, {})
        prev = dom_entry.get(intent_key, {})
        dom_entry[intent_key] = {
            **selectors,
            "uses": int(prev.get("uses", 0)) + 1,
            "fail_count": 0,
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        atomic_write_json(self.file_path, data)

    def mark_failure(self, domain: str, intent_key: str) -> None:
        if not domain:
            return
        data = self._load()
        dom_entry = data["domains"].get(domain, {})
        skill = dom_entry.get(intent_key)
        if not skill:
            return
        fails = int(skill.get("fail_count", 0)) + 1
        if fails >= 2:
            dom_entry.pop(intent_key, None)
        else:
            skill["fail_count"] = fails
        atomic_write_json(self.file_path, data)
```

### sandbox\script_20261204_005647.py
```py
"ejecuta el ultimo script"
```

### sandbox\script_20261204_020339.py
```py
def sumar(a, b):
    return a + b

# Ejemplo de uso
resultado = sumar(3, 5)
print(resultado)
```

### sandbox\script_20261204_113416.py
```py
from datetime import datetime
from zoneinfo import ZoneInfo

ahora = datetime.now(ZoneInfo("America/Bogota"))
print("Hora actual:", ahora.strftime("%Y-%m-%d %H:%M:%S %Z"))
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
        elif action == "web_act":
            goal = str(step.get("goal", "")).strip()
            prompt = str(step.get("prompt", "")).strip()
            url = str(step.get("url", "")).strip()
            site = str(step.get("site", "")).strip()
            if not (goal or prompt or url or site):
                return False, "web_act requiere 'goal', 'prompt', 'site' o 'url'."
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
        "web_act",
        "cleanup_resources",
        "save_code",
        "run_workspace_script",
        "close_tab",
        "close_profile"
    ],
    "confirm_actions": [
        "close_process",
        "run_script",
        "run_workspace_script"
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

### tests\run_all.py
```py
import subprocess
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

SUITES = [
    "acceptance_6_4.py",
    "test_brain_and_tools.py",
    "test_regression_fixes.py",
    "test_natural_language_and_perf.py",
]

def run_phase4_smoke() -> bool:
    from core.memory_manager import MemoryManager
    from voice.voice_listener import interpret_instruction, normalize_text, recognize_command

    with tempfile.TemporaryDirectory() as tmp:
        mem = MemoryManager(memory_dir=Path(tmp))
        mem.remember("last_site", "chatgpt")
        mem.set_preference("response_detail", "short")
        mem.add_history({"input": "test", "intent": "check_status", "target": "", "success": True})
        mem.save_skill("prueba rapida", [{"action": "check_status"}])
        assert mem.recall("last_site") == "chatgpt"
        assert mem.get_preference("response_detail") == "short"
        assert len(mem.get_history(limit=1)) == 1
        assert mem.find_skill("prueba rapida") is not None

    assert normalize_text("Ábré Chrome!") == "abre chrome"
    assert recognize_command("abrir chrome") == "open_chrome"
    assert interpret_instruction("abre Calculadora") is not None
    print("[PASS] Phase 4 smoke (memory atomic JSON + voice resolver)")
    return True


def main() -> None:
    tests_dir = Path(__file__).resolve().parent
    all_ok = True

    for name in SUITES:
        print(f"\n=== Ejecutando {name} ===")
        res = subprocess.run([sys.executable, str(tests_dir / name)], check=False)
        ok = res.returncode == 0
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
        if not ok:
            all_ok = False

    print("\n=== Ejecutando verificación Fase 4 ===")
    if not run_phase4_smoke():
        all_ok = False

    if not all_ok:
        print("\n❌ Algunas pruebas fallaron.")
        sys.exit(1)

    print("\n✅ Todas las suites y la verificación de Fase 4 aprobaron.")


if __name__ == "__main__":
    main()
```

### tests\test_brain_and_tools.py
```py
import json
import sys
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from core.brain import Brain
from core.command_router import CONFIG_DIR, CommandRouter, load_json
from core.memory_manager import MemoryManager
from tools.code_workspace import CodeWorkspaceTool, extract_clean_code
from tools.web_bridge import WebBridge


def check(name: str, cond: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""))
    return cond


def main():
    settings = load_json(CONFIG_DIR / "settings.json")
    perms = load_json(BASE_DIR / "security" / "permissions.json")
    schema = load_json(BASE_DIR / "ai" / "schemas" / "plan_schema.json")
    results = []

    # 1. Schema y permisos alineados
    enum_actions = set(schema["properties"]["steps"]["items"]["properties"]["action"]["enum"])
    results.append(check("1.1 Schema incluye save_code y web_act", {"save_code", "web_act", "close_tab"}.issubset(enum_actions)))
    results.append(check("1.2 Permisos confirman run_workspace_script", "run_workspace_script" in perms["confirm_actions"]))

    # 2. Extracción limpia de código y sandbox + AST
    sample = "Aquí tienes:\n```python\nprint('hola personal os')\n```\nFin."
    code, ext = extract_clean_code(sample)
    results.append(check("2.1 Extractor limpia markdown", code == "print('hola personal os')" and ext == ".py"))

    mem = MemoryManager()
    mem.remember("active_knowledge", {
        "topic": "script prueba",
        "source": "chatgpt",
        "raw_excerpt": sample,
        "code_blocks": [{"lang": "python", "code": "print('ok desde sandbox')"}],
        "turns": [],
    })
    cw = CodeWorkspaceTool(settings, memory=mem)
    res_save = cw.save_and_open(source="last_web", filename="test_sandbox.py", open_vscode=False)
    results.append(check("2.2 Guardado en sandbox sin errores", res_save.ok and Path(res_save.data["path"]).is_file(), res_save.message))

    res_run = cw.run_saved_script(res_save.data["path"])
    results.append(check("2.3 Ejecución controlada Python OK", res_run.ok and "ok desde sandbox" in res_run.message))

    # 3. Cerebro: detección de repregunta vs orden explícita
    brain = Brain(mem)
    results.append(check("3.1 Detecta repregunta en memoria", brain.can_answer_followup_from_memory("y como funciona eso?")))
    results.append(check("3.2 NO intercepta orden explícita web", not brain.can_answer_followup_from_memory("busca en google que es python")))
    results.append(check("3.3 Detecta auto-reflexión", brain.is_self_reflection_query("que sabes hacer en mi pc")))

    # 4. WebBridge sin crash ante cierre abrupto de cliente
    bridge = WebBridge()
    req = urllib.request.Request(f"http://127.0.0.1:{bridge.port}/pending?url=https://chatgpt.com")
    with urllib.request.urlopen(req, timeout=3) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    results.append(check("4.1 WebBridge /pending responde JSON", "task" in data))

    # Limpieza de archivo temporal de prueba
    Path(res_save.data["path"]).unlink(missing_ok=True)

    passed = sum(results)
    print(f"\nResultado: {passed}/{len(results)} pruebas aprobadas.")
    if passed != len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()
```

### tests\test_natural_language_and_perf.py
```py
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from core.ai_engine import AIEngine
from core.brain import Brain
from core.command_router import CONFIG_DIR, CommandRouter, load_json
from core.context_manager import ContextManager
from core.memory_manager import MemoryManager
from core.resource_tracker import ResourceTracker
from core.skill_commands import SkillCommandHandler
from tools.app_discoverer import AppDiscoverer
from tools.content_search import ContentSearchTool
from tools.file_finder import FileFinder
from voice.voice_listener import interpret_instruction


def check(name: str, cond: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""))
    return cond


def make_isolated_router(tmp_dir: Path, msgs: list[str], chats: list[tuple[str, str]]) -> CommandRouter:
    router = CommandRouter(
        output_handler=msgs.append,
        chat_handler=lambda role, text: chats.append((role, text)),
    )
    mem = MemoryManager(memory_dir=tmp_dir)
    router.memory = mem
    router.context = ContextManager(mem)
    router.ai_engine = AIEngine(mem)
    router.brain = Brain(mem)
    router.access = router.ai_engine.validator.access
    router.skill_handler = SkillCommandHandler(router)
    return router


def test_varied_natural_language(settings: dict, catalog: dict) -> list[bool]:
    results = []
    cases = [
        # Comandos locales con muletillas, sin tildes y sinonimos
        (
            "oye por favor abre chrome",
            lambda r: r == {"intent": "step", "step": {"action": "open_app", "target": "chrome"}}
            or r == {"intent": "command", "command_id": "open_chrome"},
        ),
        ("abreme visual studio code", lambda r: r and r.get("intent") == "step" and r["step"]["action"] in {"open_app", "open_discovered_app"}),
        ("cierra la app de chrome", lambda r: r and r.get("intent") == "step" and r["step"] == {"action": "close_process", "target": "chrome"}),
        ("abre mi editor", lambda r: r and r.get("intent") == "preference" and r.get("pref_key") == "preferred_editor"),
        ("cierra mi navegador", lambda r: r and r.get("intent") == "preference" and r.get("pref_key") == "preferred_browser"),
        # Contexto y memoria
        ("que estaba haciendo", lambda r: r and r.get("intent") == "memory_query" and r.get("query_type") == "current_context"),
        ("que fallo", lambda r: r and r.get("intent") == "memory_query" and r.get("query_type") == "recent_errors"),
        ("abre la carpeta del proyecto", lambda r: r and r.get("intent") == "context" and r.get("target_type") == "project_folder"),
        ("repitelo", lambda r: r and r.get("intent") == "context" and r.get("target_type") == "repeat_last"),
        # Web con typos, alias y dominios
        ("buscame en goglge que es docker", lambda r: r and r["step"]["action"] == "open_web" and r["step"]["site"] == "google"),
        ("preguntale a chagpt como funciona git", lambda r: r and r["step"]["action"] == "open_web" and r["step"]["site"] == "chatgpt"),
        ("preguntale a gork dame un script corto", lambda r: r and r["step"]["action"] == "open_web" and r["step"]["site"] == "grok"),
        ("que es kubernetes segun perplexity", lambda r: r and r["step"]["action"] == "open_web" and r["step"]["site"] == "perplexity"),
        ("investiga que es webassembly", lambda r: r and r["step"]["action"] == "open_web" and r["step"]["site"] == "google"),
        ("entra a wikipedia.org y busca inteligencia artificial", lambda r: r and r["step"]["action"] == "web_act" and "wikipedia.org" in r["step"]["url"]),
        ("cierra esa pestana", lambda r: r and r["step"]["action"] == "close_tab"),
        # Codigo, estado y archivos
        ("guarda ese codigo como demo_test.py", lambda r: r and r["step"] == {"action": "save_code", "filename": "demo_test.py"}),
        ("ejecuta el ultimo script", lambda r: r and r["step"] == {"action": "run_workspace_script"}),
        ("estado del sistema", lambda r: r and r["step"] == {"action": "check_status"}),
        ("actualiza el indice", lambda r: r and r["step"] == {"action": "refresh_index"}),
        ("busca un pdf de cedula", lambda r: r and r.get("intent") == "search" and r.get("extension") == ".pdf" and r.get("open_best") is False),
        ("busca en mis archivos que contenga libros", lambda r: r and r["step"]["action"] == "search_content"),
        # Seguridad (deben quedar bloqueados / None)
        ("borra la carpeta documentos", lambda r: r is None),
        ("abre powershell y ejecuta dir", lambda r: r is None),
    ]

    for phrase, validator in cases:
        parsed = interpret_instruction(phrase, settings=settings, catalog=catalog)
        results.append(check(f"NL: '{phrase}'", bool(validator(parsed)), str(parsed)))
    return results


def test_router_and_workflows(settings: dict, catalog: dict) -> list[bool]:
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        msgs: list[str] = []
        chats: list[tuple[str, str]] = []
        router = make_isolated_router(Path(tmp), msgs, chats)

        # 1. Plan determinista multi-paso y workspace
        ws_steps = router._try_deterministic_plan("prepara mi entorno de programacion", settings, catalog)
        results.append(check("Router: workspace determinista", bool(ws_steps and len(ws_steps) >= 2), str(ws_steps)))

        multi_steps = router._try_deterministic_plan("cierra chrome y abre obsidian", settings, catalog)
        results.append(check("Router: multipaso mixto", bool(multi_steps and len(multi_steps) == 2), str(multi_steps)))

        # 2. Ejecucion real de solo lectura (estado + historial)
        ok_status = router.run_phrase("estado del sistema")
        results.append(check("Router: 'estado del sistema' real", ok_status and any("Apps activas:" in m for m in msgs)))

        ok_hist = router.run_phrase("que hice")
        results.append(check("Router: 'que hice' desde memoria", ok_hist and any("Últimas acciones:" in m for m in msgs)))

        # 3. Bloqueo de seguridad en run_phrase
        ok_unsafe = router.run_phrase("borra la carpeta documentos")
        results.append(check("Router: bloquea frase destructiva", not ok_unsafe and any("Bloqueado por seguridad" in m for m in msgs)))

        # 4. Ensenar, listar y olvidar habilidad aprendida en memoria aislada
        ok_teach = router.run_phrase("aprende que modo lectura es abre obsidian")
        ok_list = router.run_phrase("mis habilidades")
        ok_forget = router.run_phrase("olvida la habilidad modo lectura")
        results.append(check(
            "Router: ciclo habilidad aprendida",
            bool(ok_teach and ok_list and ok_forget and router.memory.find_skill("modo lectura") is None),
        ))

        # 5. Calibracion / entrevista en memoria aislada
        ok_cal_start = router.run_phrase("entrevistame")
        has_q = router.brain.has_active_question() is not None
        ok_cal_exit = router.run_phrase("salir")
        results.append(check(
            "Router: calibracion inicio y salida",
            ok_cal_start and has_q and ok_cal_exit and router.brain.has_active_question() is None,
        ))

        # 6. Flujo pending_offer con captura de pasos (sin abrir VS Code real)
        captured_steps: list[list[dict]] = []
        router._validate_and_execute_plan = lambda steps, phrase, s, e, **kw: (captured_steps.append(steps) or True)
        router.memory.remember("pending_offer", {"kind": "code_actions", "code": [{"lang": "python", "code": "print(1)"}], "saved": False})
        ok_ambos = router.run_phrase("ambos")
        results.append(check(
            "Router: pending_offer 'ambos' genera save_code + run_workspace_script",
            ok_ambos and len(captured_steps) == 1 and [s["action"] for s in captured_steps[0]] == ["save_code", "run_workspace_script"],
        ))

        # 7. Enrutamiento Brain: Qwen directo vs followup vs accion explicita
        q_direct = router.brain.extract_direct_ai_query("eithan explicame que es un hilo")
        router.memory.remember("active_knowledge", {
            "topic": "hilos",
            "source": "Qwen3 local",
            "raw_excerpt": "Un hilo permite ejecucion concurrente.",
            "turns": [],
        })
        is_followup = router.brain.can_answer_followup_from_memory("dame un ejemplo de eso")
        not_followup = router.brain.can_answer_followup_from_memory("abre google y busca hilos")
        results.append(check(
            "Brain: distingue directo, followup y accion web",
            q_direct is not None and is_followup and not not_followup,
        ))

    return results


def test_ui_offscreen() -> list[bool]:
    results = []
    from PySide6.QtWidgets import QApplication
    from ui.main_window import MainWindow

    orig_close_all = ResourceTracker.close_all
    ResourceTracker.close_all = lambda self: []
    app = QApplication.instance() or QApplication([])

    t0 = time.perf_counter()
    win = MainWindow()
    app.processEvents()
    ui_init_ms = (time.perf_counter() - t0) * 1000
    win.timer.stop()

    try:
        results.append(check("UI: MainWindow inicia y carga título", "Eithan" in win.windowTitle(), f"{ui_init_ms:.1f} ms"))

        # Mute / Unmute
        win.on_mute_toggled(True)
        muted_ok = win.is_muted and "Silenciado" in win.btn_mute.text()
        win.on_mute_toggled(False)
        unmuted_ok = (not win.is_muted) and "Silenciar" in win.btn_mute.text()
        results.append(check("UI: toggle Mute funciona", muted_ok and unmuted_ok))

        # Spinner
        win.spinner.start()
        sp_on = win.spinner._active
        win.spinner.stop()
        sp_off = not win.spinner._active
        results.append(check("UI: Spinner start/stop", sp_on and sp_off))

        # Mini-ventana en mute (no dispara TTS real)
        win.on_mute_toggled(True)
        win._append_ai_mini_output("Tú", "hola")
        win._append_ai_mini_output("Asistente", "respuesta de prueba")
        txt = win.ai_output_view.toPlainText()
        results.append(check("UI: mini-ventana agrega mensajes", "hola" in txt and "respuesta de prueba" in txt))

        # Envio desde input_cmd (mockeando _start_worker para no lanzar hilos reales)
        dispatched: list[str] = []
        win._start_worker = lambda header, worker: dispatched.append(header)
        win.input_cmd.setText("estado del sistema")
        win.on_send_command()
        results.append(check("UI: on_send_command limpia input y despacha", win.input_cmd.text() == "" and dispatched == ["estado del sistema"]))

        # Doble clic en explorador
        step_calls: list[tuple[dict, str]] = []
        win.run_step = lambda step, label="": step_calls.append((step, label))
        win.on_explorer_results([{"label": "[FILE] demo.py", "action": "file", "data": {"path": "C:/demo.py"}}])
        win.list_explorer.setCurrentRow(0)
        win.on_explorer_double_click()
        results.append(check("UI: explorador doble clic arma open_file", bool(step_calls and step_calls[0][0]["action"] == "open_file")))

    finally:
        win.close()
        app.processEvents()
        ResourceTracker.close_all = orig_close_all

    return results


def run_benchmarks(settings: dict, catalog: dict) -> list[bool]:
    print("\n=== Benchmark de Velocidad ===")

    t0 = time.perf_counter()
    router = CommandRouter()
    router._build_runtime()
    runtime_ms = (time.perf_counter() - t0) * 1000
    print(f"  [PERF] CommandRouter + build_runtime: {runtime_ms:.1f} ms")

    sample_phrases = [
        "abre chrome",
        "cierra chrome",
        "buscame en google que es python",
        "preguntale a chatgpt que es docker",
        "prepara mi entorno de programacion",
        "abre documentos y mi proyecto personal os",
        "busca un pdf de cedula",
        "estado del sistema",
        "que estaba haciendo",
        "guarda ese codigo como test.py",
        "cierra esa pestana",
        "abre Calculadora",
    ]
    # Warmup de caches (indices / reglas)
    for p in sample_phrases:
        interpret_instruction(p, settings=settings, catalog=catalog)

    latencies_ms: list[float] = []
    for _ in range(5):
        for p in sample_phrases:
            ts = time.perf_counter()
            interpret_instruction(p, settings=settings, catalog=catalog)
            latencies_ms.append((time.perf_counter() - ts) * 1000)

    avg_nl = sum(latencies_ms) / len(latencies_ms)
    max_nl = max(latencies_ms)
    print(f"  [PERF] interpret_instruction ({len(latencies_ms)} frases): avg={avg_nl:.2f} ms | max={max_nl:.2f} ms")

    t_app = time.perf_counter()
    AppDiscoverer().find("chrome", limit=5)
    print(f"  [PERF] AppDiscoverer.find (cache): {(time.perf_counter() - t_app) * 1000:.2f} ms")

    ff = FileFinder()
    t_ff_cold0 = time.perf_counter()
    ff.find("cedula", limit=5)
    t_ff_cold = (time.perf_counter() - t_ff_cold0) * 1000

    t_ff_warm0 = time.perf_counter()
    for _ in range(10):
        ff.find("cedula", limit=5)
    t_ff_warm = ((time.perf_counter() - t_ff_warm0) * 1000) / 10
    print(f"  [PERF] FileFinder.find (frío): {t_ff_cold:.2f} ms | (caliente prom.): {t_ff_warm:.2f} ms")

    t_cont = time.perf_counter()
    ContentSearchTool().search("libros", limit=3, max_seconds=2.0)
    print(f"  [PERF] ContentSearchTool.search: {(time.perf_counter() - t_cont) * 1000:.2f} ms")

    return [
        check("Perf: interpret_instruction promedio < 25 ms", avg_nl < 25.0, f"{avg_nl:.2f} ms"),
    ]


def main() -> None:
    settings = load_json(CONFIG_DIR / "settings.json")
    catalog = load_json(CONFIG_DIR / "commands.json")

    results: list[bool] = []
    print("\n--- 1. Lenguaje natural variado ---")
    results.extend(test_varied_natural_language(settings, catalog))

    print("\n--- 2. CommandRouter, habilidades, calibración y ofertas ---")
    results.extend(test_router_and_workflows(settings, catalog))

    print("\n--- 3. Interfaz UI (MainWindow headless/offscreen) ---")
    results.extend(test_ui_offscreen())

    print("\n--- 4. Tiempos y rendimiento ---")
    results.extend(run_benchmarks(settings, catalog))

    passed = sum(results)
    print(f"\nResultado NL/UI/Perf: {passed}/{len(results)} pruebas aprobadas.")
    if passed != len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()
```

### tests\test_regression_fixes.py
```py
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from ai.response_summarizer import ResponseSummarizer
from core.brain import Brain
from core.command_router import CONFIG_DIR, CommandRouter, load_json
from core.memory_manager import MemoryManager
from tools.code_workspace import CodeWorkspaceTool
from tools.web_bridge import WebBridge
from tools.web_tools import WebTools
from voice.voice_listener import normalize_text
from voice.web_intent_parser import parse_web_intent


def check(name: str, cond: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""))
    return cond


def main():
    settings = load_json(CONFIG_DIR / "settings.json")
    schema = load_json(BASE_DIR / "ai" / "schemas" / "plan_schema.json")
    results = []

    # 1. Schema plano sin anidación corrupta
    items_props = schema["properties"]["steps"]["items"]["properties"]
    results.append(check("1.1 plan_schema.json sin anidación", "action" in items_props and "steps" not in items_props))

    # 2. Brain: detección directa de Qwen y preservación de "que es..."
    mem = MemoryManager()
    brain = Brain(mem)
    q1 = brain.extract_direct_ai_query("qwen que es un decorador en python con un ejemplo corto")
    q2 = brain.extract_direct_ai_query("responde tu que es un decorador en python con un ejemplo corto")
    results.append(check("2.1 Qwen directo conserva 'que es'", q1 is not None and q1.startswith("que es"), str(q1)))
    results.append(check("2.2 'responde tu' detectado directo", q2 is not None and q2.startswith("que es"), str(q2)))

    # 3. save_code y run_workspace_script NO interceptados por memoria activa
    mem.remember("active_knowledge", {
        "topic": "script hora",
        "source": "gemini",
        "raw_excerpt": "```python\nfrom datetime import datetime\nprint(datetime.now())\n```",
        "code_blocks": [{"lang": "python", "code": "from datetime import datetime\nprint(datetime.now())"}],
        "turns": [],
    })
    results.append(check("3.1 Followup NO intercepta 'guarda ese codigo...'", not brain.can_answer_followup_from_memory("guarda ese codigo en visual studio code")))
    results.append(check("3.2 Followup NO intercepta 'ejecuta el ultimo script'", not brain.can_answer_followup_from_memory("ejecuta el ultimo script")))

    # 4. Parser web: 'gork' -> grok y sitio desconocido NO cae a ask_last_site
    p_grok = parse_web_intent("preguntale a gork dame un script corto", settings, normalize_text)
    p_unk = parse_web_intent("preguntale a siti发明noexiste hola", settings, normalize_text)
    results.append(check("4.1 'gork' resuelve a grok", bool(p_grok and p_grok["step"].get("site") == "grok"), str(p_grok)))
    results.append(check("4.2 'preguntale a <desconocido>' NO cae a ask_last_site", not (p_unk and p_unk.get("target_type") == "ask_last_site")))

    # 5. WebBridge.claim_task no acepta dominio vacío
    bridge = WebBridge()
    tid = bridge.create_task("ask_ai", "chatgpt.com", prompt="hola")
    claimed_empty = bridge.claim_task("", "about:blank")
    claimed_valid = bridge.claim_task("chatgpt.com", "https://chatgpt.com/")
    bridge.complete_task({"task_id": tid, "ok": False, "error": "test cleanup"})
    results.append(check("5.1 Dominio vacío NO reclama tarea", claimed_empty is None))
    results.append(check("5.2 Dominio chatgpt.com SÍ reclama tarea", bool(claimed_valid and claimed_valid["task_id"] == tid)))

    # 6. CodeWorkspace rechaza texto plano que no es código
    cw = CodeWorkspaceTool(settings, memory=MemoryManager())
    res_bad = cw.save_and_open(source="clipboard", raw_code='"ejecuta el ultimo script"', open_vscode=False)
    results.append(check("6.1 Rechaza string literal no-código", not res_bad.ok, res_bad.message))

    # 7. Summarizer _clean_raw conserva líneas cortas de código Python
    cleaned = ResponseSummarizer()._clean_raw("```python\nimport time\nprint(1)\n```")
    results.append(check("7.1 _clean_raw preserva líneas cortas de código", "import time" in cleaned and "print(1)" in cleaned))

    # 8. Pruebas faltantes solicitadas (Fase 0)
    # 8.1 pending_offer para respuestas "ambos", "guardalo", "ejecutalo", "no"
    from core.command_router import CommandRouter
    
    # Test "ambos"
    router_ambos = CommandRouter()
    router_ambos.memory.remember("pending_offer", {"kind": "code_actions", "code": [{"lang": "python", "code": "print(1)"}], "source": "test", "saved": False})
    # Mockear ejecución para evitar abrir VS Code real en pruebas
    router_ambos._validate_and_execute_plan = lambda steps, phrase, settings, engine: True
    res_ambos = router_ambos.run_phrase("ambos")
    results.append(check("8.1.1 pending_offer 'ambos' procesado", res_ambos and router_ambos.memory.recall("pending_offer") is None))

    # Test "guardalo"
    router_guarda = CommandRouter()
    router_guarda.memory.remember("pending_offer", {"kind": "code_actions", "code": [{"lang": "python", "code": "print(1)"}], "source": "test", "saved": False})
    router_guarda._validate_and_execute_plan = lambda steps, phrase, settings, engine: True
    res_guarda = router_guarda.run_phrase("guardalo")
    results.append(check("8.1.2 pending_offer 'guardalo' procesado", res_guarda and router_guarda.memory.recall("pending_offer") is None))

    # Test "ejecutalo"
    router_ejecuta = CommandRouter()
    router_ejecuta.memory.remember("pending_offer", {"kind": "code_actions", "code": [{"lang": "python", "code": "print(1)"}], "source": "test", "saved": False})
    router_ejecuta._validate_and_execute_plan = lambda steps, phrase, settings, engine: True
    res_ejecuta = router_ejecuta.run_phrase("ejecutalo")
    results.append(check("8.1.3 pending_offer 'ejecutalo' procesado", res_ejecuta and router_ejecuta.memory.recall("pending_offer") is None))

    # Test "no"
    router_no = CommandRouter()
    router_no.memory.remember("pending_offer", {"kind": "code_actions", "code": [{"lang": "python", "code": "print(1)"}], "source": "test", "saved": False})
    res_no = router_no.run_phrase("no")
    results.append(check("8.1.4 pending_offer 'no' procesado", res_no and router_no.memory.recall("pending_offer") is None))

    # 8.2 TTSEngine y _clean_for_speech: comprobar que no se dictan bloques de código ni líneas Python
    from voice.tts_engine import _clean_for_speech, split_sentences
    speech_sample = "Aquí tienes la explicación.\n```python\nimport os\ndef foo():\n    return 42\n```\nFin de la explicación."
    cleaned_speech = _clean_for_speech(speech_sample)
    results.append(check("8.2.1 _clean_for_speech elimina bloques de código y líneas Python", "import os" not in cleaned_speech and "def foo" not in cleaned_speech and "explicación" in cleaned_speech))
    chunks_speech = split_sentences(speech_sample)
    results.append(check("8.2.2 split_sentences filtra código para TTS", len(chunks_speech) > 0 and all("import" not in c for c in chunks_speech)))

    # 8.3 ProcessTool._normalize("chrome.exe"): comprobar que conserva el punto
    from tools.processes import _normalize as norm_proc
    normalized_proc = norm_proc("chrome.exe")
    results.append(check("8.3 ProcessTool._normalize conserva el punto", normalized_proc == "chrome.exe", normalized_proc))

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
from pathlib import Path
from urllib.parse import urlparse

from shared.matching import sequence_score
from shared.normalization import normalize_search_text


class BrowserTool:
    _profiles_cache_mtime: float | None = None
    _profiles_cache: list[dict] = []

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
            mtime = local_state.stat().st_mtime
            if BrowserTool._profiles_cache_mtime == mtime and BrowserTool._profiles_cache:
                return BrowserTool._profiles_cache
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

        BrowserTool._profiles_cache = sorted(profiles, key=lambda p: p["directory"])
        BrowserTool._profiles_cache_mtime = mtime
        return BrowserTool._profiles_cache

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
                score = sequence_score(norm_q, p_norm)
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

        wait_timeout = 6.0 if new_window else 1.2
        hwnd = find_new_or_matching_window(
            title_hint=title_hint,
            previous_hwnds=before,
            timeout=wait_timeout,
        )
        msg = f"Chrome abierto (perfil: {chosen_label})" + (f" -> {url}" if url else "")
        return msg, hwnd

    def open_chrome(self, profile: str = "", url: str = "", new_window: bool = False) -> str:
        msg, _ = self.open_chrome_tracked(profile=profile, url=url, new_window=new_window)
        return msg
```

### tools\code_workspace.py
```py
import ast
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from core.tool_spec import ToolResult
from security.path_validator import PathValidator
from tools.win32_helper import read_from_clipboard_fast

BASE_DIR = Path(__file__).resolve().parent.parent
PERMISSIONS_FILE = BASE_DIR / "security" / "permissions.json"
DEFAULT_SANDBOX = BASE_DIR / "sandbox"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

CODE_BLOCK_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\n(.*?)```", flags=re.DOTALL)


def _looks_like_code(text: str) -> bool:
    t = (text or "").strip()
    if len(t) < 8:
        return False
    if (t.startswith('"') and t.endswith('"')) or (t.startswith("'") and t.endswith("'")):
        return False
    if "\n" in t:
        return True
    return bool(re.search(r"(=|\(|\)|\{|\}|;|^import |^from .+ import |^def |^class |^print\()", t))


def extract_clean_code(raw_text: str) -> tuple[str, str]:
    """Devuelve (codigo_limpio, extension)."""
    text = (raw_text or "").strip()
    matches = CODE_BLOCK_RE.findall(text)
    if matches:
        # Toma el bloque más largo (suele ser el script completo)
        lang, body = max(matches, key=lambda m: len(m[1]))
        ext_map = {
            "python": ".py", "py": ".py",
            "javascript": ".js", "js": ".js",
            "typescript": ".ts", "ts": ".ts",
            "json": ".json", "html": ".html",
        }
        return body.strip(), ext_map.get(lang.lower(), ".py")
    return text, ".py"


class CodeWorkspaceTool:
    def __init__(self, settings: dict, memory=None):
        self.settings = settings
        self.memory = memory
        self.applications = settings.get("applications", {})
        self.validator = PathValidator(PERMISSIONS_FILE)

    def _sandbox_dir(self) -> Path:
        pref = self.memory.get_preference("coding_sandbox_dir") if self.memory else None
        folder = Path(pref).expanduser() if pref else DEFAULT_SANDBOX
        folder.mkdir(parents=True, exist_ok=True)
        ok, reason = self.validator.is_path_allowed(str(folder))
        if not ok:
            raise PermissionError(reason)
        return folder

    def _open_in_vscode(self, file_path: Path) -> bool:
        vscode_cfg = self.applications.get("vscode", "code")
        code_cmd = str(Path(vscode_cfg).expanduser()) if Path(vscode_cfg).is_file() else shutil.which(vscode_cfg)
        if not code_cmd:
            os.startfile(str(file_path))
            return False
        use_shell = code_cmd.lower().endswith((".cmd", ".bat"))
        subprocess.Popen(
            [code_cmd, "-g", str(file_path)],
            shell=use_shell,
            creationflags=NO_WINDOW if use_shell else 0,
        )
        return True

    def save_and_open(
        self,
        source: str = "auto",
        filename: str = "",
        raw_code: str = "",
        open_vscode: bool = True,
    ) -> ToolResult:
        content = raw_code.strip()
        from_memory_code = False

        if not content and source in {"auto", "last_web"} and self.memory:
            knowledge = self.memory.recall("active_knowledge") or {}
            blocks = knowledge.get("code_blocks") or []
            if blocks:
                last_b = blocks[-1]
                content = last_b.get("code", "")
                from_memory_code = True
                if not filename and last_b.get("lang") in {"python", "py"}:
                    filename = f"script_{time.strftime('%Y%m%d_%H%M%S')}.py"
            else:
                for candidate in (knowledge.get("raw_excerpt", ""), knowledge.get("summary", "")):
                    if "```" in candidate:
                        content = candidate
                        from_memory_code = True
                        break

        if not content:
            clip = read_from_clipboard_fast()
            if clip and ("```" in clip or _looks_like_code(clip)):
                content = clip

        if not content:
            return ToolResult(False, "No hay código válido en el portapapeles ni en la última respuesta de la IA.")

        clean_code, ext = extract_clean_code(content)
        if len(clean_code) < 5 or (not from_memory_code and not _looks_like_code(clean_code)):
            return ToolResult(False, "El texto capturado no parece un script válido.")

        safe_name = re.sub(r"[^a-zA-Z0-9_.-]", "_", filename.strip()) if filename else f"script_{time.strftime('%Y%m%d_%H%M%S')}{ext}"
        if "." not in safe_name:
            safe_name += ext

        dest = (self._sandbox_dir() / safe_name).resolve()
        syntax_note = ""
        if dest.suffix.lower() == ".py":
            try:
                ast.parse(clean_code)
            except SyntaxError as err:
                syntax_note = f" Aviso de sintaxis en línea {err.lineno}: {err.msg}."

        dest.write_text(clean_code + "\n", encoding="utf-8")
        if self.memory:
            self.memory.remember("last_workspace_script", str(dest))
            self.memory.remember("last_file", str(dest))

        opened_vsc = self._open_in_vscode(dest) if open_vscode else False
        msg = f"Script guardado en {dest}" + (" y abierto en VS Code." if opened_vsc else ".") + syntax_note
        return ToolResult(True, msg, {"path": str(dest), "chat_reply": msg})

    def run_saved_script(self, path: str = "") -> ToolResult:
        target = path.strip() or (self.memory.recall("last_workspace_script") if self.memory else "")
        if not target:
            return ToolResult(False, "No hay ningún script reciente para ejecutar.")

        script = Path(target).expanduser().resolve()
        ok, reason = self.validator.is_path_allowed(str(script))
        if not ok:
            raise PermissionError(reason)
        if not script.is_file():
            raise FileNotFoundError(f"No existe el script: {script}")

        if script.suffix.lower() != ".py":
            os.startfile(str(script))
            return ToolResult(True, f"Archivo ejecutado con aplicación predeterminada: {script.name}")

        python_exe = sys.executable.replace("pythonw.exe", "python.exe")
        res = subprocess.run(
            [python_exe, str(script)],
            cwd=str(script.parent),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
            creationflags=NO_WINDOW,
        )
        stdout = (res.stdout or "").strip()
        stderr = (res.stderr or "").strip()

        if res.returncode == 0:
            out_preview = stdout[:800] if stdout else "(sin salida en consola)"
            msg = f"Script '{script.name}' ejecutado con éxito.\nSalida:\n{out_preview}"
            if self.memory:
                self.memory.remember("active_knowledge", {
                    "topic": f"Ejecución de {script.name}",
                    "source": "Python local",
                    "raw_excerpt": f"Código:\n{script.read_text(encoding='utf-8')[:1800]}\n\nSalida:\n{stdout[:1200]}",
                    "turns": [{"role": "assistant", "content": msg}],
                })
            return ToolResult(True, msg, {"chat_reply": msg, "stdout": stdout})

        err_preview = (stderr or stdout)[:1000]
        msg = f"El script '{script.name}' falló (código {res.returncode}):\n{err_preview}"
        if self.memory:
            self.memory.remember("active_knowledge", {
                "topic": f"Error en {script.name}",
                "source": "Python local",
                "raw_excerpt": f"Código:\n{script.read_text(encoding='utf-8')[:1600]}\n\nTraceback:\n{err_preview}",
                "turns": [{"role": "assistant", "content": msg}],
            })
        return ToolResult(False, msg, {"chat_reply": msg, "stderr": err_preview})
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

### tools\web_bridge.py
```py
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
```

### tools\web_code_delivery.py
```py
import re
from ai.response_summarizer import ResponseSummarizer

UI_NOISE_RE = re.compile(
    r"^(?:ChatGPT\s+(?:dijo|said)|Gemini\s+(?:dijo|said)|Grok|Dijiste|"
    r"ChatGPT\s+(?:puede cometer errores|can make mistakes).*|"
    r"Grok\s+terminó\s+de\s+responder.*|Última\s+respuesta|Latest\s+response|"
    r"Pensar|Think|Fast|Ejecutar|Copiar(?:\s+código)?|Texto\s+sin\s+formato)\s*:?\s*$",
    flags=re.IGNORECASE | re.MULTILINE,
)

CODE_FENCE_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\n(.*?)```", flags=re.DOTALL)


def process_web_code_delivery(
    label: str,
    raw_answer: str,
    clean_text: str,
    memory=None,
) -> tuple[str, str, dict]:
    """
    Procesa la respuesta web, limpia ruido, extrae bloques de código,
    genera resumen y actualiza memoria con ofertas y conocimiento activo.
    """
    clean_answer = UI_NOISE_RE.sub("", raw_answer)

    code_blocks = [
        {"lang": (lang or "python").lower(), "code": body.strip()}
        for lang, body in CODE_FENCE_RE.findall(raw_answer)
        if body.strip()
    ]

    summary = ResponseSummarizer().summarize(clean_text or label, label, raw_answer)

    if code_blocks and memory is not None:
        memory.remember(
            "pending_offer",
            {
                "kind": "code_actions",
                "code": code_blocks,
                "source": label,
                "raw": raw_answer,
                "saved": False,
            },
        )

    if memory is not None:
        memory.remember(
            "active_knowledge",
            {
                "topic": clean_text or label,
                "source": label,
                "raw_excerpt": raw_answer[:3800],
                "summary": summary,
                "code_blocks": code_blocks,
                "turns": [{"role": "assistant", "content": summary}],
            },
        )

    return clean_answer, summary, {"code_blocks": code_blocks}
```

### tools\web_tools.py
```py
import json
import os
import subprocess
import time
from pathlib import Path
from urllib.parse import quote_plus

from ai.response_summarizer import ResponseSummarizer
from core.tool_spec import ToolResult
from memory.web_skills import domain_from_url
from shared.normalization import normalize_search_text
from tools.browser import BrowserTool
from tools.web_bridge import WebBridge
from tools.win32_helper import copy_to_clipboard_fast
from tools.web_code_delivery import process_web_code_delivery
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
    _sites_mtime: float | None = None
    _sites_cache: dict[str, dict] = {}

    def __init__(self, settings: dict, sites_file: Path | None = None, memory=None):
        self.browser = BrowserTool(settings)
        self.sites_file = sites_file or WEB_SITES_FILE
        self.memory = memory
        self.last_hwnd: int | None = None

    def load_sites(self) -> dict[str, dict]:
        if not self.sites_file.is_file():
            return {}
        try:
            mtime = self.sites_file.stat().st_mtime
            if self.sites_file == WEB_SITES_FILE and WebTools._sites_mtime == mtime and WebTools._sites_cache:
                return WebTools._sites_cache
            sites = json.loads(self.sites_file.read_text(encoding="utf-8")).get("sites", {})
            if self.sites_file == WEB_SITES_FILE:
                WebTools._sites_mtime = mtime
                WebTools._sites_cache = sites
            return sites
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

    def _resolve_target(self, site: str, url: str, profile: str, query_text: str) -> tuple[str, str, str, dict]:
        chosen_profile = profile.strip()
        target_url = url.strip()
        site_label = site.strip()
        cfg: dict = {}

        if site_label:
            found = self.find_site(site_label)
            if found:
                site_key, cfg = found
                site_label = site_key
                if query_text and cfg.get("search_url"):
                    target_url = cfg["search_url"].format(query=quote_plus(query_text))
                elif not target_url:
                    target_url = cfg.get("url", "")
            elif "." in site_label and " " not in site_label:
                target_url = target_url or (site_label if site_label.startswith("http") else f"https://{site_label}")
            else:
                available = ", ".join(sorted(self.load_sites()))
                raise ValueError(f"Sitio '{site_label}' no encontrado en web_sites.json. Disponibles: {available}")

        if not chosen_profile:
            def_prof = str(cfg.get("default_profile", "")).strip() or "Personal"
            if self.browser.find_profile(def_prof):
                chosen_profile = def_prof

        if not target_url:
            raise ValueError("La acción web requiere 'site' o 'url'.")

        label = site_label or domain_from_url(target_url) or "web"
        return label, target_url, chosen_profile, cfg

    def open_site(
        self,
        site: str = "",
        query: str = "",
        prompt: str = "",
        profile: str = "",
        url: str = "",
        mode: str = "",
        read_result: bool = False,
    ) -> ToolResult:
        clean_text = (prompt or query).strip()
        label, target_url, chosen_profile, cfg = self._resolve_target(site, url, profile, clean_text)

        used_search_url = bool(clean_text and cfg.get("search_url"))
        skip_read = bool(cfg.get("skip_read_on_search")) and used_search_url and not mode
        should_bridge = (not skip_read) and (
            bool(mode) or bool(prompt.strip()) or (bool(clean_text) and not used_search_url) or read_result
        )

        task_id = None
        bridge = None
        if should_bridge:
            bridge = WebBridge()
            bridge_mode = mode or ("read_page" if (used_search_url or not clean_text) else "ask_ai")
            intent_key = bridge_mode if bridge_mode != "ask_ai" else "ask_ai"
            task_id = bridge.create_task(
                mode=bridge_mode,
                target_domain=domain_from_url(target_url),
                prompt=clean_text,
                goal=clean_text or f"Leer {label}",
                intent_key=intent_key,
                options={
                    "submit_delay_ms": cfg.get("submit_delay_ms", 900),
                    "response_timeout_sec": cfg.get("response_timeout_sec", 45),
                },
            )

        title_hint = str(cfg.get("title_hint", label))
        new_win = bool(cfg.get("new_window", True))

        # 1. Medir apertura de Chrome
        t_chrome0 = time.perf_counter()

        res_msg, hwnd = self.browser.open_chrome_tracked(
            profile=chosen_profile,
            url=target_url,
            new_window=new_win,
            title_hint=title_hint,
        )

        t_chrome = round(time.perf_counter() - t_chrome0, 2)
        self.last_hwnd = hwnd

        # Si no hay comunicación con la extensión, devolver resultado normal
        if not task_id or not bridge:
            return ToolResult(
                True,
                res_msg,
                {
                    "timing": {
                        "chrome_s": t_chrome,
                    }
                },
            )

        # 2. Medir espera de respuesta de la extensión
        t_wait0 = time.perf_counter()

        wait_sec = float(cfg.get("response_timeout_sec", 45.0))
        result_data = bridge.wait_result(task_id, timeout=wait_sec)

        t_wait = round(time.perf_counter() - t_wait0, 2)

        # 3. Procesar respuesta recibida
        # 3. Procesar respuesta recibida
        if result_data and result_data.get("ok"):
            t_sum0 = time.perf_counter()

            raw_answer = str(result_data.get("answer_text", "")).strip()
            clean_answer, summary, _ = process_web_code_delivery(
                label=label,
                raw_answer=raw_answer,
                clean_text=clean_text,
                memory=self.memory,
            )

            t_sum = round(time.perf_counter() - t_sum0, 2)

            # Recuperar tiempos internos
            ext_t = result_data.get("_timing") or {}
            ext_dbg = result_data.get("debug") or {}

            timing_info = {
                "chrome_s": t_chrome,
                "bridge_wait_s": t_wait,
                "claim_s": ext_t.get("claim_s"),
                "ext_s": ext_t.get("ext_total_s"),
                "ext_input_s": ext_dbg.get("t_input_s"),
                "ext_ai_s": ext_dbg.get("t_ai_s"),
                "summarize_s": t_sum,
            }

            print(
                f"[TIMING WEB:{label}] {timing_info}",
                flush=True,
            )

            return ToolResult(
                True,
                f"{res_msg} | Respuesta recibida de {label}",
                {
                    "chat_reply": f"({label}): {summary}",
                    "raw": clean_answer,
                    "site": label,
                    "timing": timing_info,
                },
            )

        # Else: fallo o timeout - devolver resultado válido (no None)
        err = result_data.get("error") if isinstance(result_data, dict) else "sin respuesta de la extensión"
        return ToolResult(
            True,
            f"{res_msg} | No se pudo obtener respuesta ({err})",
            {
                "chat_reply": f"({label}): No se recibió respuesta de la extensión ({err}).",
                "raw": "",
                "site": label,
                "timing": {
                    "chrome_s": t_chrome,
                    "bridge_wait_s": t_wait,
                },
            },
        )

    def web_act(
        self,
        goal: str,
        site: str = "",
        url: str = "",
        prompt: str = "",
        profile: str = "",
        mode: str = "web_act",
    ) -> ToolResult:
        clean_text = goal.strip() or prompt.strip()
        if not clean_text:
            raise ValueError("web_act requiere 'goal' o 'prompt'.")

        target_url = url.strip()
        site_label = site.strip()
        chosen_profile = profile.strip()

        if site_label and not target_url:
            found = self.find_site(site_label)
            if found:
                site_label = found[0]
                target_url = found[1].get("url", "")
                if not chosen_profile:
                    chosen_profile = str(found[1].get("default_profile", "")).strip()
            elif "." in site_label and " " not in site_label:
                target_url = site_label if site_label.startswith("http") else f"https://{site_label}"
            else:
                target_url = f"https://www.google.com/search?q={quote_plus(site_label)}"

        domain = domain_from_url(target_url) if target_url else ""
        intent_key = f"act:{normalize_search_text(clean_text)[:40]}"

        bridge = WebBridge()
        task_id = bridge.create_task(
            mode=mode,
            target_domain=domain,
            prompt=prompt.strip() or clean_text,
            goal=clean_text,
            intent_key=intent_key,
        )

        if target_url:
            res_msg, hwnd = self.browser.open_chrome_tracked(
                profile=chosen_profile,
                url=target_url,
                new_window=False,
                title_hint=site_label or domain,
            )
            self.last_hwnd = hwnd
        else:
            res_msg = "Ejecutando acción sobre la pestaña activa"

        result_data = bridge.wait_result(task_id, timeout=45.0)
        label = site_label or domain or "página actual"
        if result_data and result_data.get("ok"):
            raw_answer = (result_data.get("answer_text") or "").strip()
            summary = ResponseSummarizer().summarize(clean_text, label, raw_answer)
            if self.memory is not None:
                self.memory.remember("active_knowledge", {
                    "topic": clean_text or label,
                    "source": label,
                    "raw_excerpt": raw_answer[:3800],
                    "summary": summary,
                    "code_blocks": result_data.get("code_blocks") or [],
                    "turns": [{"role": "assistant", "content": summary}],
                })
            return ToolResult(
                True,
                f"{res_msg} | Acción '{clean_text}' completada",
                {"chat_reply": f"({label}): {summary}", "raw": raw_answer, "site": label},
            )

        err = result_data.get("error") if isinstance(result_data, dict) else "sin respuesta de la extensión"
        return ToolResult(
            True,
            f"{res_msg} | No se pudo completar automáticamente ({err})",
            {"chat_reply": f"({label}): No pude completar '{clean_text}' automáticamente ({err})."},
        )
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


kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
kernel32.GlobalSize.restype = ctypes.c_size_t
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = ctypes.c_void_p


def read_from_clipboard_fast() -> str:
    if not user32.OpenClipboard(None):
        return ""
    try:
        h_data = user32.GetClipboardData(CF_UNICODETEXT)
        if not h_data:
            return ""
        ptr = kernel32.GlobalLock(h_data)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr) or ""
        finally:
            kernel32.GlobalUnlock(h_data)
    finally:
        user32.CloseClipboard()
```

### ui\main_window.py
```py
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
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
from ui.widgets import SpinnerWidget, _read_json_total_fast
from ui.workers import (
    CommandWorker,
    ExplorerSearchWorker,
    StatusRefreshWorker,
    TTSWorker,
    VoiceWorker,
)

BASE_DIR = Path(__file__).resolve().parent.parent
PATHS_INDEX_FILE = BASE_DIR / "data" / "paths" / "paths.json"
APPS_INDEX_FILE = BASE_DIR / "data" / "paths" / "apps_index.json"
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Eithan — PERSONAL_OS")        
        self.resize(1050, 680)

        self.is_muted = False
        self.router_ro = CommandRouter()
        self.worker: CommandWorker | None = None
        self.tts_worker: TTSWorker | None = None
        self.status_worker: StatusRefreshWorker | None = None
        self.explorer_results: list[dict] = []
        self.search_worker: ExplorerSearchWorker | None = None
        self.voice_holder = {"instance": None}
        self.voice_worker: VoiceWorker | None = None

        self._apps_mtime = None
        self._apps_total = 0
        self._paths_mtime = None
        self._paths_total = 0

        self._build_ui()
        # En __init__, después de self._build_ui():
        self._work_t0 = 0.0
        self._work_timer = QTimer(self)
        self._work_timer.timeout.connect(self._update_working_status)
        self.refresh_state()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_processes_and_context)
        self.timer.start(15000)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        top_bar = QHBoxLayout()
        self.input_cmd = QLineEdit()
        self.input_cmd.setPlaceholderText("Escribe una orden (ej: 'preguntale a chatgpt que es docker' o 'Prepara mi entorno')...")
        self.input_cmd.returnPressed.connect(self.on_send_command)

        self.btn_send = QPushButton("Ejecutar")
        self.btn_send.clicked.connect(self.on_send_command)
        self.btn_voice = QPushButton("🎙️ Hablar")
        self.btn_voice.clicked.connect(self.on_voice_clicked)
        top_bar.addWidget(self.btn_voice)

        self.spinner = SpinnerWidget(20, self)
        self.status_label = QLabel("Estado: Listo")
        
        top_bar.addWidget(self.input_cmd, stretch=1)
        top_bar.addWidget(self.btn_send)
        top_bar.addWidget(self.spinner)
        top_bar.addWidget(self.status_label)
        root.addLayout(top_bar)

        splitter = QSplitter(Qt.Horizontal)
        root.addWidget(splitter, stretch=1)

        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)

        ws_group = QGroupBox("Workspaces rápidos (settings.json)")
        self.ws_layout = QHBoxLayout(ws_group)
        left_layout.addWidget(ws_group)

        console_group = QGroupBox("Salida técnica / Planificador")
        console_layout = QVBoxLayout(console_group)
        self.console_out = QTextEdit()
        self.console_out.setReadOnly(True)
        console_layout.addWidget(self.console_out)
        left_layout.addWidget(console_group, stretch=1)

        ai_box = QGroupBox("💬 Mini-Ventana Asistente & Lectura Rápida")
        ai_layout = QVBoxLayout(ai_box)

        self.ai_output_view = QTextEdit()
        self.ai_output_view.setReadOnly(True)
        self.ai_output_view.setPlaceholderText("Aquí verás resumido y en conversación lo que responda la IA o las páginas que investigues...")
        self.ai_output_view.setMinimumHeight(160)
        ai_layout.addWidget(self.ai_output_view)

        ai_btns_layout = QHBoxLayout()
        self.btn_mute = QPushButton("🔊 Silenciar Voz (Mute)")
        self.btn_mute.setCheckable(True)
        self.btn_mute.clicked.connect(self.on_mute_toggled)
        ai_btns_layout.addWidget(self.btn_mute)

        self.btn_clear_mini = QPushButton("Limpiar Mini-Ventana")
        self.btn_clear_mini.clicked.connect(self.ai_output_view.clear)
        ai_btns_layout.addWidget(self.btn_clear_mini)

        ai_layout.addLayout(ai_btns_layout)
        left_layout.addWidget(ai_box)

        splitter.addWidget(left_widget)

        right_tabs = QTabWidget()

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

        tab_history = QWidget()
        tab_hist_layout = QVBoxLayout(tab_history)
        self.list_history = QListWidget()
        self.list_errors = QListWidget()
        tab_hist_layout.addWidget(QLabel("Últimas acciones:"))
        tab_hist_layout.addWidget(self.list_history, stretch=2)
        tab_hist_layout.addWidget(QLabel("Errores recientes:"))
        tab_hist_layout.addWidget(self.list_errors, stretch=1)
        right_tabs.addTab(tab_history, "Historial y Errores")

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

        right_tabs.addTab(tab_explorer, "Explorador")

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

        ctx = self.router_ro.memory.get_context()
        self.lbl_context.setText(
            f"Proyecto activo: {ctx.get('active_project') or 'ninguno'}\n"
            f"Última app: {ctx.get('last_application') or 'ninguna'}\n"
            f"Último recurso: {ctx.get('last_resource') or 'ninguno'}\n"
            f"Última orden: {ctx.get('last_command') or 'ninguna'}"
        )

        if APPS_INDEX_FILE.is_file():
            mtime = APPS_INDEX_FILE.stat().st_mtime
            if mtime != self._apps_mtime:
                self._apps_total = _read_json_total_fast(APPS_INDEX_FILE)
                self._apps_mtime = mtime

        if PATHS_INDEX_FILE.is_file():
            mtime = PATHS_INDEX_FILE.stat().st_mtime
            if mtime != self._paths_mtime:
                self._paths_total = _read_json_total_fast(PATHS_INDEX_FILE)
                self._paths_mtime = mtime

        self.lbl_index.setText(f"Índice local: {self._apps_total} apps/juegos | {self._paths_total} archivos/carpetas")

        if self.status_worker and self.status_worker.isRunning():
            return
        self.status_worker = StatusRefreshWorker()
        self.status_worker.status_signal.connect(self._on_status_refreshed)
        self.status_worker.start()

    def _on_status_refreshed(self, expired_msgs: list, proc_items: list):
        for msg in expired_msgs:
            self.console_out.append(f"[AUTO-CIERRE] {msg}")
        self.list_processes.clear()
        for line in proc_items:
            self.list_processes.addItem(line)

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

    def _stop_tts(self):
        if self.tts_worker and self.tts_worker.isRunning():
            self.tts_worker.stop()
            self.tts_worker.wait(500)

    def _speak_async(self, text: str):
        if self.is_muted or not text:
            return
        self._stop_tts()
        self.tts_worker = TTSWorker(text)
        self.tts_worker.start()

    def on_mute_toggled(self, checked: bool):
        self.is_muted = checked
        if checked:
            self._stop_tts()
            self.btn_mute.setText("🔇 Silenciado (Solo leer)")
            self.status_label.setText("Estado: Asistente en modo silencioso")
        else:
            self.btn_mute.setText("🔊 Silenciar Voz (Mute)")
            self.status_label.setText("Estado: Asistente con voz activa")

    def _append_ai_mini_output(self, role: str, text: str):
        if not text:
            return
        icon = "🧑" if role == "Tú" else "🤖"
        self.ai_output_view.append(f"{icon} {role}: {text}\n")
        if role != "Tú":
            self._speak_async(text)

    def on_close_selected_process(self):
        item = self.list_processes.currentItem()
        if not item:
            return
        proc_key = item.text().split(" ")[0].strip()
        self.run_phrase(f"cierra {proc_key}")

    def _update_working_status(self):
        elapsed = time.perf_counter() - self._work_t0
        dots = "." * (int(elapsed * 2) % 4)
        self.status_label.setText(f"Eithan trabajando{dots:<3} ({elapsed:.1f}s)")

    def _start_worker(self, header_text: str, worker: CommandWorker):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "Ocupado", "Espera a que termine la orden actual.")
            return

        self.console_out.append(f"\n> {header_text}")
        self.btn_send.setEnabled(False)
        self._work_t0 = time.perf_counter()
        self.spinner.start()
        self._work_timer.start(200)
        self._update_working_status()
        self.worker = worker
        self.worker.output_signal.connect(self.console_out.append)
        self.worker.chat_signal.connect(self._append_ai_mini_output)
        self.worker.confirm_signal.connect(self.on_confirm_requested)
        self.worker.done_signal.connect(self.on_worker_done)
        self.worker.start()

    def run_phrase(self, phrase: str):
        low = phrase.lower()
        if any(k in low for k in (
            "pregunta", "segun", "según", "busca", "gemini", "chatgpt", "claude",
            "grok", "gork", "qwen", "responde", "contesta", "dime", "que es",
            "perplexity", "pagina", "investiga", "entrevistame", "calibracion",
            "que sabes hacer", "como", "por que", "script", "codigo", "ejecuta","eithan",
        )) or self.router_ro.brain.has_active_question():
            self._append_ai_mini_output("Tú", phrase)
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
        self._work_timer.stop()
        self.spinner.stop()
        elapsed = time.perf_counter() - self._work_t0 if self._work_t0 else 0.0
        self.btn_send.setEnabled(True)
        self.status_label.setText(
            f"Estado: Listo ({elapsed:.2f}s)" if ok else f"Estado: Finalizado con aviso ({elapsed:.2f}s)"
        )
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
        self._stop_tts()
        if self.status_worker and self.status_worker.isRunning():
            self.status_worker.wait(1000)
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

### ui\widgets.py
```py
import json
import re
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget


def _read_json_total_fast(file_path: Path) -> int:
    """Lee solo el campo 'total' en los primeros bytes sin cargar 7+ MB en RAM."""
    if not file_path.is_file():
        return 0
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            head = f.read(512)
        m = re.search(r'"total"\s*:\s*(\d+)', head)
        if m:
            return int(m.group(1))
        return json.loads(file_path.read_text(encoding="utf-8")).get("total", 0)
    except Exception:
        return 0


class SpinnerWidget(QWidget):
    def __init__(self, size: int = 20, parent=None):
        super().__init__(parent)
        self._angle = 0
        self._active = False
        self.setFixedSize(size, size)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def _tick(self):
        self._angle = (self._angle + 24) % 360
        self.update()

    def start(self):
        self._active = True
        self.show()
        self._timer.start(40)

    def stop(self):
        self._active = False
        self._timer.stop()
        self.hide()

    def paintEvent(self, event):
        if not self._active:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(3, 3, self.width() - 6, self.height() - 6)
        painter.setPen(QPen(QColor("#334155"), 2.5))
        painter.drawEllipse(rect)
        pen = QPen(QColor("#38bdf8"), 2.5, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        painter.drawArc(rect, -self._angle * 16, 110 * 16)
```

### ui\workers.py
```py
import threading

from PySide6.QtCore import QThread, Signal

from core.command_router import CONFIG_DIR, CommandRouter, load_json
from tools.processes import ProcessTool


class CommandWorker(QThread):
    output_signal = Signal(str)
    chat_signal = Signal(str, str)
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
                chat_handler=self.chat_signal.emit,
            )
            if self.step is not None:
                ok = router.run_step(self.step, raw_input=self.label)
            else:
                ok = router.run_phrase(self.phrase or "")
            self.done_signal.emit(bool(ok))
        except Exception as error:
            self.output_signal.emit(f"Error inesperado: {error}")
            self.done_signal.emit(False)


class TTSWorker(QThread):
    def __init__(self, text: str):
        super().__init__()
        self.text = text
        from voice.tts_engine import TTSEngine
        self.engine = TTSEngine()

    def stop(self):
        self.engine.stop()

    def run(self):
        self.engine.speak(self.text)


class StatusRefreshWorker(QThread):
    """Consulta tasklist en hilo secundario para no congelar la interfaz."""
    status_signal = Signal(list, list)

    def run(self):
        try:
            from core.resource_tracker import ResourceTracker
            expired_msgs = ResourceTracker().close_expired()
            settings = load_json(CONFIG_DIR / "settings.json")
            proc_tool = ProcessTool(settings)
            running_set = {str(p).lower() for p in proc_tool.list_running_processes()}

            proc_items = []
            for key, proc_info in settings.get("processes", {}).items():
                if not isinstance(proc_info, str):
                    continue
                estado = "ACTIVO" if proc_info.lower() in running_set else "cerrado"
                proc_items.append(f"{key} ({proc_info}) — [{estado}]")
            self.status_signal.emit(expired_msgs, proc_items)
        except Exception:
            pass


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
```

### voice\entity_resolver.py
```py
from shared.matching import find_best_key, sequence_score
from shared.normalization import normalize_text
from voice.lexicon import EXTENSION_KEYWORDS, FILLER_WORDS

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


def apply_synonym(phrase: str) -> str:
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


def match_key(target_phrase: str, section: dict, strip_suffixes: tuple = ()) -> str | None:
    """Wrapper using shared.find_best_key for consistency."""
    return find_best_key(target_phrase, section, normalize_text, strip_suffixes, 0.80)


def resolve_unknown_bare_mode(remaining: list[str], settings: dict, catalog: dict) -> tuple[str, dict | None]:
    bare = " ".join(w for w in remaining if w not in FILLER_WORDS).strip()
    if not bare:
        return "unknown", None
    mapped_bare = apply_synonym(bare)
    if mapped_bare in catalog.get("commands", {}):
        return "unknown", {"intent": "command", "command_id": mapped_bare}
    if (
        match_key(bare, settings.get("applications", {}))
        or match_key(bare, settings.get("resources", {}))
        or match_key(bare, settings.get("projects", {}))
        or match_key(bare, settings.get("files", {}), strip_suffixes=("pdf", "txt", "docx", "doc", "xlsx"))
    ):
        return "open", None

    from tools.app_discoverer import AppDiscoverer
    if AppDiscoverer().find(mapped_bare, limit=1, min_score=0.85):
        return "open", None
    return "unknown", None


def resolve_context_or_preference(
    mode: str,
    remaining: list[str],
    raw_entity: str,
    settings: dict,
) -> dict | None:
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
        proj_key = match_key(proj_query, settings.get("projects", {})) or proj_query
        return {"intent": "step", "step": {"action": "open_project", "query": proj_key}}

    if mode == "close" and (
        raw_entity in {"eso", "ultima", "ultimo"}
        or set(remaining) <= {"la", "el", "ultima", "ultimo", "aplicacion", "app", "eso"}
    ):
        return {"intent": "context", "target_type": "last_app_close"}

    if not raw_entity:
        return None

    if raw_entity in {"editor", "editor de codigo"}:
        action = "close_process" if mode == "close" else "open_app"
        return {"intent": "preference", "pref_key": "preferred_editor", "action": action}

    if raw_entity in {"navegador", "browser"}:
        action = "close_process" if mode == "close" else "open_app"
        return {"intent": "preference", "pref_key": "preferred_browser", "action": action}

    return None


def resolve_open_entity(
    raw_entity: str,
    mapped_entity: str,
    settings: dict,
    catalog: dict,
) -> dict | None:
    if mapped_entity in catalog.get("commands", {}):
        return {"intent": "command", "command_id": mapped_entity}

    app_key = match_key(raw_entity, settings.get("applications", {}))
    if app_key:
        return {"intent": "step", "step": {"action": "open_app", "target": app_key}}

    res_key = match_key(raw_entity, settings.get("resources", {}))
    if res_key:
        return {"intent": "step", "step": {"action": "open_resource", "target": res_key}}

    proj_key = match_key(raw_entity, settings.get("projects", {}))
    if proj_key:
        return {"intent": "step", "step": {"action": "open_project", "query": proj_key}}

    file_key = match_key(
        raw_entity,
        settings.get("files", {}),
        strip_suffixes=("pdf", "txt", "docx", "doc", "xlsx"),
    )
    if file_key:
        return {"intent": "step", "step": {"action": "open_file", "target": file_key}}

    script_key = match_key(raw_entity, settings.get("scripts", {}))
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
    return None


def resolve_file_or_folder_search(mode: str, remaining: list[str], stripped: str) -> dict | None:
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

### voice\language_engine.py
```py
import re
import unicodedata
from pathlib import Path
from shared.json_utils import load_json
from shared.matching import sequence_score
from shared.normalization import normalize_text

BASE_DIR = Path(__file__).resolve().parent.parent
RULES_FILE = BASE_DIR / "config" / "language_rules.json"


class LanguageEngine:
    _cache_mtime: float | None = None
    _cache_data: dict = {}

    def __init__(self, rules_file: Path | None = None):
        self.rules_file = rules_file or RULES_FILE

    def load_rules(self) -> dict:
        if not self.rules_file.is_file():
            return {}
        try:
            mtime = self.rules_file.stat().st_mtime
            if self.rules_file == RULES_FILE and LanguageEngine._cache_mtime == mtime and LanguageEngine._cache_data:
                return LanguageEngine._cache_data
            data = load_json(self.rules_file, {})
            if self.rules_file == RULES_FILE:
                LanguageEngine._cache_mtime = mtime
                LanguageEngine._cache_data = data
            return data
        except Exception:
            return {}

    def normalize_keep_domains(self, text: str) -> str:
        if not text:
            return ""
        t = text.lower().strip()
        t = unicodedata.normalize("NFD", t)
        t = "".join(c for c in t if unicodedata.category(c) != "Mn")
        t = re.sub(r"[^\w\s./:-]", " ", t)
        return " ".join(t.split())

    def apply_typos_and_glossary(self, text: str) -> str:
        rules = self.load_rules()
        typo_map = rules.get("typo_map", {})
        out = f" {text} "
        # Reemplazos multipalabra primero
        for wrong, right in sorted(typo_map.items(), key=lambda x: len(x[0]), reverse=True):
            pat = rf"\b{re.escape(wrong)}\b"
            out = re.sub(pat, right, out)

        glossary = [normalize_text(g) for g in rules.get("whisper_glossary", []) if normalize_text(g)]
        single_terms = [g for g in glossary if " " not in g and len(g) >= 5]
        words = out.strip().split()
        fixed_words = []
        for idx, w in enumerate(words):
            # Proteger dominios (ej. wikipedia.org)
            if "." in w:
                fixed_words.append(w)
                continue
            replaced = w
            if len(w) >= 5 and w not in single_terms:
                best_g = None
                best_s = 0.0
                for g in single_terms:
                    if abs(len(w) - len(g)) <= 2:
                        s = sequence_score(w, g)
                        if s > best_s:
                            best_s = s
                            best_g = g
                if best_g and best_s >= 0.84:
                    replaced = best_g
            fixed_words.append(replaced)

        return " ".join(fixed_words)

    def strip_lead_ins(self, text: str) -> str:
        lead_ins = sorted(self.load_rules().get("lead_ins", []), key=len, reverse=True)
        changed = True
        cur = text.strip()
        while changed:
            changed = False
            for phrase in lead_ins:
                p = normalize_text(phrase)
                if cur == p:
                    return ""
                if cur.startswith(p + " "):
                    cur = cur[len(p):].strip()
                    changed = True
        return cur

    def preprocess(self, raw_text: str) -> tuple[str, str]:
        """Devuelve (texto_para_web_con_dominios, texto_normalizado_general)."""
        web_norm = self.normalize_keep_domains(raw_text)
        web_fixed = self.strip_lead_ins(self.apply_typos_and_glossary(web_norm))
        gen_fixed = normalize_text(web_fixed)
        return web_fixed, gen_fixed

    def is_local_target(self, text: str) -> bool:
        hints = set(self.load_rules().get("intent_triggers", {}).get("local_hints", []))
        words = set(normalize_text(text).split())
        return bool(words & hints)

    def matches_trigger_group(self, text: str, group: str) -> str | None:
        triggers = sorted(
            self.load_rules().get("intent_triggers", {}).get(group, []),
            key=len,
            reverse=True,
        )
        norm = normalize_text(text)
        for trig in triggers:
            t = normalize_text(trig)
            if norm == t or norm.startswith(t + " "):
                return t
        return None
```

### voice\lexicon.py
```py
import re

from shared.matching import sequence_score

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
    "trabajar", "programa", "programar", "vuelve", "volver", "regresa", "abra",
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


def strip_lead_ins(norm_text: str) -> str:
    changed = True
    while changed:
        changed = False
        for phrase in LEAD_IN_PHRASES:
            if norm_text.startswith(phrase + " "):
                norm_text = norm_text[len(phrase):].strip()
                changed = True
    return norm_text


def detect_intent_and_rest(norm_text: str) -> tuple[str, list[str]]:
    cleaned = strip_lead_ins(norm_text)
    cleaned = re.sub(r"^(abre|busca|cierra)(?:la|lo|las|los)\b", r"\1", cleaned)
    words = cleaned.split()
    if not words:
        return "unknown", []

    first = words[0]
    if first not in (CLOSE_VERBS | SEARCH_VERBS | OPEN_VERBS):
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

### voice\tts_engine.py
```py
import os
import re
import subprocess
import tempfile
import winsound
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PIPER_EXE = BASE_DIR / "tools" / "piper" / "piper.exe"
PIPER_DIR = BASE_DIR / "tools" / "piper"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

CODE_LINE_RE = re.compile(
    r"^\s*(?:#|//|import\s+|from\s+\S+\s+import\s+|def\s+|class\s+|return\b|"
    r"print\s*\(|for\s+.+\s+in\s+|while\s+.+:|if\s+.+:|elif\s+.+:|else\s*:|"
    r"try\s*:|except\b|const\s+|let\s+|var\s+|function\s+|[a-zA-Z_]\w*\s*=\s*.+)"
)


def _clean_for_speech(text: str) -> str:
    t = re.sub(r"```[\s\S]*?```", " ", text or "")
    kept_lines = []
    for line in t.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.lower() in {"python", "javascript", "typescript", "bash", "json", "html", "sql"}:
            continue
        if CODE_LINE_RE.match(s) or s.endswith((";", "{", "}")):
            continue
        kept_lines.append(s)
    t = " ".join(kept_lines)
    t = re.sub(r"`([^`]+)`", r"\1", t)
    t = re.sub(r"[#*_~>|]+", " ", t)
    t = re.sub(r"^\s*\([^)]+\):\s*", "", t)
    return re.sub(r"\s+", " ", t).strip()


def split_sentences(text: str, max_chunk: int = 340) -> list[str]:
    """Limpia el texto y lo divide en frases para TTS."""
    clean = _clean_for_speech(text)
    if not clean:
        return []
    parts = re.split(r"(?<=[.!?])\s+", clean)
    chunks: list[str] = []
    buf = ""
    for p in parts:
        if len(buf) + len(p) + 1 <= max_chunk:
            buf = f"{buf} {p}".strip()
        else:
            if buf:
                chunks.append(buf)
            buf = p[:max_chunk]
    if buf:
        chunks.append(buf)
    return chunks

    

class TTSEngine:
    def __init__(self):
        self._stop_requested = False
        self._proc: subprocess.Popen | None = None
        self.piper_model = self._find_piper_model()

    def _find_piper_model(self) -> Path | None:
        if not PIPER_EXE.is_file() or not PIPER_DIR.is_dir():
            return None
        models = sorted(PIPER_DIR.glob("*.onnx"))
        return models[0] if models else None

    def stop(self) -> None:
        self._stop_requested = True
        try:
            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.terminate()
            except Exception:
                pass

    def speak(self, text: str) -> None:
        import time
        self._stop_requested = False
        chunks = split_sentences(text)
        if not chunks:
            return
        t0 = time.perf_counter()
        backend = "piper" if self.piper_model else "sapi"
        if self.piper_model:
            self._speak_piper(chunks)
        else:
            self._speak_sapi(chunks)
        print(f"[TIMING TTS] backend={backend} chunks={len(chunks)} total={time.perf_counter()-t0:.2f}s", flush=True)

    def _speak_piper(self, chunks: list[str]) -> None:
        for chunk in chunks:
            if self._stop_requested:
                break
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                wav_path = Path(tmp.name)
            try:
                self._proc = subprocess.Popen(
                    [str(PIPER_EXE), "--model", str(self.piper_model), "--output_file", str(wav_path)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=NO_WINDOW,
                )
                self._proc.communicate(input=chunk.encode("utf-8"), timeout=15)
                if not self._stop_requested and wav_path.is_file() and wav_path.stat().st_size > 44:
                    winsound.PlaySound(str(wav_path), winsound.SND_FILENAME)
            except Exception:
                pass
            finally:
                try:
                    wav_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _speak_sapi(self, chunks: list[str]) -> None:
        joined = "\n".join(chunks)
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = 1; "
            "foreach ($line in ($env:POS_TTS -split \"`n\")) { if ($line.Trim()) { $s.Speak($line) } }"
        )
        env = dict(os.environ)
        env["POS_TTS"] = joined
        try:
            self._proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", ps_script],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=NO_WINDOW,
            )
            self._proc.wait(timeout=60)
        except Exception:
            self.stop()
```

### voice\voice_listener.py
```py
import re
from pathlib import Path

from shared.json_utils import load_json
from shared.normalization import normalize_text
from tools.browser import BrowserTool
from voice.entity_resolver import (
    CONCEPT_SYNONYMS,
    apply_synonym as _apply_synonym,
    match_key as _match_key,
    resolve_context_or_preference,
    resolve_file_or_folder_search,
    resolve_open_entity,
    resolve_unknown_bare_mode,
)
from voice.language_engine import LanguageEngine
from voice.lexicon import (
    CLOSE_VERBS,
    CONTEXT_QUERIES,
    EXTENSION_KEYWORDS,
    FILLER_WORDS,
    LEAD_IN_PHRASES,
    MULTI_STEP_CONNECTORS,
    OPEN_VERBS,
    RAW_PATH_RE,
    SEARCH_VERBS,
    UNSAFE_OR_SYSTEM_TERMS,
    detect_intent_and_rest as _detect_intent_and_rest,
    strip_lead_ins as _strip_lead_ins,
)
from voice.web_intent_parser import parse_web_intent

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
COMMANDS_FILE = CONFIG_DIR / "commands.json"
SETTINGS_FILE = CONFIG_DIR / "settings.json"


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


def interpret_instruction(
    text: str,
    settings: dict | None = None,
    catalog: dict | None = None,
) -> dict | None:
    settings = settings or load_json(SETTINGS_FILE)
    catalog = catalog or load_json(COMMANDS_FILE)

    lang = LanguageEngine()
    web_stripped, stripped = lang.preprocess(text)

    if not stripped or (set(stripped.split()) & UNSAFE_OR_SYSTEM_TERMS):
        return None

    path_match = RAW_PATH_RE.search(text)
    if path_match:
        raw_p = path_match.group(1)
        p_obj = Path(raw_p)
        if p_obj.is_file() or (p_obj.suffix and not p_obj.is_dir()):
            return {"intent": "step", "step": {"action": "open_file", "path": raw_p}}
        return {"intent": "step", "step": {"action": "open_folder", "path": raw_p}}

    if lang.matches_trigger_group(stripped, "repeat"):
        return {"intent": "context", "target_type": "repeat_last"}

    if re.search(
        r"^(?:guarda|pasa|copia|manda|abre)\s+(?:ese|el|este)?\s*(?:codigo|script|bloque)\b"
        r"|^(?:guarda|pasa)\b.*\b(?:visual studio|vscode|vs code)\b",
        stripped,
    ):
        m_name = re.search(r"\bcomo\s+([a-z0-9_.-]+\.[a-z0-9]+)\b", web_stripped)
        step_save = {"action": "save_code"}
        if m_name:
            step_save["filename"] = m_name.group(1)
        return {"intent": "step", "step": step_save}

    if re.search(
        r"^(?:ejecuta|corre|lanza|prueba)\s+(?:el\s+)?(?:ultimo\s+)?(?:script|codigo)(?:\s+(?:guardado|anterior|de\s+python))?$",
        stripped,
    ):
        return {"intent": "step", "step": {"action": "run_workspace_script"}}

    web_intent = parse_web_intent(web_stripped, settings, normalize_text)
    if web_intent:
        return web_intent

    padded = f" {stripped} "
    if any(conn in padded for conn in MULTI_STEP_CONNECTORS) and len(stripped.split()) >= 4:
        return None

    if stripped in {"cierra lo que abriste", "libera recursos", "limpia memoria", "modo ligero", "cierra todo lo abierto"}:
        return {"intent": "step", "step": {"action": "cleanup_resources", "mode": "all"}}

    if stripped in {"cierra la ultima ventana", "cierra lo anterior", "ya termine"}:
        return {"intent": "step", "step": {"action": "cleanup_resources", "mode": "last"}}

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
            return {"intent": "step", "step": {"action": "open_browser", "profile": matched_prof["directory"]}}

    command_id = recognize_command(text, catalog=catalog)
    if command_id:
        return {"intent": "command", "command_id": command_id}

    if stripped in CONCEPT_SYNONYMS:
        mapped = CONCEPT_SYNONYMS[stripped]
        if mapped in catalog.get("commands", {}):
            return {"intent": "command", "command_id": mapped}

    normalized = normalize_text(text)
    mode, remaining = _detect_intent_and_rest(normalized)
    if not remaining:
        return None

    if mode == "unknown":
        mode, direct_cmd = resolve_unknown_bare_mode(remaining, settings, catalog)
        if direct_cmd:
            return direct_cmd
        if mode == "unknown":
            return None

    raw_entity = " ".join(w for w in remaining if w not in FILLER_WORDS).strip()

    ctx_or_pref = resolve_context_or_preference(mode, remaining, raw_entity, settings)
    if ctx_or_pref:
        return ctx_or_pref

    if not raw_entity:
        return None

    mapped_entity = _apply_synonym(raw_entity)

    if mode == "close":
        proc_target = _match_key(raw_entity, settings.get("processes", {})) or mapped_entity
        return {"intent": "step", "step": {"action": "close_process", "target": proc_target}}

    if mode == "open":
        resolved_open = resolve_open_entity(raw_entity, mapped_entity, settings, catalog)
        if resolved_open:
            return resolved_open

    return resolve_file_or_folder_search(mode, remaining, stripped)
```

### voice\web_intent_parser.py
```py
import re
from shared.matching import sequence_score
from tools.browser import BrowserTool
from tools.web_tools import WebTools
from voice.language_engine import LanguageEngine

WEB_VERBS = (
    "busca", "buscame", "consulta", "investiga", "averigua",
    "explicame", "dime", "pregunta", "preguntale", "preguntar",
    "abre", "entra", "cierra",
)


def _fix_leading_typo(text: str) -> str:
    words = text.split()
    if not words:
        return text
    first = words[0]
    if first in WEB_VERBS or first in {"dame", "dale", "haz", "hazme", "pon", "crea"}:
        return text
    best_v, best_s = None, 0.0
    for v in WEB_VERBS:
        s = sequence_score(first, v)
        if s > best_s:
            best_s, best_v = s, v
    if best_v and best_s >= 0.72:
        words[0] = best_v
    return " ".join(words)


def _fuzzy_match_site(candidate: str, web_sites: dict, normalize_fn) -> str | None:
    cand = normalize_fn(candidate)
    if not cand or len(cand) < 2:
        return None
    best_site, best_score = None, 0.0
    for s_key, s_cfg in web_sites.items():
        for raw_name in [s_key, *s_cfg.get("aliases", [])]:
            name_norm = normalize_fn(raw_name)
            if cand == name_norm:
                return s_key
            score = sequence_score(cand, name_norm)
            if len(cand) >= 4 and abs(len(cand) - len(name_norm)) <= 1 and score >= 0.65:
                if sorted(cand) == sorted(name_norm):
                    score = max(score, 0.92)
            if score > best_score:
                best_score, best_site = score, s_key
    return best_site if best_score >= 0.76 else None


def _extract_profile_anywhere(text_seg: str, settings: dict) -> tuple[str, str]:
    m = re.search(
        r"\s*(?:(?:entres|entra|ve|abre|usa)\s+a\s+|(?:desde|con|en|usando)\s+)?(?:el\s+|la\s+|mi\s+)?perfi[a-z]*(?:\s+(?:de|del|para|e))?\s+([a-z0-9._-]+)(?:\s+y\b)?",
        text_seg,
    )
    if not m:
        return text_seg.strip(), ""
    matched = BrowserTool(settings).find_profile(m.group(1).strip())
    if matched:
        cleaned = (text_seg[: m.start()] + " " + text_seg[m.end() :]).strip()
        cleaned = re.sub(r"^(?:y|e)\s+", "", " ".join(cleaned.split())).strip()
        return cleaned, matched["directory"]
    return text_seg.strip(), ""


def parse_web_intent(stripped: str, settings: dict, normalize_fn) -> dict | None:
    lang = LanguageEngine()
    rules = lang.load_rules()
    defaults = rules.get("defaults", {})
    default_search_site = defaults.get("web_search_site", "google")

    # 1. Cierre de SOLO la pestaña abierta por el asistente vs TODO el perfil
    if lang.matches_trigger_group(stripped, "close_tab"):
        return {"intent": "step", "step": {"action": "close_tab"}}

    m_close_prof = re.match(
        r"^(?:cierra|cerrar|termina|mata|quita)\s+(?:(?:la\s+cuenta\s+de\s+google\s+(?:con|de)\s+)|(?:el\s+|la\s+ventan[a-z]*\s+de[l]?\s+)?)(?:el\s+|mi\s+)?perfi[a-z]*(?:\s+(?:de|del))?\s+([a-z0-9._-]+)$",
        stripped,
    )
    if m_close_prof:
        matched = BrowserTool(settings).find_profile(m_close_prof.group(1).strip())
        if matched:
            return {"intent": "step", "step": {"action": "close_profile", "profile": matched["directory"]}}

    # 2. Extraer perfil primero de cualquier parte y corregir verbo inicial
    clean_text, global_prof = _extract_profile_anywhere(stripped, settings)
    clean_text = _fix_leading_typo(clean_text)
    prof_extra = {"profile": global_prof} if global_prof else {}

    web_sites = WebTools(settings).load_sites()
    site_names = sorted(
        {normalize_fn(n) for k, cfg in web_sites.items() for n in [k, *cfg.get("aliases", [])] if normalize_fn(n)},
        key=len,
        reverse=True,
    )

    # 3. Acción sobre página abierta o lectura de página
    m_page_act = re.match(r"^(?:en\s+(?:esta|la)\s+pagina\s+|en\s+la\s+web\s+)(.+)$", clean_text)
    if m_page_act:
        return {"intent": "step", "step": {"action": "web_act", "goal": m_page_act.group(1).strip(), **prof_extra}}
    if clean_text in {"lee esta pagina", "resumeme esta pagina", "que dice esta pagina", "resume la pagina"}:
        return {"intent": "step", "step": {"action": "web_act", "goal": "leer y resumir página", "mode": "read_page", **prof_extra}}

    # 4. Seguimientos de profundización ("no te limites a eso", "profundiza", "busca mas informacion")
    if lang.matches_trigger_group(clean_text, "web_followup"):
        return {"intent": "context", "target_type": "ask_last_site", "prompt": clean_text}

    # 5. "... segun <sitio>"
    m_segun = re.match(
        r"^(?:(?:busca|buscame|consulta|investiga|averigua|explicame|dime|pregunta|preguntale)\s+(?:sobre\s+)?)?(.+?)\s+segun\s+(\S+)$",
        clean_text,
    )
    if m_segun:
        matched_site = _fuzzy_match_site(m_segun.group(2), web_sites, normalize_fn)
        if matched_site:
            return {"intent": "step", "step": {"action": "open_web", "site": matched_site, "prompt": m_segun.group(1).strip(), **prof_extra}}

    # 6. Dominio explícito ("entra a wikipedia.org y busca inteligencia artificial")
    m_domain = re.match(
        r"^(?:abre|entra\s+a|ve\s+a|navega\s+a)\s+([a-z0-9-]+\.[a-z]{2,}(?:/\S*)?)(?:\s+(?:y\s+)?(.+))?$",
        clean_text,
    )
    if m_domain:
        url = f"https://{m_domain.group(1).strip()}"
        tail = (m_domain.group(2) or "").strip()
        if tail:
            return {"intent": "step", "step": {"action": "web_act", "url": url, "goal": tail, "prompt": tail, **prof_extra}}
        return {"intent": "step", "step": {"action": "open_web", "url": url, **prof_extra}}

    if site_names:
        sites_pat = "|".join(re.escape(n) for n in site_names)

        # 7. "preguntale/dile/consulta [a] <ia> <texto>"
        m_ask = re.match(r"^(?:pregunta|preguntale|dile|consulta|preguntar)\s+(?:a\s+)?(\S+)(?:\s+(?:sobre|que))?\s+(.+)$", clean_text)
        if m_ask:
            cand = m_ask.group(1)
            if cand in {"ia", "asistente"}:
                cand = defaults.get("web_ai_site", "chatgpt")
            matched_site = _fuzzy_match_site(cand, web_sites, normalize_fn)
            if matched_site:
                return {"intent": "step", "step": {"action": "open_web", "site": matched_site, "prompt": m_ask.group(2).strip(), **prof_extra}}

        # 8. "busca/consulta/investiga <X> en <sitio>" o "en <sitio> <X>"
        m_ws = re.match(
            rf"^(?:busca|buscame|consulta|investiga|averigua|pon|ponme|ver)\s+(.+?)\s+en\s+({sites_pat})(?:\s+(.+))?$",
            clean_text,
        ) or re.match(
            rf"^(?:busca|buscame|consulta|investiga|averigua)\s+en\s+({sites_pat})\s+(.+)$",
            clean_text,
        )
        if m_ws:
            g1, g2 = m_ws.group(1).strip(), m_ws.group(2).strip()
            site_q, raw_q = (g1, g2) if g1 in site_names else (g2, f"{g1} {m_ws.group(3) or ''}".strip())
            return {"intent": "step", "step": {"action": "open_web", "site": site_q, "query": raw_q, "read_result": True, **prof_extra}}

        # 8.5 Fuzzy sitio ("busca en goglge...", "busca ... en chagpt")
        m_ws_fuzzy = re.match(r"^(?:busca|buscame|consulta|investiga|averigua)\s+en\s+(\S+)\s+(.+)$", clean_text)
        if m_ws_fuzzy:
            matched_site = _fuzzy_match_site(m_ws_fuzzy.group(1), web_sites, normalize_fn)
            if matched_site:
                return {"intent": "step", "step": {"action": "open_web", "site": matched_site, "query": m_ws_fuzzy.group(2).strip(), "read_result": True, **prof_extra}}
        m_ws_fuzzy_tail = re.match(r"^(?:busca|buscame|consulta|investiga|averigua|pon|ponme|ver)\s+(.+?)\s+en\s+(\S+)$", clean_text)
        if m_ws_fuzzy_tail:
            matched_site = _fuzzy_match_site(m_ws_fuzzy_tail.group(2), web_sites, normalize_fn)
            if matched_site:
                return {"intent": "step", "step": {"action": "open_web", "site": matched_site, "query": m_ws_fuzzy_tail.group(1).strip(), "read_result": True, **prof_extra}}

        # 9. "abre <sitio> [y preguntale/busca Y]"
        m_open_site = re.match(rf"^(?:abre|inicia|entra\s+a)\s+({sites_pat})(.*)$", clean_text)
        if m_open_site:
            site_q = m_open_site.group(1)
            rest_s = m_open_site.group(2).strip()
            prompt_txt = ""
            m_tail = re.search(r"^(?:y\s+)?(?:pregunta|preguntale|busca|buscame|dile|escribe)(?:\s+que)?\s+(.+)$", rest_s)
            if m_tail:
                prompt_txt = m_tail.group(1).strip()
            step = {"action": "open_web", "site": site_q, **prof_extra}
            if prompt_txt:
                step["prompt"] = prompt_txt
            return {"intent": "step", "step": step}

    # 10. Seguimiento directo ("preguntale que es docker")
    m_followup = re.match(r"^(?:pregunta|preguntale|dile|busca\s+ahi)(?!\s+a\s+)(?:\s+que)?\s+(.+)$", clean_text)
    if m_followup:
        return {"intent": "context", "target_type": "ask_last_site", "prompt": m_followup.group(1).strip()}
    
    # 11. Pregunta/investigación abierta SIN nombrar sitio -> Google por defecto (si NO habla de archivos locales)
    if not lang.is_local_target(clean_text):
        trig_inv = lang.matches_trigger_group(clean_text, "web_investigate")
        trig_exp = lang.matches_trigger_group(clean_text, "web_explain")
        if trig_inv or trig_exp:
            # Si empezó con "consulta / averigua / investiga", quita solo ese verbo introductorio; si empezó con "que es / como funciona", déjalo entero
            query_q = clean_text
            if trig_inv and trig_inv in {"investiga", "investiga bien", "averigua", "consulta", "comprueba", "verifica", "examina", "analiza", "indaga", "quiero saber"}:
                query_q = clean_text[len(trig_inv):].strip() or clean_text
            elif trig_exp and trig_exp in {"explicame", "dime", "hablame de"}:
                query_q = clean_text[len(trig_exp):].strip() or clean_text
            return {
                "intent": "step",
                "step": {"action": "open_web", "site": default_search_site, "query": query_q, "read_result": True, **prof_extra},
            }

    return None
```

