import os
import subprocess
import shutil
from pathlib import Path


class Launcher:
    def __init__(self, settings):
        self.resources = settings.get("resources", {})
        self.applications = settings.get("applications", {})

    def open_resource(self, target):
        path = self.resources.get(target)
        if not path:
            raise ValueError(f"No existe una ruta configurada: {target}")

        folder = Path(path).expanduser()
        if not folder.is_dir():
            raise FileNotFoundError(f"No se encontró la carpeta: {folder}")

        os.startfile(str(folder))
        return f"Carpeta abierta: {folder}"

    def open_app(self, target):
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
        subprocess.Popen([command], shell=use_shell)
        return f"Aplicación iniciada: {target}"

    def open_path(self, raw_path):
        target = Path(raw_path).expanduser()
        if not target.exists():
            raise FileNotFoundError(f"No se encontró la ruta: {target}")

        os.startfile(str(target))
        label = "Carpeta abierta" if target.is_dir() else "Archivo abierto"
        return f"{label}: {target}"