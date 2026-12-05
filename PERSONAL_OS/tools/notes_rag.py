import json
import marshal
import math
import os
import re
import threading
from collections import Counter, defaultdict
from pathlib import Path

from security.path_validator import PathValidator
from shared.normalization import normalize_text

BASE_DIR = Path(__file__).resolve().parent.parent
PATHS_FILE = BASE_DIR / "data" / "paths" / "paths.json"
SETTINGS_FILE = BASE_DIR / "config" / "settings.json"
PERMISSIONS_FILE = BASE_DIR / "security" / "permissions.json"

NOTE_EXTENSIONS = {".md", ".txt"}
EXCLUDED_DIR_PARTS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".obsidian"}
INTERNAL_EXCLUDED_DIRS = [(BASE_DIR / "data").resolve(), (BASE_DIR / "logs").resolve()]
MAX_NOTE_BYTES = 1024 * 1024  # 1 MB
_CACHE_VERSION = 1

STOPWORDS = {
    "a", "al", "algo", "anote", "apuntes", "busca", "como", "con", "cual", "cuando",
    "de", "del", "dice", "dicen", "donde", "el", "en", "es", "esa", "ese", "eso",
    "esta", "este", "esto", "hay", "la", "las", "lo", "los", "me", "mi", "mis",
    "notas", "obsidian", "para", "pero", "por", "que", "se", "segun", "sobre",
    "su", "sus", "tengo", "un", "una", "y", "ya",
}


def _tokenize(text: str) -> list[str]:
    return [w for w in normalize_text(text).split() if len(w) >= 2 and w not in STOPWORDS]


def _chunk_markdown(text: str, max_chars: int = 580) -> list[tuple[str, str]]:
    """Divide texto por encabezados Markdown y párrafos en fragmentos compactos."""
    chunks: list[tuple[str, str]] = []
    cur_heading = "General"
    buf: list[str] = []
    buf_len = 0

    def _flush():
        nonlocal buf, buf_len
        joined = "\n".join(buf).strip()
        if len(joined) >= 20:
            chunks.append((cur_heading, joined[:max_chars]))
        buf = []
        buf_len = 0

    for line in text.splitlines():
        s = line.strip()
        m_h = re.match(r"^#{1,4}\s+(.+)$", s)
        if m_h:
            _flush()
            cur_heading = m_h.group(1).strip()
            continue
        if not s:
            if buf_len >= max_chars * 0.65:
                _flush()
            continue
        if buf_len + len(s) + 1 > max_chars and buf:
            _flush()
        buf.append(s)
        buf_len += len(s) + 1

    _flush()
    return chunks


