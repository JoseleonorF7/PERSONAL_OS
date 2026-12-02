import json
import os
import re
import unicodedata
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
APPS_INDEX_FILE = BASE_DIR / "data" / "paths" / "apps_index.json"
SETTINGS_FILE = BASE_DIR / "config" / "settings.json"

SKIP_KEYWORDS = ("uninstall", "desinstalar", "readme", "leeme", "manual", "ayuda", "help")
PATHS_INDEX_FILE = BASE_DIR / "data" / "paths" / "paths.json"
PERMISSIONS_FILE = BASE_DIR / "security" / "permissions.json"
SKIP_EXE_KEYWORDS = (
    "uninstall", "unins", "setup", "install", "updater", "update",
    "crash", "redist", "vcredist", "dxsetup", "dotnet", "helper",
)

def normalize_app_name(text: str) -> str:
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^\w\s]", " ", text).replace("_", " ")
    return " ".join(text.split())

def get_portable_exe_roots(permissions_file: Path | None = None) -> list[Path]:
    perm_path = permissions_file or PERMISSIONS_FILE
    if not perm_path.is_file():
        return []
    try:
        rules = json.loads(perm_path.read_text(encoding="utf-8"))
    except Exception:
        return []

    roots: list[Path] = []
    for raw in rules.get("portable_exe_roots", []):
        try:
            p = Path(raw).expanduser().resolve()
            if p.is_dir():
                roots.append(p)
        except OSError:
            continue
    return roots

def get_allowed_shortcut_roots() -> list[Path]:
    candidates = [
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path.home() / "Desktop",
        Path(os.environ.get("PUBLIC", "C:/Users/Public")) / "Desktop",
    ]
    roots = []
    for p in candidates:
        try:
            if p.is_dir():
                roots.append(p.resolve())
        except OSError:
            continue
    return roots


