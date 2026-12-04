import threading

from PySide6.QtCore import QThread, Signal

from core.command_router import CONFIG_DIR, CommandRouter, load_json
from tools.processes import ProcessTool


class CommandWorker(QThread):
    output_signal = Signal(str)
    chat_signal = Signal(str, str)
    confirm_signal = Signal(list, object, object)
    done_signal = Signal(bool)

    def __init__(self, phrase: str | None = None, step: dict | None = None, label: str = ""):
        super().__init__()
        self.phrase = phrase
        self.step = step
        self.label = label

    def _ask_confirm(self, steps: list[dict]) -> bool:
        event = threading.Event()
        holder = {"ok": False}
        self.confirm_signal.emit(steps, holder, event)
        event.wait()
        return holder["ok"]

    def run(self):
        try:
            router = CommandRouter(
                confirm_handler=self._ask_confirm,
                output_handler=self.output_signal.emit,
                chat_handler=self.chat_signal.emit,
            )
            if self.step is not None:
                ok = router.run_step(self.step, raw_input=self.label)
            else:
                ok = router.run_phrase(self.phrase or "")
            self.done_signal.emit(bool(ok))
        except Exception as error:
            self.output_signal.emit(f"Error inesperado: {error}")
            self.done_signal.emit(False)


class TTSWorker(QThread):
    def __init__(self, text: str):
        super().__init__()
        self.text = text
        from voice.tts_engine import TTSEngine
        self.engine = TTSEngine()

    def stop(self):
        self.engine.stop()

    def run(self):
        self.engine.speak(self.text)


class StatusRefreshWorker(QThread):
    """Consulta tasklist en hilo secundario para no congelar la interfaz."""
    status_signal = Signal(list, list)

    def run(self):
        try:
            from core.resource_tracker import ResourceTracker
            expired_msgs = ResourceTracker().close_expired()
            settings = load_json(CONFIG_DIR / "settings.json")
            proc_tool = ProcessTool(settings)
            running_set = {str(p).lower() for p in proc_tool.list_running_processes()}

            proc_items = []
            for key, proc_info in settings.get("processes", {}).items():
                if not isinstance(proc_info, str):
                    continue
                estado = "ACTIVO" if proc_info.lower() in running_set else "cerrado"
                proc_items.append(f"{key} ({proc_info}) — [{estado}]")
            self.status_signal.emit(expired_msgs, proc_items)
        except Exception:
            pass


class VoiceWorker(QThread):
    recognized_signal = Signal(str)
    error_signal = Signal(str)

    def __init__(self, recognizer_holder: dict):
        super().__init__()
        self.recognizer_holder = recognizer_holder

    def run(self):
        try:
            if self.recognizer_holder.get("instance") is None:
                from voice.speech_recognition import SpeechRecognizer
                self.recognizer_holder["instance"] = SpeechRecognizer()
            text = self.recognizer_holder["instance"].listen_once()
            self.recognized_signal.emit(text or "")
        except Exception as error:
            self.error_signal.emit(str(error))


class ExplorerSearchWorker(QThread):
    results_signal = Signal(list)
    error_signal = Signal(str)

    def __init__(self, mode: str, query: str):
        super().__init__()
        self.mode = mode
        self.query = query

    def run(self):
        try:
            from tools.app_discoverer import AppDiscoverer
            from tools.content_search import ContentSearchTool
            from tools.file_finder import FileFinder

            results = []
            if self.mode == "apps":
                for m in AppDiscoverer().find(self.query, limit=25, min_score=0.45):
                    if self.isInterruptionRequested():
                        return
                    results.append({"label": f"[APP/{m['kind']}] {m['name']}", "action": "app", "data": m})
            elif self.mode == "files":
                for m in FileFinder().find(self.query, limit=25):
                    if self.isInterruptionRequested():
                        return
                    results.append({"label": f"[{m['type'].upper()}] {m['name']} — {m['path']}", "action": m["type"], "data": m})
            elif self.mode == "content":
                for m in ContentSearchTool().search(
                    self.query, limit=15, cancel_check=self.isInterruptionRequested
                ):
                    results.append({"label": f"[CONTENIDO] {m['name']} — ...{m['snippet']}...", "action": "file", "data": m})

            if not self.isInterruptionRequested():
                self.results_signal.emit(results)
        except Exception as error:
            self.error_signal.emit(str(error))