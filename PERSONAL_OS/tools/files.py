import os
from pathlib import Path
from tools.file_finder import FileFinder


class FileTool:
    def __init__(self, settings: dict | None = None):
        self.files = (settings or {}).get("files", {})
        self.finder = FileFinder()

    def open_configured_file(self, target: str) -> str:
        raw_path = self.files.get(target)
        if not raw_path:
            raise ValueError(f"No existe un archivo configurado: {target}")

        file_path = Path(raw_path).expanduser()
        if not file_path.is_file():
            raise FileNotFoundError(f"No se encontró el archivo: {file_path}")

        os.startfile(str(file_path))
        return f"Archivo abierto: {file_path}"

    def find_files(self, query: str, extension: str | None = None, limit: int = 5) -> list[dict]:
        return self.finder.find(
            query=query,
            item_type="file",
            extension=extension,
            limit=limit,
        )

    def open_by_query(self, query: str, extension: str | None = None) -> str:
        matches = self.find_files(query=query, extension=extension, limit=1)
        if not matches:
            raise FileNotFoundError(f"No se encontró el archivo: {query}")

        file_path = Path(matches[0]["path"])
        if not file_path.exists():
            raise FileNotFoundError(f"El archivo ya no existe: {file_path}")

        os.startfile(str(file_path))
        return f"Archivo abierto: {file_path}"