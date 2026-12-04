import json
import re
import subprocess
import threading
import time
from PySide6.QtCore import QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.command_router import CONFIG_DIR, CommandRouter, load_json
from tools.processes import ProcessTool

BASE_DIR = Path(__file__).resolve().parent.parent
PATHS_INDEX_FILE = BASE_DIR / "data" / "paths" / "paths.json"
APPS_INDEX_FILE = BASE_DIR / "data" / "paths" / "apps_index.json"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _read_json_total_fast(file_path: Path) -> int:
    """Lee solo el campo 'total' en los primeros bytes sin cargar 7+ MB en RAM."""
    if not file_path.is_file():
        return 0
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            head = f.read(512)
        m = re.search(r'"total"\s*:\s*(\d+)', head)
        if m:
            return int(m.group(1))
        return json.loads(file_path.read_text(encoding="utf-8")).get("total", 0)
    except Exception:
        return 0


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

class SpinnerWidget(QWidget):
    def __init__(self, size: int = 20, parent=None):
        super().__init__(parent)
        self._angle = 0
        self._active = False
        self.setFixedSize(size, size)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def _tick(self):
        self._angle = (self._angle + 24) % 360
        self.update()

    def start(self):
        self._active = True
        self.show()
        self._timer.start(40)

    def stop(self):
        self._active = False
        self._timer.stop()
        self.hide()

    def paintEvent(self, event):
        if not self._active:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(3, 3, self.width() - 6, self.height() - 6)
        painter.setPen(QPen(QColor("#334155"), 2.5))
        painter.drawEllipse(rect)
        pen = QPen(QColor("#38bdf8"), 2.5, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        painter.drawArc(rect, -self._angle * 16, 110 * 16)
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Eithan — PERSONAL_OS")        
        self.resize(1050, 680)

        self.is_muted = False
        self.router_ro = CommandRouter()
        self.worker: CommandWorker | None = None
        self.tts_worker: TTSWorker | None = None
        self.status_worker: StatusRefreshWorker | None = None
        self.explorer_results: list[dict] = []
        self.search_worker: ExplorerSearchWorker | None = None
        self.voice_holder = {"instance": None}
        self.voice_worker: VoiceWorker | None = None

        self._apps_mtime = None
        self._apps_total = 0
        self._paths_mtime = None
        self._paths_total = 0

        self._build_ui()
        # En __init__, después de self._build_ui():
        self._work_t0 = 0.0
        self._work_timer = QTimer(self)
        self._work_timer.timeout.connect(self._update_working_status)
        self.refresh_state()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_processes_and_context)
        self.timer.start(15000)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        top_bar = QHBoxLayout()
        self.input_cmd = QLineEdit()
        self.input_cmd.setPlaceholderText("Escribe una orden (ej: 'preguntale a chatgpt que es docker' o 'Prepara mi entorno')...")
        self.input_cmd.returnPressed.connect(self.on_send_command)

        self.btn_send = QPushButton("Ejecutar")
        self.btn_send.clicked.connect(self.on_send_command)
        self.btn_voice = QPushButton("🎙️ Hablar")
        self.btn_voice.clicked.connect(self.on_voice_clicked)
        top_bar.addWidget(self.btn_voice)

        self.spinner = SpinnerWidget(20, self)
        self.status_label = QLabel("Estado: Listo")
        
        top_bar.addWidget(self.input_cmd, stretch=1)
        top_bar.addWidget(self.btn_send)
        top_bar.addWidget(self.spinner)
        top_bar.addWidget(self.status_label)
        root.addLayout(top_bar)

        splitter = QSplitter(Qt.Horizontal)
        root.addWidget(splitter, stretch=1)

        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)

        ws_group = QGroupBox("Workspaces rápidos (settings.json)")
        self.ws_layout = QHBoxLayout(ws_group)
        left_layout.addWidget(ws_group)

        console_group = QGroupBox("Salida técnica / Planificador")
        console_layout = QVBoxLayout(console_group)
        self.console_out = QTextEdit()
        self.console_out.setReadOnly(True)
        console_layout.addWidget(self.console_out)
        left_layout.addWidget(console_group, stretch=1)

        ai_box = QGroupBox("💬 Mini-Ventana Asistente & Lectura Rápida")
        ai_layout = QVBoxLayout(ai_box)

        self.ai_output_view = QTextEdit()
        self.ai_output_view.setReadOnly(True)
        self.ai_output_view.setPlaceholderText("Aquí verás resumido y en conversación lo que responda la IA o las páginas que investigues...")
        self.ai_output_view.setMinimumHeight(160)
        ai_layout.addWidget(self.ai_output_view)

        ai_btns_layout = QHBoxLayout()
        self.btn_mute = QPushButton("🔊 Silenciar Voz (Mute)")
        self.btn_mute.setCheckable(True)
        self.btn_mute.clicked.connect(self.on_mute_toggled)
        ai_btns_layout.addWidget(self.btn_mute)

        self.btn_clear_mini = QPushButton("Limpiar Mini-Ventana")
        self.btn_clear_mini.clicked.connect(self.ai_output_view.clear)
        ai_btns_layout.addWidget(self.btn_clear_mini)

        ai_layout.addLayout(ai_btns_layout)
        left_layout.addWidget(ai_box)

        splitter.addWidget(left_widget)

        right_tabs = QTabWidget()

        tab_status = QWidget()
        tab_status_layout = QVBoxLayout(tab_status)

        ctx_group = QGroupBox("Contexto activo e Índice local")
        ctx_layout = QVBoxLayout(ctx_group)
        self.lbl_context = QLabel()
        self.lbl_context.setWordWrap(True)
        self.lbl_index = QLabel()
        ctx_layout.addWidget(self.lbl_context)
        ctx_layout.addWidget(self.lbl_index)
        tab_status_layout.addWidget(ctx_group)

        proc_group = QGroupBox("Procesos autorizados")
        proc_layout = QVBoxLayout(proc_group)
        self.list_processes = QListWidget()
        btn_close_proc = QPushButton("Cerrar proceso seleccionado (con confirmación)")
        btn_close_proc.clicked.connect(self.on_close_selected_process)
        proc_layout.addWidget(self.list_processes)
        proc_layout.addWidget(btn_close_proc)
        tab_status_layout.addWidget(proc_group, stretch=1)

        right_tabs.addTab(tab_status, "Estado y Procesos")

        tab_history = QWidget()
        tab_hist_layout = QVBoxLayout(tab_history)
        self.list_history = QListWidget()
        self.list_errors = QListWidget()
        tab_hist_layout.addWidget(QLabel("Últimas acciones:"))
        tab_hist_layout.addWidget(self.list_history, stretch=2)
        tab_hist_layout.addWidget(QLabel("Errores recientes:"))
        tab_hist_layout.addWidget(self.list_errors, stretch=1)
        right_tabs.addTab(tab_history, "Historial y Errores")

        tab_explorer = QWidget()
        exp_layout = QVBoxLayout(tab_explorer)

        exp_bar = QHBoxLayout()
        self.exp_mode = QComboBox()
        self.exp_mode.addItems(["Apps y Juegos", "Archivos y Carpetas", "Por Contenido"])
        self.exp_query = QLineEdit()
        self.exp_query.setPlaceholderText("Buscar en el índice local...")
        self.exp_query.returnPressed.connect(self.on_explorer_search)
        btn_exp = QPushButton("Buscar")
        btn_exp.clicked.connect(self.on_explorer_search)
        exp_bar.addWidget(self.exp_mode)
        exp_bar.addWidget(self.exp_query, stretch=1)
        exp_bar.addWidget(btn_exp)

        self.list_explorer = QListWidget()
        self.list_explorer.itemDoubleClicked.connect(self.on_explorer_double_click)
        exp_layout.addLayout(exp_bar)
        exp_layout.addWidget(QLabel("Doble clic en un resultado para abrirlo:"))
        exp_layout.addWidget(self.list_explorer, stretch=1)

        right_tabs.addTab(tab_explorer, "Explorador")

        splitter.addWidget(right_tabs)
        splitter.setSizes([600, 450])

    def _load_workspace_buttons(self, settings: dict):
        while self.ws_layout.count():
            item = self.ws_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for ws_name in settings.get("workspaces", {}):
            btn = QPushButton(f"Entorno: {ws_name}")
            btn.clicked.connect(lambda checked=False, name=ws_name: self.run_phrase(f"Prepara mi entorno de {name}"))
            self.ws_layout.addWidget(btn)

        btn_reindex = QPushButton("Reindexar PC (Apps + Archivos)")
        btn_reindex.clicked.connect(lambda: self.run_phrase("actualiza el indice"))
        self.ws_layout.addWidget(btn_reindex)

    def refresh_processes_and_context(self):
        if self.isMinimized():
            return

        ctx = self.router_ro.memory.get_context()
        self.lbl_context.setText(
            f"Proyecto activo: {ctx.get('active_project') or 'ninguno'}\n"
            f"Última app: {ctx.get('last_application') or 'ninguna'}\n"
            f"Último recurso: {ctx.get('last_resource') or 'ninguno'}\n"
            f"Última orden: {ctx.get('last_command') or 'ninguna'}"
        )

        if APPS_INDEX_FILE.is_file():
            mtime = APPS_INDEX_FILE.stat().st_mtime
            if mtime != self._apps_mtime:
                self._apps_total = _read_json_total_fast(APPS_INDEX_FILE)
                self._apps_mtime = mtime

        if PATHS_INDEX_FILE.is_file():
            mtime = PATHS_INDEX_FILE.stat().st_mtime
            if mtime != self._paths_mtime:
                self._paths_total = _read_json_total_fast(PATHS_INDEX_FILE)
                self._paths_mtime = mtime

        self.lbl_index.setText(f"Índice local: {self._apps_total} apps/juegos | {self._paths_total} archivos/carpetas")

        if self.status_worker and self.status_worker.isRunning():
            return
        self.status_worker = StatusRefreshWorker()
        self.status_worker.status_signal.connect(self._on_status_refreshed)
        self.status_worker.start()

    def _on_status_refreshed(self, expired_msgs: list, proc_items: list):
        for msg in expired_msgs:
            self.console_out.append(f"[AUTO-CIERRE] {msg}")
        self.list_processes.clear()
        for line in proc_items:
            self.list_processes.addItem(line)

    def refresh_history(self):
        self.list_history.clear()
        for ev in self.router_ro.memory.get_history(limit=15):
            tag = "OK" if ev.get("success") else "ERR"
            self.list_history.addItem(f"[{tag}] {ev.get('input')} -> {ev.get('intent')} ({ev.get('target')})")

        self.list_errors.clear()
        for err in self.router_ro.memory.get_errors(limit=10):
            self.list_errors.addItem(f"{err.get('timestamp')} | {err.get('input')} -> {err.get('message')}")

    def refresh_state(self):
        settings = load_json(CONFIG_DIR / "settings.json")
        self._load_workspace_buttons(settings)
        self.refresh_processes_and_context()
        self.refresh_history()

    def on_send_command(self):
        phrase = self.input_cmd.text().strip()
        if not phrase:
            return
        self.input_cmd.clear()
        self.run_phrase(phrase)

    def _stop_tts(self):
        if self.tts_worker and self.tts_worker.isRunning():
            self.tts_worker.stop()
            self.tts_worker.wait(500)

    def _speak_async(self, text: str):
        if self.is_muted or not text:
            return
        self._stop_tts()
        self.tts_worker = TTSWorker(text)
        self.tts_worker.start()

    def on_mute_toggled(self, checked: bool):
        self.is_muted = checked
        if checked:
            self._stop_tts()
            self.btn_mute.setText("🔇 Silenciado (Solo leer)")
            self.status_label.setText("Estado: Asistente en modo silencioso")
        else:
            self.btn_mute.setText("🔊 Silenciar Voz (Mute)")
            self.status_label.setText("Estado: Asistente con voz activa")

    def _append_ai_mini_output(self, role: str, text: str):
        if not text:
            return
        icon = "🧑" if role == "Tú" else "🤖"
        self.ai_output_view.append(f"{icon} {role}: {text}\n")
        if role != "Tú":
            self._speak_async(text)

    def on_close_selected_process(self):
        item = self.list_processes.currentItem()
        if not item:
            return
        proc_key = item.text().split(" ")[0].strip()
        self.run_phrase(f"cierra {proc_key}")

    def _update_working_status(self):
        elapsed = time.perf_counter() - self._work_t0
        dots = "." * (int(elapsed * 2) % 4)
        self.status_label.setText(f"Eithan trabajando{dots:<3} ({elapsed:.1f}s)")

    def _start_worker(self, header_text: str, worker: CommandWorker):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "Ocupado", "Espera a que termine la orden actual.")
            return

        self.console_out.append(f"\n> {header_text}")
        self.btn_send.setEnabled(False)
        self._work_t0 = time.perf_counter()
        self.spinner.start()
        self._work_timer.start(200)
        self._update_working_status()
        self.worker = worker
        self.worker.output_signal.connect(self.console_out.append)
        self.worker.chat_signal.connect(self._append_ai_mini_output)
        self.worker.confirm_signal.connect(self.on_confirm_requested)
        self.worker.done_signal.connect(self.on_worker_done)
        self.worker.start()

    def run_phrase(self, phrase: str):
        low = phrase.lower()
        if any(k in low for k in (
            "pregunta", "segun", "según", "busca", "gemini", "chatgpt", "claude",
            "grok", "gork", "qwen", "responde", "contesta", "dime", "que es",
            "perplexity", "pagina", "investiga", "entrevistame", "calibracion",
            "que sabes hacer", "como", "por que", "script", "codigo", "ejecuta","eithan",
        )) or self.router_ro.brain.has_active_question():
            self._append_ai_mini_output("Tú", phrase)
        self._start_worker(phrase, CommandWorker(phrase=phrase))

    def run_step(self, step: dict, label: str = ""):
        self._start_worker(label or str(step.get("action", "")), CommandWorker(step=step, label=label))

    def on_confirm_requested(self, steps: list, holder: dict, event: threading.Event):
        desc = "\n".join(
            f"- {s.get('action')} -> {s.get('target') or s.get('query') or ''}"
            for s in steps
        )
        reply = QMessageBox.question(
            self,
            "Confirmar acción sensible",
            f"PERSONAL_OS solicita confirmación para ejecutar:\n\n{desc}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        holder["ok"] = reply == QMessageBox.Yes
        event.set()

    def on_worker_done(self, ok: bool):
        self._work_timer.stop()
        self.spinner.stop()
        elapsed = time.perf_counter() - self._work_t0 if self._work_t0 else 0.0
        self.btn_send.setEnabled(True)
        self.status_label.setText(
            f"Estado: Listo ({elapsed:.2f}s)" if ok else f"Estado: Finalizado con aviso ({elapsed:.2f}s)"
        )
        self.refresh_state()

    def on_voice_clicked(self):
        if (self.worker and self.worker.isRunning()) or (self.voice_worker and self.voice_worker.isRunning()):
            return
        self.btn_voice.setEnabled(False)
        self.status_label.setText("Estado: Escuchando (habla ahora)...")
        self.console_out.append("\n🎙️ Escuchando...")

        self.voice_worker = VoiceWorker(self.voice_holder)
        self.voice_worker.recognized_signal.connect(self.on_voice_recognized)
        self.voice_worker.error_signal.connect(self.on_voice_error)
        self.voice_worker.start()

    def on_voice_recognized(self, text: str):
        self.btn_voice.setEnabled(True)
        if not text:
            self.status_label.setText("Estado: No se detectó voz")
            self.console_out.append("No se detectó voz clara.")
            return
        self.console_out.append(f"🎙️ Reconocido: \"{text}\"")
        self.run_phrase(text)

    def on_voice_error(self, err: str):
        self.btn_voice.setEnabled(True)
        self.status_label.setText("Estado: Error de micrófono")
        self.console_out.append(f"Error de voz: {err}")

    def on_explorer_search(self):
        query = self.exp_query.text().strip()
        if not query:
            return

        if self.search_worker and self.search_worker.isRunning():
            self.search_worker.requestInterruption()
            self.search_worker.wait(1500)

        mode_map = {0: "apps", 1: "files", 2: "content"}
        mode = mode_map.get(self.exp_mode.currentIndex(), "apps")
        self.explorer_results = []
        self.list_explorer.clear()
        self.list_explorer.addItem("Buscando...")

        self.search_worker = ExplorerSearchWorker(mode, query)
        self.search_worker.results_signal.connect(self.on_explorer_results)
        self.search_worker.error_signal.connect(self.on_explorer_error)
        self.search_worker.start()

    def on_explorer_error(self, err: str):
        self.list_explorer.clear()
        self.list_explorer.addItem(f"Error al buscar: {err}")

    def on_explorer_results(self, results: list):
        self.explorer_results = results
        self.list_explorer.clear()
        if not results:
            self.list_explorer.addItem("Sin resultados.")
            return
        for r in results:
            self.list_explorer.addItem(r["label"])

    def on_explorer_double_click(self):
        row = self.list_explorer.currentRow()
        if row < 0 or row >= len(self.explorer_results):
            return
        item = self.explorer_results[row]
        data = item["data"]

        if item["action"] == "app":
            if data["kind"] == "configured":
                step = {"action": "open_app", "target": data["target"]}
            else:
                step = {
                    "action": "open_discovered_app",
                    "name": data["name"],
                    "kind": data["kind"],
                    "target": data["target"],
                }
            self.run_step(step, f"Abrir {data['name']}")
        elif item["action"] == "folder":
            self.run_step({"action": "open_folder", "path": data["path"]}, f"Abrir {data['path']}")
        else:
            self.run_step({"action": "open_file", "path": data["path"]}, f"Abrir {data['path']}")

    def closeEvent(self, event):
        self._stop_tts()
        if self.status_worker and self.status_worker.isRunning():
            self.status_worker.wait(1000)
        if self.search_worker and self.search_worker.isRunning():
            self.search_worker.requestInterruption()
            self.search_worker.wait(1500)
        if self.worker and self.worker.isRunning():
            self.worker.wait(1500)
        if self.voice_worker and self.voice_worker.isRunning():
            self.voice_worker.wait(1500)

        settings = load_json(CONFIG_DIR / "settings.json")
        if settings.get("resource_management", {}).get("auto_close_on_exit", True):
            from core.resource_tracker import ResourceTracker
            ResourceTracker().close_all()
        event.accept()