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