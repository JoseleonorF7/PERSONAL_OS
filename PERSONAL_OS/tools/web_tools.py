import json
import os
import subprocess
import time
from pathlib import Path
from urllib.parse import quote_plus

from tools.browser import BrowserTool
from tools.file_finder import normalize_search_text
from tools.win32_helper import (
    click_relative,
    copy_to_clipboard_fast,
    find_new_or_matching_window,
    focus_window,
    send_ctrl_v,
    send_enter,
)

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_SITES_FILE = BASE_DIR / "config" / "web_sites.json"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _copy_to_clipboard(text: str) -> bool:
    if not text:
        return False
    if copy_to_clipboard_fast(text):
        return True
    try:
        env = os.environ.copy()
        env["POS_CLIP"] = text
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $env:POS_CLIP"],
            env=env,
            capture_output=True,
            creationflags=NO_WINDOW,
            timeout=3,
        )
        return res.returncode == 0
    except Exception:
        return False


class WebTools:
    def __init__(self, settings: dict, sites_file: Path | None = None):
        self.browser = BrowserTool(settings)
        self.sites_file = sites_file or WEB_SITES_FILE

    def load_sites(self) -> dict[str, dict]:
        if not self.sites_file.is_file():
            return {}
        try:
            return json.loads(self.sites_file.read_text(encoding="utf-8")).get("sites", {})
        except Exception:
            return {}

    def find_site(self, name: str) -> tuple[str, dict] | None:
        norm = normalize_search_text(name)
        if not norm:
            return None
        for key, cfg in self.load_sites().items():
            if normalize_search_text(key) == norm:
                return key, cfg
            for alias in cfg.get("aliases", []):
                if normalize_search_text(alias) == norm:
                    return key, cfg
        return None

    def open_site(
        self,
        site: str = "",
        query: str = "",
        prompt: str = "",
        profile: str = "",
        url: str = "",
    ) -> str:
        clean_text = (prompt or query).strip()
        target_url = url.strip()
        chosen_profile = profile.strip()
        site_label = site.strip()
        cfg: dict = {}

        if site_label:
            found = self.find_site(site_label)
            if not found:
                available = ", ".join(sorted(self.load_sites()))
                raise ValueError(f"Sitio '{site_label}' no encontrado en web_sites.json. Disponibles: {available}")
            site_key, cfg = found
            site_label = site_key
            if not chosen_profile:
                def_prof = str(cfg.get("default_profile", "")).strip()
                if def_prof and self.browser.find_profile(def_prof):
                    chosen_profile = def_prof
            if clean_text and cfg.get("search_url"):
                target_url = cfg["search_url"].format(query=quote_plus(clean_text))
            elif not target_url:
                target_url = cfg.get("url", "")

        if not target_url:
            raise ValueError("open_web requiere 'site' o 'url'.")

        copy_prompt = bool(cfg.get("copy_prompt", False))
        copied = _copy_to_clipboard(clean_text) if (copy_prompt and clean_text) else False

        title_hint = str(cfg.get("title_hint", site_label or ""))
        new_win = bool(cfg.get("new_window", True))
        res, hwnd = self.browser.open_chrome_tracked(
            profile=chosen_profile,
            url=target_url,
            new_window=new_win,
            title_hint=title_hint,
        )

        # Automatización de pegado / envío cuando hay texto para preguntar o buscar
        used_search_url = bool(clean_text and cfg.get("search_url"))
        should_paste = bool(clean_text and copied and (cfg.get("auto_paste", False) or not used_search_url))
        should_submit = bool(clean_text and cfg.get("auto_submit", False))

        if (should_paste or should_submit) and hwnd:
            delay_s = max(0.8, float(cfg.get("submit_delay_ms", 2500)) / 1000.0)
            # Esperar si el título todavía no cambió al sitio objetivo
            matched_hwnd = find_new_or_matching_window(title_hint=title_hint, timeout=3.0) if title_hint else hwnd
            target_hwnd = matched_hwnd or hwnd
            time.sleep(delay_s)

            if focus_window(target_hwnd):
                time.sleep(0.2)
                click_pos = cfg.get("focus_input_click")
                if isinstance(click_pos, list) and len(click_pos) == 2:
                    click_relative(target_hwnd, float(click_pos[0]), float(click_pos[1]))
                    time.sleep(0.15)
                if should_paste:
                    send_ctrl_v()
                    time.sleep(0.25)
                if should_submit:
                    send_enter()
                    return f"{res} | Prompt enviado automáticamente"

        if copied and not used_search_url:
            return f"{res} | Prompt copiado al portapapeles (Ctrl+V)"
        return res