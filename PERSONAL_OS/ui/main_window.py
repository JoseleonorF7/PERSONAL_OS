import json
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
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


class CommandWorker(QThread):
    output_signal = Signal(str)
    confirm_signal = Signal(list, object, object)
    done_signal = Signal(bool)

    
    def __init__(self, phrase: str):
        super().__init__()
        self.phrase = phrase


    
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
            )
            ok = router.run_phrase(self.phrase)
            self.done_signal.emit(bool(ok))
        except Exception as error:
            self.output_signal.emit(f"Error inesperado: {error}")
            self.done_signal.emit(False)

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
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PERSONAL_OS — Centro de Control (Nivel 6.1)")
        self.resize(1050, 680)

        self.router_ro = CommandRouter()
        self.worker: CommandWorker | None = None

        self._build_ui()
        self.refresh_state()

        # Refresco periódico de procesos y estado cada 4 segundos
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_processes_and_context)
        self.timer.start(4000)
        self.voice_holder = {"instance": None}
        self.voice_worker: VoiceWorker | None = None

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        # Barra superior de orden
        top_bar = QHBoxLayout()
        self.input_cmd = QLineEdit()
        self.input_cmd.setPlaceholderText("Escribe una orden (ej: 'Prepara mi entorno de programación' o 'Abre Chrome y documentos')...")
        self.input_cmd.returnPressed.connect(self.on_send_command)

        self.btn_send = QPushButton("Ejecutar")
        self.btn_send.clicked.connect(self.on_send_command)
        self.btn_voice = QPushButton("🎙️ Hablar")
        self.btn_voice.clicked.connect(self.on_voice_clicked)
        top_bar.addWidget(self.btn_voice)

        self.status_label = QLabel("Estado: Listo")
        top_bar.addWidget(self.input_cmd, stretch=1)
        top_bar.addWidget(self.btn_send)
        top_bar.addWidget(self.status_label)
        root.addLayout(top_bar)

        # Splitter principal (Izquierda: Consola + Workspaces | Derecha: Procesos, Contexto e Historial)
        splitter = QSplitter(Qt.Horizontal)
        root.addWidget(splitter, stretch=1)

        # --- Panel izquierdo ---
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)

        ws_group = QGroupBox("Workspaces rápidos (settings.json)")
        self.ws_layout = QHBoxLayout(ws_group)
        left_layout.addWidget(ws_group)

        console_group = QGroupBox("Salida de ejecución / Planificador")
        console_layout = QVBoxLayout(console_group)
        self.console_out = QTextEdit()
        self.console_out.setReadOnly(True)
        console_layout.addWidget(self.console_out)
        left_layout.addWidget(console_group, stretch=1)

        splitter.addWidget(left_widget)

        # --- Panel derecho ---
        right_tabs = QTabWidget()

        # Tab 1: Estado y Procesos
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

        # Tab 2: Historial y Errores
        tab_history = QWidget()
        tab_hist_layout = QVBoxLayout(tab_history)
        self.list_history = QListWidget()
        self.list_errors = QListWidget()
        tab_hist_layout.addWidget(QLabel("Últimas acciones:"))
        tab_hist_layout.addWidget(self.list_history, stretch=2)
        tab_hist_layout.addWidget(QLabel("Errores recientes:"))
        tab_hist_layout.addWidget(self.list_errors, stretch=1)
        right_tabs.addTab(tab_history, "Historial y Errores")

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
        settings = load_json(CONFIG_DIR / "settings.json")
        ctx = self.router_ro.memory.get_context()
        apps_total = 0
        if APPS_INDEX_FILE.is_file():
            try:
                apps_total = json.loads(APPS_INDEX_FILE.read_text(encoding="utf-8")).get("total", 0)
            except Exception:
                pass

        paths_total = 0
        if PATHS_INDEX_FILE.is_file():
            try:
                paths_total = json.loads(PATHS_INDEX_FILE.read_text(encoding="utf-8")).get("total", 0)
            except Exception:
                pass

        self.lbl_index.setText(f"Índice local: {apps_total} apps/juegos | {paths_total} archivos/carpetas")

        # Resumen del índice local (base para 6.2 Descubrimiento automático)
        if PATHS_INDEX_FILE.is_file():
            try:
                data = json.loads(PATHS_INDEX_FILE.read_text(encoding="utf-8"))
                self.lbl_index.setText(f"Índice local: {data.get('total', 0)} elementos ({data.get('source_folder')})")
            except Exception:
                self.lbl_index.setText("Índice local: error al leer paths.json")
        else:
            self.lbl_index.setText("Índice local: no generado")

        proc_tool = ProcessTool(settings)
        self.list_processes.clear()
        for key, exe_name in settings.get("processes", {}).items():
            running = proc_tool.is_running(exe_name)
            estado = "ACTIVO" if running else "cerrado"
            self.list_processes.addItem(f"{key} ({exe_name}) — [{estado}]")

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

    def on_close_selected_process(self):
        item = self.list_processes.currentItem()
        if not item:
            return
        proc_key = item.text().split(" ")[0].strip()
        self.run_phrase(f"cierra {proc_key}")

    def run_phrase(self, phrase: str):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "Ocupado", "Espera a que termine la orden actual.")
            return

        self.console_out.append(f"\n> {phrase}")
        self.btn_send.setEnabled(False)
        self.status_label.setText("Estado: Procesando...")

        self.worker = CommandWorker(phrase)
        self.worker.output_signal.connect(
            lambda txt: self.console_out.append(str(txt)) if txt is not None else None
        )
        self.worker.confirm_signal.connect(self.on_confirm_requested)
        self.worker.done_signal.connect(self.on_worker_done)
        self.worker.start()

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
        self.btn_send.setEnabled(True)
        self.status_label.setText("Estado: Listo" if ok else "Estado: Finalizado con aviso")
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