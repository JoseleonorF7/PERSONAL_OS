import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import quote_plus

from ai.response_summarizer import ResponseSummarizer
from core.tool_spec import ToolResult
from memory.web_skills import domain_from_url
from shared.normalization import normalize_search_text
from tools.browser import BrowserTool
from tools.web_bridge import WebBridge
from tools.win32_helper import copy_to_clipboard_fast
from core.brain import Brain, UI_NOISE_RE, CODE_FENCE_RE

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
    _sites_mtime: float | None = None
    _sites_cache: dict[str, dict] = {}

    def __init__(self, settings: dict, sites_file: Path | None = None, memory=None):
        self.browser = BrowserTool(settings)
        self.sites_file = sites_file or WEB_SITES_FILE
        self.memory = memory
        self.last_hwnd: int | None = None

    def load_sites(self) -> dict[str, dict]:
        if not self.sites_file.is_file():
            return {}
        try:
            mtime = self.sites_file.stat().st_mtime
            if self.sites_file == WEB_SITES_FILE and WebTools._sites_mtime == mtime and WebTools._sites_cache:
                return WebTools._sites_cache
            sites = json.loads(self.sites_file.read_text(encoding="utf-8")).get("sites", {})
            if self.sites_file == WEB_SITES_FILE:
                WebTools._sites_mtime = mtime
                WebTools._sites_cache = sites
            return sites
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

    def _resolve_target(self, site: str, url: str, profile: str, query_text: str) -> tuple[str, str, str, dict]:
        chosen_profile = profile.strip()
        target_url = url.strip()
        site_label = site.strip()
        cfg: dict = {}

        if site_label:
            found = self.find_site(site_label)
            if found:
                site_key, cfg = found
                site_label = site_key
                if query_text and cfg.get("search_url"):
                    target_url = cfg["search_url"].format(query=quote_plus(query_text))
                elif not target_url:
                    target_url = cfg.get("url", "")
            elif "." in site_label and " " not in site_label:
                target_url = target_url or (site_label if site_label.startswith("http") else f"https://{site_label}")
            else:
                available = ", ".join(sorted(self.load_sites()))
                raise ValueError(f"Sitio '{site_label}' no encontrado en web_sites.json. Disponibles: {available}")

        if not chosen_profile:
            def_prof = str(cfg.get("default_profile", "")).strip() or "Personal"
            if self.browser.find_profile(def_prof):
                chosen_profile = def_prof

        if not target_url:
            raise ValueError("La acción web requiere 'site' o 'url'.")

        label = site_label or domain_from_url(target_url) or "web"
        return label, target_url, chosen_profile, cfg

    def open_site(
        self,
        site: str = "",
        query: str = "",
        prompt: str = "",
        profile: str = "",
        url: str = "",
        mode: str = "",
        read_result: bool = False,
    ) -> ToolResult:
        clean_text = (prompt or query).strip()
        label, target_url, chosen_profile, cfg = self._resolve_target(site, url, profile, clean_text)

        used_search_url = bool(clean_text and cfg.get("search_url"))
        skip_read = bool(cfg.get("skip_read_on_search")) and used_search_url and not mode
        should_bridge = (not skip_read) and (
            bool(mode) or bool(prompt.strip()) or (bool(clean_text) and not used_search_url) or read_result
        )

        task_id = None
        bridge = None
        if should_bridge:
            bridge = WebBridge()
            bridge_mode = mode or ("read_page" if (used_search_url or not clean_text) else "ask_ai")
            intent_key = bridge_mode if bridge_mode != "ask_ai" else "ask_ai"
            task_id = bridge.create_task(
                mode=bridge_mode,
                target_domain=domain_from_url(target_url),
                prompt=clean_text,
                goal=clean_text or f"Leer {label}",
                intent_key=intent_key,
                options={
                    "submit_delay_ms": cfg.get("submit_delay_ms", 900),
                    "response_timeout_sec": cfg.get("response_timeout_sec", 45),
                },
            )

        title_hint = str(cfg.get("title_hint", label))
        new_win = bool(cfg.get("new_window", True))

        # 1. Medir apertura de Chrome
        t_chrome0 = time.perf_counter()

        res_msg, hwnd = self.browser.open_chrome_tracked(
            profile=chosen_profile,
            url=target_url,
            new_window=new_win,
            title_hint=title_hint,
        )

        t_chrome = round(time.perf_counter() - t_chrome0, 2)
        self.last_hwnd = hwnd

        # Si no hay comunicación con la extensión, devolver resultado normal
        if not task_id or not bridge:
            return ToolResult(
                True,
                res_msg,
                {
                    "timing": {
                        "chrome_s": t_chrome,
                    }
                },
            )

        # 2. Medir espera de respuesta de la extensión
        t_wait0 = time.perf_counter()

        wait_sec = float(cfg.get("response_timeout_sec", 45.0))
        result_data = bridge.wait_result(task_id, timeout=wait_sec)

        t_wait = round(time.perf_counter() - t_wait0, 2)

        # 3. Procesar respuesta recibida
                # 3. Procesar respuesta recibida
        if result_data and result_data.get("ok"):
            t_sum0 = time.perf_counter()

            raw_answer = str(result_data.get("text", "")).strip()

