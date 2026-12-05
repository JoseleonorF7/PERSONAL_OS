import marshal
import threading
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

from shared.json_utils import load_json
from shared.normalization import normalize_search_text

_CACHE_SCHEMA_VERSION = 1


class FileFinder:
    _cache_lock = threading.Lock()
    _cache: dict[tuple[str, str], dict] = {}

    def __init__(self):
        self.base_dir = Path(__file__).resolve().parent.parent
        self.paths_file = self.base_dir / "data" / "paths" / "paths.json"
        self.settings_file = self.base_dir / "config" / "settings.json"

    def _disk_cache_file(self) -> Path:
        return self.paths_file.with_name(f".{self.paths_file.stem}_finder.cache")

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

    def _build_indexes(self, entries: list[tuple]) -> dict:
        len_buckets: dict[int, list[int]] = defaultdict(list)
        for idx, (_, _, _, name_norm, _, _) in enumerate(entries):
            n_len = len(name_norm)
            if n_len:
                len_buckets[n_len].append(idx)
        return {"entries": entries, "len_buckets": dict(len_buckets)}

    def _get_index_bundle(self) -> dict:
        paths_mtime = self.paths_file.stat().st_mtime if self.paths_file.is_file() else None
        settings_mtime = self.settings_file.stat().st_mtime if self.settings_file.is_file() else None
        cache_key = (str(self.paths_file), str(self.settings_file))
        version = (paths_mtime, settings_mtime)

        with self._cache_lock:
            cached = self._cache.get(cache_key)
            if cached and cached["version"] == version:
                return cached["bundle"]

        disk_cache = self._disk_cache_file()
        entries: list[tuple] | None = None
        if paths_mtime is not None and disk_cache.is_file():
            try:
                raw = marshal.loads(disk_cache.read_bytes())
                if isinstance(raw, tuple) and len(raw) == 3 and raw[0] == _CACHE_SCHEMA_VERSION and raw[1] == version:
                    entries = raw[2]
            except Exception:
                entries = None

        if entries is None:
            candidates = self._load_catalog_items()
            seen = {item.get("path", "") for item in candidates}
            for root_item in self._load_resource_roots():
                if root_item["path"] not in seen:
                    candidates.append(root_item)
                    seen.add(root_item["path"])

            entries = []
            for item in candidates:
                name = item.get("name", "")
                item_type_val = item.get("type", "")
                ext_lower = (item.get("extension") or "").lower()
                path_str = item.get("path", "")

                base_name = name.rsplit(".", 1)[0] if (item_type_val == "file" and "." in name) else name
                name_norm = normalize_search_text(base_name)
                full_norm = normalize_search_text(name)
                path_norm = normalize_search_text(path_str)

                entries.append((item, item_type_val, ext_lower, name_norm, full_norm, path_norm))

            if paths_mtime is not None:
                try:
                    disk_cache.write_bytes(marshal.dumps((_CACHE_SCHEMA_VERSION, version, entries), 4))
                except Exception:
                    pass

        bundle = self._build_indexes(entries)
        with self._cache_lock:
            self._cache[cache_key] = {"version": version, "bundle": bundle}

        return bundle

    def _candidate_ids(self, bundle: dict, query_tokens: list[str]) -> set[int] | None:
        long_tokens = [t for t in query_tokens if len(t) >= 3]
        if not long_tokens:
            return None  # consulta muy corta (<3 chars): escaneo directo

        t_name = bundle["trigrams_name"]
        t_path = bundle["trigrams_path"]

        path_sets = []
        for tok in long_tokens:
            for i in range(len(tok) - 2):
                s = t_path.get(tok[i : i + 3])
                if not s:
                    return set()
                path_sets.append(s)

        if not path_sets:
            return None
        path_sets.sort(key=len)
        matched = path_sets[0].copy()
        for s in path_sets[1:]:
            matched &= s
            if not matched:
                break

        # Unión con coincidencias por nombre en caso de que el nombre difiera de la carpeta
        name_sets = []
        for tok in long_tokens:
            for i in range(len(tok) - 2):
                s = t_name.get(tok[i : i + 3])
                if not s:
                    name_sets = []
                    break
                name_sets.append(s)
        if name_sets:
            name_sets.sort(key=len)
            n_hit = name_sets[0].copy()
            for s in name_sets[1:]:
                n_hit &= s
                if not n_hit:
                    break
            matched |= n_hit

        return matched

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

        bundle = self._get_index_bundle()
        entries = bundle["entries"]

        scored: list[dict] = []
        seen_idx: set[int] = set()

        for idx, (item, itype, ext_lower, name_norm, full_norm, path_norm) in enumerate(entries):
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

            if score >= 0.7:
                seen_idx.add(idx)
                scored.append({**item, "score": round(score, 3)})

        # Fallback difuso solo si faltan resultados y restringido por longitud
        if len(scored) < limit and q_len >= 3:
            min_len = max(1, int(q_len * 0.73))
            max_len = int(q_len * 1.37) + 1
            len_buckets = bundle["len_buckets"]

            for n_len in range(min_len, max_len):
                if (2 * min(q_len, n_len) / (q_len + n_len)) < 0.85:
                    continue
                for idx in len_buckets.get(n_len, ()):
                    if idx in seen_idx:
                        continue
                    item, itype, ext_lower, name_norm, _, _ = entries[idx]
                    if item_type and itype != item_type:
                        continue
                    if normalized_ext and ext_lower != normalized_ext:
                        continue
                    sm = SequenceMatcher(None, normalized_query, name_norm)
                    if sm.quick_ratio() >= 0.82:
                        ratio = sm.ratio()
                        if ratio >= 0.82:
                            scored.append({**item, "score": round(ratio * 0.92, 3)})

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]