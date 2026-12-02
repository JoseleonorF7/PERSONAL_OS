import os
import csv
import json
from datetime import datetime
from pathlib import Path
from tkinter import Tk, filedialog


class PathManager:
    def __init__(self):
        self.records = []
        self.source_folder = None
        self.extensions_filter = []
        self.base_dir = Path(__file__).resolve().parent.parent
        self.output_dir = self.base_dir / "data" / "paths"
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def scan_allowed_roots(self, permissions_file: Path | None = None) -> list[dict]:
        perm_path = permissions_file or (self.base_dir / "security" / "permissions.json")
        rules = json.loads(perm_path.read_text(encoding="utf-8"))
        roots = [Path(p).expanduser() for p in rules.get("allowed_root_paths", [])]
        ignored_dirs = {"node_modules", ".git", "__pycache__", ".venv", "venv", "$recycle.bin"}

        seen_paths: set[str] = set()
        self.records = []
        self.source_folder = "allowed_root_paths"
        self.extensions_filter = []

        for root in roots:
            if not root.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d.lower() not in ignored_dirs and not d.startswith(".")]
                current = Path(dirpath)
                for d in dirnames:
                    full = (current / d).resolve()
                    s_full = str(full).replace("\\", "/")
                    if s_full not in seen_paths:
                        seen_paths.add(s_full)
                        self.records.append({"name": d, "type": "folder", "extension": "", "path": s_full})
                for f in filenames:
                    full = (current / f).resolve()
                    s_full = str(full).replace("\\", "/")
                    if s_full not in seen_paths:
                        seen_paths.add(s_full)
                        self.records.append({
                            "name": f,
                            "type": "file",
                            "extension": full.suffix.lower(),
                            "path": s_full,
                        })
        return self.records
    
    def select_folder(self):
        root = Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        folder = filedialog.askdirectory(
            title="Seleccionar carpeta para escanear"
        )
        root.destroy()
        return Path(folder) if folder else None

    def _normalize_extensions(self, extensions):
        if not extensions:
            return set()
        normalized = set()
        for ext in extensions:
            clean = ext.strip().lower()
            if not clean:
                continue
            if not clean.startswith("."):
                clean = f".{clean}"
            normalized.add(clean)
        return normalized

    def _iter_entries(self, folder, recursive=True):
        try:
            entries = list(folder.iterdir())
        except (PermissionError, OSError):
            return

        for entry in entries:
            yield entry
            if recursive and entry.is_dir() and not entry.is_symlink():
                yield from self._iter_entries(entry, recursive=True)

    def scan(self, folder, recursive=True, extensions=None, include_folders=True):
        folder = Path(folder).expanduser()
        if not folder.is_dir():
            raise NotADirectoryError(f"Carpeta no válida: {folder}")

        self.source_folder = str(folder.resolve())
        normalized_exts = self._normalize_extensions(extensions)
        self.extensions_filter = sorted(normalized_exts)

        seen_paths = set()
        self.records = []

        for entry in self._iter_entries(folder, recursive=recursive):
            try:
                resolved = str(entry.resolve())
            except (PermissionError, OSError):
                continue

            if resolved in seen_paths:
                continue

            is_dir = entry.is_dir()
            if is_dir and (not include_folders or normalized_exts):
                continue

            ext = entry.suffix.lower() if not is_dir else ""
            if normalized_exts and ext not in normalized_exts:
                continue

            seen_paths.add(resolved)
            self.records.append({
                "name": entry.name,
                "type": "folder" if is_dir else "file",
                "extension": ext,
                "path": resolved.replace("\\", "/"),
            })

        return self.records

    def export_json(self, filename="paths.json"):
        output_file = self.output_dir / filename
        payload = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "source_folder": self.source_folder.replace("\\", "/") if self.source_folder else None,
            "extensions_filter": self.extensions_filter,
            "total": len(self.records),
            "items": self.records,
        }
        with open(output_file, "w", encoding="utf-8") as file:
            json.dump(payload, file, indent=4, ensure_ascii=False)
        return output_file

    def export_csv(self, filename="paths.csv"):
        output_file = self.output_dir / filename
        with open(output_file, "w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(
                file,
                fieldnames=["name", "type", "extension", "path"],
            )
            writer.writeheader()
            writer.writerows(self.records)
        return output_file


if __name__ == "__main__":
    manager = PathManager()
    selected = manager.select_folder()

    if not selected:
        print("Selección cancelada.")
    else:
        raw_exts = input(
            "Extensiones a filtrar separadas por coma (Enter para todo, ej: .py,.pdf,.docx): "
        ).strip()
        extensions = [e for e in raw_exts.split(",") if e.strip()] if raw_exts else None

        results = manager.scan(selected, recursive=True, extensions=extensions)
        json_path = manager.export_json()
        csv_path = manager.export_csv()

        print(f"Rutas encontradas: {len(results)}")
        print(f"JSON guardado en: {json_path}")
        print(f"CSV guardado en: {csv_path}")