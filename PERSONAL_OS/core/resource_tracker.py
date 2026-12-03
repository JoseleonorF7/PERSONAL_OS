import subprocess
import threading
import time
from dataclasses import dataclass, field

from tools.processes import PROTECTED_PROCESSES
from tools.win32_helper import close_window_gracefully, is_window_alive

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class TrackedResource:
    key: str
    kind: str  # "web" | "app" | "project" | "folder" | "file"
    label: str
    hwnd: int | None = None
    pid: int | None = None
    process_name: str = ""
    ttl_seconds: int = 600
    opened_at: float = field(default_factory=time.time)
    last_interacted_at: float = field(default_factory=time.time)

    def touch(self) -> None:
        self.last_interacted_at = time.time()


class ResourceTracker:
    _lock = threading.Lock()
    _resources: dict[str, TrackedResource] = {}

    def register(
        self,
        key: str,
        kind: str,
        label: str,
        hwnd: int | None = None,
        pid: int | None = None,
        process_name: str = "",
        ttl_seconds: int = 600,
        max_active: int = 3,
        close_previous_same_kind: bool = False,
    ) -> list[str]:
        closed_msgs: list[str] = []
        with self._lock:
            now = time.time()
            # Limpiar recursos cuya ventana ya fue cerrada por el usuario
            for dk in [k for k, r in self._resources.items() if r.hwnd is not None and not is_window_alive(r.hwnd)]:
                self._resources.pop(dk, None)

            # Reemplazar recurso previo del mismo tipo (ej: ventana web IA anterior)
            if close_previous_same_kind:
                for sk in [k for k, r in self._resources.items() if r.kind == kind and k != key]:
                    res = self._resources.pop(sk)
                    if self._close_resource(res):
                        closed_msgs.append(f"Cerrado previo ({res.label})")

            if key in self._resources:
                existing = self._resources[key]
                existing.touch()
                if hwnd:
                    existing.hwnd = hwnd
                if pid:
                    existing.pid = pid
            else:
                self._resources[key] = TrackedResource(
                    key=key,
                    kind=kind,
                    label=label,
                    hwnd=hwnd,
                    pid=pid,
                    process_name=process_name,
                    ttl_seconds=ttl_seconds,
                    opened_at=now,
                    last_interacted_at=now,
                )

            # Evictar el más antiguo si supera el límite permitido
            if max_active > 0 and len(self._resources) > max_active:
                ordered = sorted(self._resources.values(), key=lambda r: r.last_interacted_at)
                for victim in ordered[: len(self._resources) - max_active]:
                    if victim.key == key:
                        continue
                    self._resources.pop(victim.key, None)
                    if self._close_resource(victim):
                        closed_msgs.append(f"Cerrado por límite de PC ({victim.label})")

        return closed_msgs

    def close_expired(self) -> list[str]:
        closed: list[str] = []
        now = time.time()
        with self._lock:
            expired = [
                k for k, r in self._resources.items()
                if r.ttl_seconds > 0 and (now - r.last_interacted_at) >= r.ttl_seconds
            ]
            for k in expired:
                res = self._resources.pop(k)
                if self._close_resource(res):
                    closed.append(f"Auto-cerrado por inactividad: {res.label}")
        return closed

    def close_last(self) -> str:
        with self._lock:
            if not self._resources:
                return "No hay recursos abiertos por el asistente para cerrar."
            last_res = max(self._resources.values(), key=lambda r: r.last_interacted_at)
            self._resources.pop(last_res.key, None)
        ok = self._close_resource(last_res)
        return f"Recurso cerrado: {last_res.label}" if ok else f"El recurso ya estaba cerrado: {last_res.label}"

    def close_all(self) -> list[str]:
        closed: list[str] = []
        with self._lock:
            items = list(self._resources.values())
            self._resources.clear()
        for res in items:
            if self._close_resource(res):
                closed.append(res.label)
        return closed

    def list_active(self) -> list[dict]:
        with self._lock:
            alive: list[dict] = []
            for k in list(self._resources.keys()):
                r = self._resources[k]
                if r.hwnd is not None and not is_window_alive(r.hwnd):
                    self._resources.pop(k, None)
                    continue
                alive.append({
                    "key": r.key,
                    "kind": r.kind,
                    "label": r.label,
                    "idle_s": int(time.time() - r.last_interacted_at),
                })
            return alive

    def _close_resource(self, res: TrackedResource) -> bool:
        if res.hwnd and is_window_alive(res.hwnd):
            if close_window_gracefully(res.hwnd):
                return True
        if res.pid and res.process_name.lower() not in PROTECTED_PROCESSES and res.kind != "web":
            try:
                proc = subprocess.run(
                    ["taskkill", "/PID", str(res.pid), "/T", "/F"],
                    capture_output=True,
                    creationflags=NO_WINDOW,
                    timeout=4,
                )
                return proc.returncode == 0
            except Exception:
                pass
        return False