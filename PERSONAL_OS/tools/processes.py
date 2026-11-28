import re
import subprocess
import unicodedata

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

DEFAULT_PROCESS_MAP = {
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "edge": "msedge.exe",
    "firefox": "firefox.exe",
    "obsidian": "Obsidian.exe",
    "vscode": "Code.exe",
    "vs code": "Code.exe",
    "visual studio code": "Code.exe",
    "spotify": "Spotify.exe",
    "discord": "Discord.exe",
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

    def _resolve_image_name(self, target: str) -> str:
        norm = _normalize(target)
        if norm in self.custom_processes:
            return self.custom_processes[norm]
        if norm in DEFAULT_PROCESS_MAP:
            return DEFAULT_PROCESS_MAP[norm]
        return target if target.lower().endswith(".exe") else f"{norm}.exe"

    def is_running(self, image_name: str) -> bool:
        result = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {image_name}", "/NH"],
            capture_output=True,
            text=True,
            creationflags=NO_WINDOW,
        )
        return image_name.lower() in result.stdout.lower()

    def close_process(self, target: str) -> str:
        image_name = self._resolve_image_name(target)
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