class AppDiscoverer:
    _mem_mtime: float | None = None
    _mem_items: list[dict] = []
    
    def __init__(self, index_file: Path | None = None):
        self.index_file = index_file or APPS_INDEX_FILE
        self.index_file.parent.mkdir(parents=True, exist_ok=True)
        
    def _scan_portable_exes(self) -> list[dict]:
        if not PATHS_INDEX_FILE.is_file():
            return []
        portable_roots = get_portable_exe_roots()
        if not portable_roots:
            return []

        from security.path_validator import PathValidator
        pv = PathValidator(PERMISSIONS_FILE)

        try:
            items_raw = json.loads(PATHS_INDEX_FILE.read_text(encoding="utf-8")).get("items", [])
        except Exception:
            return []

        items: list[dict] = []
        for entry in items_raw:
            if entry.get("type") != "file" or entry.get("extension", "").lower() != ".exe":
                continue
            raw_path = entry.get("path", "")
            try:
                exe_path = Path(raw_path).resolve()
            except OSError:
                continue
            if not exe_path.is_file() or not pv.is_path_allowed(str(exe_path))[0]:
                continue
            if not any(exe_path.is_relative_to(r) for r in portable_roots):
                continue

            stem = exe_path.stem
            norm = normalize_app_name(stem)
            if not norm or any(bad in norm for bad in SKIP_KEYWORDS + SKIP_EXE_KEYWORDS):
                continue

            items.append({
                "name": stem,
                "norm_name": norm,
                "kind": "portable_exe",
                "source": "Portable",
                "target": str(exe_path).replace("\\", "/"),
            })
        return items
    
    
    def _scan_uwp_apps(self) -> list[dict]:
        import subprocess

        cmd = [
            "powershell", "-NoProfile", "-Command",
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress",
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=8)
            if res.returncode != 0 or not res.stdout.strip():
                return []
            data = json.loads(res.stdout)
            if isinstance(data, dict):
                data = [data]
        except Exception:
            return []

        items = []
        for entry in data:
            name = str(entry.get("Name", "")).strip()
            appid = str(entry.get("AppID", "")).strip()
            norm = normalize_app_name(name)
            if not name or not appid or not norm or any(bad in norm for bad in SKIP_KEYWORDS):
                continue
            items.append({
                "name": name,
                "norm_name": norm,
                "kind": "uwp",
                "source": "StartApps",
                "target": appid,
            })
        return items
    
    def _scan_shortcuts(self) -> list[dict]:
        items: list[dict] = []
        for root in get_allowed_shortcut_roots():
            for dirpath, _, filenames in os.walk(root):
                for fname in filenames:
                    ext = Path(fname).suffix.lower()
                    if ext not in {".lnk", ".url"}:
                        continue
                    stem = Path(fname).stem
                    norm = normalize_app_name(stem)
                    if not norm or any(bad in norm for bad in SKIP_KEYWORDS):
                        continue
                    full_path = str((Path(dirpath) / fname).resolve()).replace("\\", "/")
                    items.append({
                        "name": stem,
                        "norm_name": norm,
                        "kind": "shortcut",
                        "source": root.name,
                        "target": full_path,
                    })
        return items

    def _scan_steam_games(self) -> list[dict]:
        items: list[dict] = []
        steam_dirs = [
            Path("C:/Program Files (x86)/Steam/steamapps"),
            Path("C:/Program Files/Steam/steamapps"),
        ]
        for steamapps in steam_dirs:
            if not steamapps.is_dir():
                continue
            for acf in steamapps.glob("appmanifest_*.acf"):
                try:
                    content = acf.read_text(encoding="utf-8", errors="ignore")
                    appid_m = re.search(r'"appid"\s+"(\d+)"', content)
                    name_m = re.search(r'"name"\s+"([^"]+)"', content)
                    if not (appid_m and name_m):
                        continue
                    game_name = name_m.group(1).strip()
                    norm = normalize_app_name(game_name)
                    if not norm or "steamworks" in norm or "proton" in norm:
                        continue
                    items.append({
                        "name": game_name,
                        "norm_name": norm,
                        "kind": "steam",
                        "source": "Steam",
                        "target": f"steam://rungameid/{appid_m.group(1)}",
                    })
                except OSError:
                    continue
        return items

    def _scan_configured_apps(self) -> list[dict]:
        if not SETTINGS_FILE.is_file():
            return []
        settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        items = []
        for key in settings.get("applications", {}):
            items.append({
                "name": key,
                "norm_name": normalize_app_name(key),
                "kind": "configured",
                "source": "settings.json",
                "target": key,
            })
        return items

    def build_index(self) -> dict:
        raw_items = (
            self._scan_configured_apps()
            + self._scan_steam_games()
            + self._scan_shortcuts()
            + self._scan_uwp_apps()
            + self._scan_portable_exes()
        )
        dedup: dict[str, dict] = {}
        for item in raw_items:
            key = item["norm_name"]
            if key not in dedup:
                dedup[key] = item

        payload = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "total": len(dedup),
            "items": sorted(dedup.values(), key=lambda x: x["norm_name"]),
        }
        self.index_file.write_text(json.dumps(payload, indent=4, ensure_ascii=False), encoding="utf-8")
        return payload

    def load_index(self) -> list[dict]:
        if not self.index_file.is_file():
            return self.build_index().get("items", [])
        try:
            mtime = self.index_file.stat().st_mtime
            if AppDiscoverer._mem_mtime == mtime and AppDiscoverer._mem_items:
                return AppDiscoverer._mem_items
            data = json.loads(self.index_file.read_text(encoding="utf-8"))
            items = data.get("items", [])
            AppDiscoverer._mem_mtime = mtime
            AppDiscoverer._mem_items = items
            return items
        except Exception:
            return self.build_index().get("items", [])

    def find(self, query: str, limit: int = 5, min_score: float = 0.72) -> list[dict]:
        norm_q = normalize_app_name(query)
        if not norm_q:
            return []

        tokens = norm_q.split()
        scored = []
        for item in self.load_index():
            norm_name = item.get("norm_name", "")
            if not norm_name:
                continue

            if norm_q == norm_name:
                score = 1.0
            elif len(norm_q) >= 3 and re.search(rf"\b{re.escape(norm_q)}\b", norm_name):
                score = 0.90
            elif len(norm_q) >= 3 and all(re.search(rf"\b{re.escape(t)}\b", norm_name) for t in tokens):
                score = 0.85
            else:
                score = SequenceMatcher(None, norm_q, norm_name).ratio()

            if score >= min_score:
                scored.append({**item, "score": round(score, 3)})

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]