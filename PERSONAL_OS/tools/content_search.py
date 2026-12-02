import json
import logging
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from security.path_validator import PathValidator
from tools.file_finder import normalize_search_text

logging.getLogger("pypdf").setLevel(logging.ERROR)

BASE_DIR = Path(__file__).resolve().parent.parent
PATHS_FILE = BASE_DIR / "data" / "paths" / "paths.json"
PERMISSIONS_FILE = BASE_DIR / "security" / "permissions.json"

TEXT_EXTENSIONS = {".txt", ".md", ".py", ".json", ".csv", ".log"}
DOC_PRIORITY = {".txt": 0, ".md": 0, ".docx": 0, ".pdf": 1, ".csv": 2, ".py": 2, ".json": 2, ".log": 3}
EXCLUDED_DIR_PARTS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
INTERNAL_EXCLUDED_DIRS = [(BASE_DIR / "data").resolve(), (BASE_DIR / "logs").resolve()]
MAX_FILE_BYTES = 2 * 1024 * 1024  # 2 MB


class ContentSearchTool:
    def __init__(self):
        self.path_validator = PathValidator(PERMISSIONS_FILE)

    def _extract_text(self, file_path: Path) -> str:
        ext = file_path.suffix.lower()
        try:
            if not file_path.is_file() or file_path.stat().st_size > MAX_FILE_BYTES * 5:
                return ""

            if ext in TEXT_EXTENSIONS:
                if file_path.stat().st_size > MAX_FILE_BYTES:
                    return ""
                return file_path.read_text(encoding="utf-8", errors="ignore")

            if ext == ".docx":
                with zipfile.ZipFile(file_path) as zf:
                    if "word/document.xml" not in zf.namelist():
                        return ""
                    root = ET.fromstring(zf.read("word/document.xml"))
                    return " ".join(el.text for el in root.iter() if el.text)

            if ext == ".pdf":
                try:
                    from pypdf import PdfReader

                    reader = PdfReader(str(file_path), strict=False)
                    return "\n".join((page.extract_text() or "") for page in reader.pages[:5])
                except Exception:
                    return ""
        except Exception:
            return ""
        return ""

    def search(
        self,
        query: str,
        limit: int = 10,
        cancel_check=None,
        max_seconds: float = 8.0,
        extension: str | None = None,
    ) -> list[dict]:
        norm_q = normalize_search_text(query)
        if not norm_q or not PATHS_FILE.is_file():
            return []

        tokens = norm_q.split()
        items = json.loads(PATHS_FILE.read_text(encoding="utf-8")).get("items", [])

        norm_ext = None
        if extension:
            norm_ext = extension.lower() if extension.startswith(".") else f".{extension.lower()}"

        def _is_searchable(it: dict) -> bool:
            if it.get("type") != "file":
                return False
            ext = it.get("extension", "").lower()
            if norm_ext:
                if ext != norm_ext:
                    return False
            elif ext not in (TEXT_EXTENSIONS | {".docx", ".pdf"}):
                return False
            p = Path(it.get("path", ""))
            if any(part.lower() in EXCLUDED_DIR_PARTS for part in p.parts):
                return False
            try:
                rp = p.resolve()
                if any(rp == ex or rp.is_relative_to(ex) for ex in INTERNAL_EXCLUDED_DIRS):
                    return False
            except OSError:
                return False
            return True

        candidates = [it for it in items if _is_searchable(it)]
        candidates.sort(
            key=lambda it: (
                0 if any(tok in normalize_search_text(it.get("path", "")) for tok in tokens) else 1,
                DOC_PRIORITY.get(it.get("extension", "").lower(), 9),
            )
        )

        t0 = time.monotonic()
        results: list[dict] = []

        for item in candidates:
            if cancel_check and cancel_check():
                break
            if (time.monotonic() - t0) > max_seconds:
                break

            raw_path = item.get("path", "")
            if not self.path_validator.is_path_allowed(raw_path)[0]:
                continue

            content = self._extract_text(Path(raw_path))
            if not content:
                continue

            norm_content = normalize_search_text(content)
            if norm_q in norm_content or all(tok in norm_content for tok in tokens):
                idx = norm_content.find(tokens[0])
                start = max(0, idx - 40)
                snippet = norm_content[start : start + 140].strip()
                results.append({
                    "name": item["name"],
                    "path": raw_path,
                    "extension": item.get("extension", ""),
                    "snippet": snippet,
                })
                if len(results) >= limit:
                    break

        return results