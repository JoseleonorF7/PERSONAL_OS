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