import json
import logging
import os
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import OrderedDict
from pathlib import Path

from security.path_validator import PathValidator
from shared.normalization import normalize_search_text

logging.getLogger("pypdf").setLevel(logging.ERROR)

BASE_DIR = Path(__file__).resolve().parent.parent
PATHS_FILE = BASE_DIR / "data" / "paths" / "paths.json"
PERMISSIONS_FILE = BASE_DIR / "security" / "permissions.json"

TEXT_EXTENSIONS = {".txt", ".md", ".py", ".json", ".csv", ".log"}
SEARCHABLE_EXTENSIONS = TEXT_EXTENSIONS | {".docx", ".pdf"}
DOC_PRIORITY = {".txt": 0, ".md": 0, ".docx": 0, ".pdf": 1, ".csv": 2, ".py": 2, ".json": 2, ".log": 3}
EXCLUDED_DIR_PARTS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
INTERNAL_EXCLUDED_DIRS = [(BASE_DIR / "data").resolve(), (BASE_DIR / "logs").resolve()]
MAX_FILE_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_CACHE_FILE_BYTES = 512 * 1024  # 512 KB max para LRU en RAM
MAX_TEXT_CACHE_ITEMS = 128


class ContentSearchTool:
    _lock = threading.Lock()
    _candidates_mtime: float | None = None
    _candidates_cache: list[tuple[str, str, str, int, str]] = []
    _text_cache: "OrderedDict[tuple[str, float, int], str]" = OrderedDict()

    def __init__(self):
        self.path_validator = PathValidator(PERMISSIONS_FILE)
        self._allowed_prefixes = tuple(
            os.path.normcase(str(p)).rstrip("\\/") + os.sep for p in self.path_validator.allowed_roots
        )
        self._blocked_prefixes = tuple(
            os.path.normcase(str(p)).rstrip("\\/") + os.sep for p in self.path_validator.blocked_roots
        )
        self._internal_prefixes = tuple(
            os.path.normcase(str(p)).rstrip("\\/") + os.sep for p in INTERNAL_EXCLUDED_DIRS
        )

    def _is_fast_allowed(self, raw_path: str) -> bool:
        norm = os.path.normcase(os.path.normpath(raw_path))
        norm_slash = norm + os.sep
        if any(norm_slash.startswith(b) for b in self._blocked_prefixes):
            return False
        if any(norm_slash.startswith(ex) for ex in self._internal_prefixes):
            return False
        return any(norm_slash.startswith(a) for a in self._allowed_prefixes)

    def _get_candidates(self) -> list[tuple[str, str, str, int, str]]:
        if not PATHS_FILE.is_file():
            return []
        mtime = PATHS_FILE.stat().st_mtime
        with self._lock:
            if ContentSearchTool._candidates_mtime == mtime and ContentSearchTool._candidates_cache:
                return ContentSearchTool._candidates_cache

        items = json.loads(PATHS_FILE.read_text(encoding="utf-8")).get("items", [])
        candidates: list[tuple[str, str, str, int, str]] = []

        for it in items:
            if it.get("type") != "file":
                continue
            ext = (it.get("extension") or "").lower()
            if ext not in SEARCHABLE_EXTENSIONS:
                continue
            raw_path = it.get("path", "")
            if not raw_path or not self._is_fast_allowed(raw_path):
                continue
            parts_lower = {p.lower() for p in raw_path.replace("\\", "/").split("/")}
            if parts_lower & EXCLUDED_DIR_PARTS:
                continue

            prio = DOC_PRIORITY.get(ext, 9)
            path_norm = normalize_search_text(raw_path)
            candidates.append((raw_path, it.get("name", ""), ext, prio, path_norm))

        candidates.sort(key=lambda c: c[3])
        with self._lock:
            ContentSearchTool._candidates_mtime = mtime
            ContentSearchTool._candidates_cache = candidates
        return candidates

    def _extract_text(self, file_path: Path) -> str:
        ext = file_path.suffix.lower()
        try:
            st = file_path.stat()
            if not file_path.is_file() or st.st_size > MAX_FILE_BYTES * 5:
                return ""

            if ext in TEXT_EXTENSIONS:
                if st.st_size > MAX_FILE_BYTES:
                    return ""
                return file_path.read_text(encoding="utf-8", errors="ignore")

            if ext == ".docx":
                with zipfile.ZipFile(file_path) as zf:
                    if "word/document.xml" not in zf.namelist():
                        return ""
                    root = ET.fromstring(zf.read("word/document.xml"))
                    return " ".join(el.text for el in root.iter() if el.text)

            if ext == ".pdf":
                from pypdf import PdfReader
                reader = PdfReader(str(file_path), strict=False)
                return "\n".join((page.extract_text() or "") for page in reader.pages[:5])
        except Exception:
            return ""
        return ""

    def _get_normalized_content(self, file_path: Path) -> str:
        try:
            st = file_path.stat()
        except OSError:
            return ""

        key = (str(file_path), st.st_mtime, st.st_size)
        with self._lock:
            cached = self._text_cache.get(key)
            if cached is not None:
                self._text_cache.move_to_end(key)
                return cached

        raw_text = self._extract_text(file_path)
        if not raw_text:
            return ""
        norm_content = normalize_search_text(raw_text)

        if st.st_size <= MAX_CACHE_FILE_BYTES:
            with self._lock:
                self._text_cache[key] = norm_content
                while len(self._text_cache) > MAX_TEXT_CACHE_ITEMS:
                    self._text_cache.popitem(last=False)

        return norm_content

    def search(
        self,
        query: str,
        limit: int = 10,
        cancel_check=None,
        max_seconds: float = 8.0,
        extension: str | None = None,
    ) -> list[dict]:
        norm_q = normalize_search_text(query)
        if not norm_q:
            return []

        tokens = norm_q.split()
        norm_ext = None
        if extension:
            norm_ext = extension.lower() if extension.startswith(".") else f".{extension.lower()}"

        candidates = self._get_candidates()
        if norm_ext:
            candidates = [c for c in candidates if c[2] == norm_ext]

        # Priorizar archivos cuyo path ya contiene algún token de la búsqueda
        matching_path = [c for c in candidates if any(tok in c[4] for tok in tokens)]
        other_path = [c for c in candidates if not any(tok in c[4] for tok in tokens)]
        ordered = matching_path + other_path

        t0 = time.monotonic()
        results: list[dict] = []

        for raw_path, name, ext, _, _ in ordered:
            if cancel_check and cancel_check():
                break
            if (time.monotonic() - t0) > max_seconds:
                break

            if not self.path_validator.is_path_allowed(raw_path)[0]:
                continue

            norm_content = self._get_normalized_content(Path(raw_path))
            if not norm_content:
                continue

            if norm_q in norm_content or all(tok in norm_content for tok in tokens):
                idx = norm_content.find(tokens[0])
                start = max(0, idx - 40)
                snippet = norm_content[start : start + 140].strip()
                results.append({
                    "name": name,
                    "path": raw_path,
                    "extension": ext,
                    "snippet": snippet,
                })
                if len(results) >= limit:
                    break

        return results