# Limpiar ruido de interfaz
            clean_answer = UI_NOISE_RE.sub("", raw_answer)

            # Extraer bloques de código
            code_blocks = [
                {"lang": (lang or "python").lower(), "code": body.strip()}
                for lang, body in CODE_FENCE_RE.findall(raw_answer)
                if body.strip()
            ]

            # Crear Brain local
            brain = Brain(self.memory) if self.memory is not None else None

            # Generar resumen
            summary = (
                brain.summarize_code_delivery(
                    label,
                    clean_text or label,
                    raw_answer,
                    code_blocks,
                )
                if brain
                else f"Respuesta recibida de {label}."
            )

            t_sum = round(time.perf_counter() - t_sum0, 2)

            # Recuperar tiempos internos
            ext_t = result_data.get("_timing") or {}
            ext_dbg = result_data.get("debug") or {}

            timing_info = {
                "chrome_s": t_chrome,
                "bridge_wait_s": t_wait,
                "claim_s": ext_t.get("claim_s"),
                "ext_s": ext_t.get("ext_total_s"),
                "ext_input_s": ext_dbg.get("t_input_s"),
                "ext_ai_s": ext_dbg.get("t_ai_s"),
                "summarize_s": t_sum,
            }

            print(
                f"[TIMING WEB:{label}] {timing_info}",
                flush=True,
            )

            # Guardar oferta pendiente si hay código
            if code_blocks and self.memory is not None:
                intro = (
                    brain.summarize_code_delivery(
                        label,
                        clean_text or label,
                        raw_answer,
                        code_blocks,
                    )
                    if brain
                    else f"Recibí de {label} el script solicitado. "
                         "¿Quieres que lo guarde en Visual Studio Code, "
                         "lo ejecute, o ambos?"
                )

                self.memory.set(
                    "pending_offer",
                    {
                        "kind": "code_actions",
                        "code": code_blocks,
                        "source": label,
                        "raw": raw_answer,
                        "saved": False,
                    },
                )

            # Guardar conocimiento para repreguntas
            if self.memory is not None:
                self.memory.set(
                    "active_knowledge",
                    {
                        "source": label,
                        "content": clean_answer,
                        "summary": summary,
                    },
                )

            return ToolResult(
                True,
                f"{res_msg} | Respuesta recibida de {label}",
                {
                    "chat_reply": f"({label}): {summary}",
                    "raw": clean_answer,
                    "site": label,
                    "timing": timing_info,
                },
            )

    def web_act(
        self,
        goal: str,
        site: str = "",
        url: str = "",
        prompt: str = "",
        profile: str = "",
        mode: str = "web_act",
    ) -> ToolResult:
        clean_text = goal.strip() or prompt.strip()
        if not clean_text:
            raise ValueError("web_act requiere 'goal' o 'prompt'.")

        target_url = url.strip()
        site_label = site.strip()
        chosen_profile = profile.strip()

        if site_label and not target_url:
            found = self.find_site(site_label)
            if found:
                site_label = found[0]
                target_url = found[1].get("url", "")
                if not chosen_profile:
                    chosen_profile = str(found[1].get("default_profile", "")).strip()
            elif "." in site_label and " " not in site_label:
                target_url = site_label if site_label.startswith("http") else f"https://{site_label}"
            else:
                target_url = f"https://www.google.com/search?q={quote_plus(site_label)}"

        domain = domain_from_url(target_url) if target_url else ""
        intent_key = f"act:{normalize_search_text(clean_text)[:40]}"

        bridge = WebBridge()
        task_id = bridge.create_task(
            mode=mode,
            target_domain=domain,
            prompt=prompt.strip() or clean_text,
            goal=clean_text,
            intent_key=intent_key,
        )

        if target_url:
            res_msg, hwnd = self.browser.open_chrome_tracked(
                profile=chosen_profile,
                url=target_url,
                new_window=False,
                title_hint=site_label or domain,
            )
            self.last_hwnd = hwnd
        else:
            res_msg = "Ejecutando acción sobre la pestaña activa"

        result_data = bridge.wait_result(task_id, timeout=45.0)
        label = site_label or domain or "página actual"
        if result_data and result_data.get("ok"):
            raw_answer = (result_data.get("answer_text") or "").strip()
            summary = ResponseSummarizer().summarize(clean_text, label, raw_answer)
            if self.memory is not None:
                self.memory.remember("active_knowledge", {
                    "topic": clean_text or label,
                    "source": label,
                    "raw_excerpt": raw_answer[:3800],
                    "summary": summary,
                    "code_blocks": result_data.get("code_blocks") or [],
                    "turns": [{"role": "assistant", "content": summary}],
                })
            return ToolResult(
                True,
                f"{res_msg} | Acción '{clean_text}' completada",
                {"chat_reply": f"({label}): {summary}", "raw": raw_answer, "site": label},
            )

        err = result_data.get("error") if isinstance(result_data, dict) else "sin respuesta de la extensión"
        return ToolResult(
            True,
            f"{res_msg} | No se pudo completar automáticamente ({err})",
            {"chat_reply": f"({label}): No pude completar '{clean_text}' automáticamente ({err})."},
        )