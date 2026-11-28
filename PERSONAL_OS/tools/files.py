import os
from pathlib import Path
from tools.file_finder import FileFinder


class FileTool:
    def __init__(self):
        self.finder = FileFinder()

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