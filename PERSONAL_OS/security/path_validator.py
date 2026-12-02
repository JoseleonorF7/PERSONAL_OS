import json
from pathlib import Path


class PathValidator:
    def __init__(self, permissions_file: Path):
        with open(permissions_file, "r", encoding="utf-8") as file:
            self.rules = json.load(file)

        self.allowed_roots = [
            Path(p).expanduser().resolve()
            for p in self.rules.get("allowed_root_paths", [])
        ]
        self.blocked_roots = [
            Path(p).expanduser().resolve()
            for p in self.rules.get("blocked_system_paths", [])
        ]

    def is_path_allowed(self, raw_path: str) -> tuple[bool, str]:
        if not raw_path:
            return False, "Ruta vacía."

        try:
            resolved = Path(raw_path).expanduser().resolve()
        except OSError as error:
            return False, f"Ruta inválida: {error}"

        for blocked in self.blocked_roots:
            if resolved == blocked or resolved.is_relative_to(blocked):
                return False, f"Ruta bloqueada por seguridad del sistema: {resolved}"

        for allowed in self.allowed_roots:
            if resolved == allowed or resolved.is_relative_to(allowed):
                return True, "OK"

        return False, f"Ruta fuera de carpetas autorizadas: {resolved}"