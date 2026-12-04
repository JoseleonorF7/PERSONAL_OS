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