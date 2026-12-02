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