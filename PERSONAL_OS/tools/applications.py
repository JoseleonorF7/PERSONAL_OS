import os
import shutil
import subprocess
import sys
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ApplicationTool:
    def __init__(self, settings: dict):
        self.applications = settings.get("applications", {})
        self.scripts = settings.get("scripts", {})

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