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