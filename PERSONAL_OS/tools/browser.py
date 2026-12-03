import json
import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlparse

from shared.matching import sequence_score
from shared.normalization import normalize_search_text


class BrowserTool:
    _profiles_cache_mtime: float | None = None
    _profiles_cache: list[dict] = []

    def __init__(self, settings: dict):
        self.applications = settings.get("applications", {})

    def _chrome_exe(self) -> str:
        raw = self.applications.get("chrome", "")
        if raw and Path(raw).expanduser().is_file():
            return str(Path(raw).expanduser())
        found = shutil.which("chrome") or shutil.which("chrome.exe")
        if found:
            return found
        fallback = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
        if fallback.is_file():
            return str(fallback)
        raise FileNotFoundError("No se encontró el ejecutable de Google Chrome.")

    def discover_chrome_profiles(self) -> list[dict]:
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        if not local_app_data:
            return []
        local_state = Path(local_app_data) / "Google" / "Chrome" / "User Data" / "Local State"
        if not local_state.is_file():
            return []

        try:
            mtime = local_state.stat().st_mtime
            if BrowserTool._profiles_cache_mtime == mtime and BrowserTool._profiles_cache:
                return BrowserTool._profiles_cache
            data = json.loads(local_state.read_text(encoding="utf-8"))
        except Exception:
            return []

        info_cache = data.get("profile", {}).get("info_cache", {})
        profiles = []
        for directory, info in info_cache.items():
            if not isinstance(info, dict):
                continue
            display_name = str(
                info.get("name") or info.get("shortcut_name") or info.get("gaia_name") or directory
            ).strip()
            profiles.append({
                "directory": directory,
                "name": display_name,
                "norm_name": normalize_search_text(display_name),
            })

        BrowserTool._profiles_cache = sorted(profiles, key=lambda p: p["directory"])
        BrowserTool._profiles_cache_mtime = mtime
        return BrowserTool._profiles_cache

    def find_profile(self, query: str) -> dict | None:
        norm_q = normalize_search_text(query)
        if not norm_q:
            return None
        profiles = self.discover_chrome_profiles()
        best = None
        best_score = 0.0

        for prof in profiles:
            p_norm = prof["norm_name"]
            dir_norm = normalize_search_text(prof["directory"])
            if norm_q == p_norm or norm_q == dir_norm:
                return prof
            if norm_q in p_norm:
                score = 0.90
            else:
                score = sequence_score(norm_q, p_norm)
            if score > best_score:
                best_score = score
                best = prof

        return best if best and best_score >= 0.72 else None

    def open_chrome_tracked(
        self,
        profile: str = "",
        url: str = "",
        new_window: bool = False,
        title_hint: str = "",
    ) -> tuple[str, int | None]:
        from tools.win32_helper import find_new_or_matching_window, list_visible_hwnds

        exe = self._chrome_exe()
        cmd = [exe]
        chosen_label = "predeterminado"

        if profile:
            matched = self.find_profile(profile)
            if not matched:
                available = ", ".join(p["name"] for p in self.discover_chrome_profiles()) or "ninguno"
                raise ValueError(f"Perfil de Chrome '{profile}' no encontrado. Disponibles: {available}")
            cmd.append(f"--profile-directory={matched['directory']}")
            chosen_label = f"{matched['name']} ({matched['directory']})"

        if new_window:
            cmd.append("--new-window")

        if url:
            parsed = urlparse(url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise PermissionError(f"URL no permitida: {url}")
            cmd.append(url)

        before = list_visible_hwnds()
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        wait_timeout = 6.0 if new_window else 1.2
        hwnd = find_new_or_matching_window(
            title_hint=title_hint,
            previous_hwnds=before,
            timeout=wait_timeout,
        )
        msg = f"Chrome abierto (perfil: {chosen_label})" + (f" -> {url}" if url else "")
        return msg, hwnd

    def open_chrome(self, profile: str = "", url: str = "", new_window: bool = False) -> str:
        msg, _ = self.open_chrome_tracked(profile=profile, url=url, new_window=new_window)
        return msg