class NotesRAG:
    _lock = threading.Lock()
    _bundle_cache: dict[str, dict] = {}

    def __init__(
        self,
        paths_file: Path | None = None,
        permissions_file: Path | None = None,
        extra_dirs: list[Path] | None = None,
    ):
        self.paths_file = paths_file or PATHS_FILE
        self.permissions_file = permissions_file or PERMISSIONS_FILE
        self.extra_dirs = extra_dirs
        self.validator = PathValidator(self.permissions_file)
        self._allowed_prefixes = tuple(
            os.path.normcase(str(p)).rstrip("\\/") + os.sep for p in self.validator.allowed_roots
        )
        self._blocked_prefixes = tuple(
            os.path.normcase(str(p)).rstrip("\\/") + os.sep for p in self.validator.blocked_roots
        )
        self._internal_prefixes = tuple(
            os.path.normcase(str(p)).rstrip("\\/") + os.sep for p in INTERNAL_EXCLUDED_DIRS
        )

    def _disk_cache_file(self) -> Path:
        return self.paths_file.with_name(f".{self.paths_file.stem}_notes_rag.cache")

    def _is_fast_allowed(self, raw_path: str) -> bool:
        norm = os.path.normcase(os.path.normpath(raw_path)) + os.sep
        if any(norm.startswith(b) for b in self._blocked_prefixes):
            return False
        if any(norm.startswith(ex) for ex in self._internal_prefixes):
            return False
        return any(norm.startswith(a) for a in self._allowed_prefixes)

    def _collect_note_files(self) -> list[tuple[str, str]]:
        seen: set[str] = set()
        files: list[tuple[str, str]] = []

        if self.extra_dirs is not None:
            for d in self.extra_dirs:
                if not d.is_dir():
                    continue
                for root, dirs, names in os.walk(d):
                    dirs[:] = [x for x in dirs if x.lower() not in EXCLUDED_DIR_PARTS]
                    for name in names:
                        if Path(name).suffix.lower() not in NOTE_EXTENSIONS:
                            continue
                        fp = str((Path(root) / name).resolve()).replace("\\", "/")
                        if fp not in seen and self.validator.is_path_allowed(fp)[0]:
                            seen.add(fp)
                            files.append((fp, name))
            return files

        if self.paths_file.is_file():
            items = json.loads(self.paths_file.read_text(encoding="utf-8")).get("items", [])
            for it in items:
                if it.get("type") != "file":
                    continue
                if (it.get("extension") or "").lower() not in NOTE_EXTENSIONS:
                    continue
                raw_path = it.get("path", "")
                if not raw_path or raw_path in seen:
                    continue
                parts_lower = {p.lower() for p in raw_path.replace("\\", "/").split("/")}
                if parts_lower & EXCLUDED_DIR_PARTS:
                    continue
                if not self._is_fast_allowed(raw_path):
                    continue
                seen.add(raw_path)
                files.append((raw_path, it.get("name", Path(raw_path).name)))

        if SETTINGS_FILE.is_file():
            try:
                cfg = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
                for raw_dir in cfg.get("notes_dirs", []):
                    d = Path(raw_dir).expanduser()
                    if not d.is_dir():
                        continue
                    for root, dirs, names in os.walk(d):
                        dirs[:] = [x for x in dirs if x.lower() not in EXCLUDED_DIR_PARTS]
                        for name in names:
                            if Path(name).suffix.lower() not in NOTE_EXTENSIONS:
                                continue
                            fp = str((Path(root) / name).resolve()).replace("\\", "/")
                            if fp not in seen and self.validator.is_path_allowed(fp)[0]:
                                seen.add(fp)
                                files.append((fp, name))
            except Exception:
                pass

        return files

    def _build_bundle(self) -> dict:
        note_files = self._collect_note_files()
        chunks: list[tuple[str, str, str, str, list[str], list[str]]] = []
        df: dict[str, int] = defaultdict(int)
        total_len = 0

        for raw_path, name in note_files:
            p = Path(raw_path)
            try:
                if not p.is_file() or p.stat().st_size > MAX_NOTE_BYTES:
                    continue
                content = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue

            title_tokens = _tokenize(Path(name).stem)
            for heading, chunk_text in _chunk_markdown(content):
                toks = _tokenize(f"{heading} {chunk_text}")
                if not toks:
                    continue
                chunks.append((raw_path, name, heading, chunk_text, toks, title_tokens))
                total_len += len(toks)
                for t in set(toks):
                    df[t] += 1

        n_docs = len(chunks)
        avgdl = (total_len / n_docs) if n_docs else 1.0
        return {"chunks": chunks, "df": dict(df), "n_docs": n_docs, "avgdl": avgdl}

    def _get_bundle(self) -> dict:
        mtime = self.paths_file.stat().st_mtime if (self.extra_dirs is None and self.paths_file.is_file()) else None
        cache_key = f"{self.paths_file}:{bool(self.extra_dirs)}"

        with self._lock:
            cached = self._bundle_cache.get(cache_key)
            if cached and cached["mtime"] == mtime and self.extra_dirs is None:
                return cached["bundle"]

        disk_cache = self._disk_cache_file()
        bundle = None
        if self.extra_dirs is None and mtime is not None and disk_cache.is_file():
            try:
                raw = marshal.loads(disk_cache.read_bytes())
                if isinstance(raw, tuple) and len(raw) == 3 and raw[0] == _CACHE_VERSION and raw[1] == mtime:
                    bundle = raw[2]
            except Exception:
                bundle = None

        if bundle is None:
            bundle = self._build_bundle()
            if self.extra_dirs is None and mtime is not None:
                try:
                    disk_cache.write_bytes(marshal.dumps((_CACHE_VERSION, mtime, bundle), 4))
                except Exception:
                    pass

        if self.extra_dirs is None:
            with self._lock:
                self._bundle_cache[cache_key] = {"mtime": mtime, "bundle": bundle}

        return bundle

    def search(self, query: str, top_k: int = 3) -> list[dict]:
        q_tokens = _tokenize(query)
        if not q_tokens:
            return []

        bundle = self._get_bundle()
        chunks = bundle["chunks"]
        n_docs = bundle["n_docs"]
        if not n_docs:
            return []

        df = bundle["df"]
        avgdl = bundle["avgdl"]
        k1 = 1.5
        b = 0.75
        q_set = set(q_tokens)

        scored: list[tuple[float, dict]] = []
        for raw_path, name, heading, text, toks, title_toks in chunks:
            if not (q_set & (set(toks) | set(title_toks))):
                continue

            tf = Counter(toks)
            dl = len(toks)
            score = 0.0
            for qt in q_set:
                f = tf.get(qt, 0)
                if f > 0:
                    n_qi = df.get(qt, 0)
                    idf = math.log(1.0 + (n_docs - n_qi + 0.5) / (n_qi + 0.5))
                    denom = f + k1 * (1.0 - b + b * (dl / avgdl))
                    score += idf * ((f * (k1 + 1.0)) / denom)

            if any(qt in title_toks for qt in q_set):
                score += 1.2

            if score > 0:
                scored.append((score, {
                    "path": raw_path,
                    "name": name,
                    "heading": heading,
                    "text": text,
                    "score": round(score, 3),
                }))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored[:top_k]]