import os
import re
import subprocess
import tempfile
import winsound
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PIPER_EXE = BASE_DIR / "tools" / "piper" / "piper.exe"
PIPER_DIR = BASE_DIR / "tools" / "piper"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def split_sentences(text: str, max_chunk: int = 340) -> list[str]:
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    if not clean:
        return []
    parts = re.split(r"(?<=[.!?])\s+", clean)
    chunks: list[str] = []
    buf = ""
    for p in parts:
        if len(buf) + len(p) + 1 <= max_chunk:
            buf = f"{buf} {p}".strip()
        else:
            if buf:
                chunks.append(buf)
            buf = p[:max_chunk]
    if buf:
        chunks.append(buf)
    return chunks


class TTSEngine:
    def __init__(self):
        self._stop_requested = False
        self._proc: subprocess.Popen | None = None
        self.piper_model = self._find_piper_model()

    def _find_piper_model(self) -> Path | None:
        if not PIPER_EXE.is_file() or not PIPER_DIR.is_dir():
            return None
        models = sorted(PIPER_DIR.glob("*.onnx"))
        return models[0] if models else None

    def stop(self) -> None:
        self._stop_requested = True
        try:
            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.terminate()
            except Exception:
                pass

    def speak(self, text: str) -> None:
        self._stop_requested = False
        chunks = split_sentences(text)
        if not chunks:
            return

        if self.piper_model:
            self._speak_piper(chunks)
        else:
            self._speak_sapi(chunks)

    def _speak_piper(self, chunks: list[str]) -> None:
        for chunk in chunks:
            if self._stop_requested:
                break
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                wav_path = Path(tmp.name)
            try:
                self._proc = subprocess.Popen(
                    [str(PIPER_EXE), "--model", str(self.piper_model), "--output_file", str(wav_path)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=NO_WINDOW,
                )
                self._proc.communicate(input=chunk.encode("utf-8"), timeout=15)
                if not self._stop_requested and wav_path.is_file() and wav_path.stat().st_size > 44:
                    winsound.PlaySound(str(wav_path), winsound.SND_FILENAME)
            except Exception:
                pass
            finally:
                try:
                    wav_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _speak_sapi(self, chunks: list[str]) -> None:
        joined = "\n".join(chunks)
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = 1; "
            "foreach ($line in ($env:POS_TTS -split \"`n\")) { if ($line.Trim()) { $s.Speak($line) } }"
        )
        env = dict(os.environ)
        env["POS_TTS"] = joined
        try:
            self._proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", ps_script],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=NO_WINDOW,
            )
            self._proc.wait(timeout=60)
        except Exception:
            self.stop()