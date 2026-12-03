import json
import threading
from pathlib import Path
from shared.normalization import normalize_search_text
from shared.matching import sequence_score
from shared.json_utils import load_json


class FileFinder:
    _cache_lock = threading.Lock()
    _cache: dict[tuple[str, str], dict] = {}

    def __init__(self):
        self.base_dir = Path(__file__).resolve().parent.parent
        self.paths_file = self.base_dir / "data" / "paths" / "paths.json"
        self.settings_file = self.base_dir / "config" / "settings.json"

    def _load_catalog_items(self) -> list[dict]:
        data = load_json(self.paths_file)
        return data.get("items", []) if data else []

    def _load_resource_roots(self) -> list[dict]:
        settings = load_json(self.settings_file)
        if not settings:
            return []

        roots = []
        for raw_path in settings.get("resources", {}).values():
            if not raw_path:
                continue
            folder = Path(raw_path).expanduser()
            if folder.is_dir():
                roots.append({
                    "name": folder.name,
                    "type": "folder",
                    "extension": "",
                    "path": str(folder.resolve()).replace("\\", "/"),
                })
        return roots

    def _get_indexed_entries(self) -> list[tuple[dict, str, str, str, str, str]]:
        paths_mtime = self.paths_file.stat().st_mtime if self.paths_file.is_file() else None
        settings_mtime = self.settings_file.stat().st_mtime if self.settings_file.is_file() else None
        cache_key = (str(self.paths_file), str(self.settings_file))
        version = (paths_mtime, settings_mtime)

        with self._cache_lock:
            cached = self._cache.get(cache_key)
            if cached and cached["version"] == version:
                return cached["entries"]

        candidates = self._load_catalog_items()
        seen = {item.get("path", "") for item in candidates}
        for root_item in self._load_resource_roots():
            if root_item["path"] not in seen:
                candidates.append(root_item)
                seen.add(root_item["path"])

        entries: list[tuple[dict, str, str, str, str, str]] = []
        for item in candidates:
            name = item.get("name", "")
            item_type_val = item.get("type", "")
            ext_lower = (item.get("extension") or "").lower()
            path_str = item.get("path", "")

            base_name = Path(name).stem if item_type_val == "file" else name
            name_norm = normalize_search_text(base_name)
            full_norm = normalize_search_text(name)
            path_norm = normalize_search_text(path_str)

            entries.append((item, item_type_val, ext_lower, name_norm, full_norm, path_norm))

        with self._cache_lock:
            self._cache[cache_key] = {"version": version, "entries": entries}

        return entries

    def find(
        self,
        query: str,
        item_type: str | None = None,
        extension: str | None = None,
        limit: int = 5,
    ) -> list[dict]:
        normalized_query = normalize_search_text(query)
        if not normalized_query:
            return []

        query_tokens = normalized_query.split()
        q_len = len(normalized_query)
        normalized_ext = None
        if extension:
            normalized_ext = extension.lower() if extension.startswith(".") else f".{extension.lower()}"

        entries = self._get_indexed_entries()
        scored = []

        for item, itype, ext_lower, name_norm, full_norm, path_norm in entries:
            if item_type and itype != item_type:
                continue
            if normalized_ext and ext_lower != normalized_ext:
                continue

            score = 0.0
            if normalized_query == name_norm or normalized_query == full_norm:
                score = 1.0
            elif normalized_query in name_norm:
                score = 0.9
            elif all(tok in name_norm for tok in query_tokens):
                score = 0.85
            elif all(tok in path_norm for tok in query_tokens):
                score = 0.7
            elif name_norm:
                n_len = len(name_norm)
                if (2 * min(q_len, n_len) / (q_len + n_len)) >= 0.85:
                    ratio = sequence_score(normalized_query, name_norm)
                    if ratio >= 0.82:
                        score = ratio * 0.92

            if score >= 0.7:
                scored.append({**item, "score": round(score, 3)})

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]