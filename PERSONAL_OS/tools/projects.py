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