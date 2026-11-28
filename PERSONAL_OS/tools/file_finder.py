import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path


def normalize_search_text(text: str) -> str:
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^\w\s]", " ", text)
    text = text.replace("_", " ")
    return " ".join(text.split())


class FileFinder:
    def __init__(self):
        self.base_dir = Path(__file__).resolve().parent.parent
        self.paths_file = self.base_dir / "data" / "paths" / "paths.json"
        self.settings_file = self.base_dir / "config" / "settings.json"

    def _load_catalog_items(self) -> list[dict]:
        if self.paths_file.is_file():
            with open(self.paths_file, "r", encoding="utf-8") as file:
                data = json.load(file)
                return data.get("items", [])
        return []

    def _load_resource_roots(self) -> list[dict]:
        if not self.settings_file.is_file():
            return []

        with open(self.settings_file, "r", encoding="utf-8") as file:
            settings = json.load(file)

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
        normalized_ext = None
        if extension:
            normalized_ext = extension.lower() if extension.startswith(".") else f".{extension.lower()}"

        candidates = self._load_catalog_items()
        seen = {item["path"] for item in candidates}
        for root_item in self._load_resource_roots():
            if root_item["path"] not in seen:
                candidates.append(root_item)

        scored = []
        for item in candidates:
            if item_type and item.get("type") != item_type:
                continue
            if normalized_ext and item.get("extension", "").lower() != normalized_ext:
                continue

            name_norm = normalize_search_text(Path(item["name"]).stem if item.get("type") == "file" else item["name"])
            full_norm = normalize_search_text(item["name"])
            path_norm = normalize_search_text(item["path"])

            score = 0.0
            if normalized_query == name_norm or normalized_query == full_norm:
                score = 1.0
            elif normalized_query in name_norm:
                score = 0.9
            elif all(tok in name_norm for tok in query_tokens):
                score = 0.85
            elif all(tok in path_norm for tok in query_tokens):
                score = 0.7
            else:
                ratio = SequenceMatcher(None, normalized_query, name_norm).ratio()
                overlap = sum(1 for tok in query_tokens if tok in name_norm) / len(query_tokens)
                score = max(ratio * 0.75, overlap * 0.65)

            if score >= 0.45:
                scored.append({**item, "score": round(score, 3)})

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]