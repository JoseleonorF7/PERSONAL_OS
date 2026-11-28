import re
import time
import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

# ------------------------------------------------------------
# CONFIGURACIÓN (ajusta aquí si tienes GPU NVIDIA o prefieres CPU)
# ------------------------------------------------------------
LANGUAGE = "es"
MODEL_SIZE = "small"          # "base" o "small" para respuesta rápida; "medium"/"large-v3" si tienes GPU
DEVICE = "auto"               # "auto", "cuda" o "cpu"
COMPUTE_TYPE = "auto"         # "auto", "float16" (GPU) o "int8" (CPU)

SAMPLE_RATE = 16000
MAX_SECONDS = 8.0
SILENCE_THRESHOLD = 0.012     # Sube si hay mucho ruido ambiente; baja si hablas suave
SILENCE_DURATION = 1.2        # Segundos de silencio para cortar automáticamente
MIN_AUDIO_RMS = 0.008         # Ignora audios que sean solo ruido de fondo

HALLUCINATION_PATTERNS = [
    r"\[.*?\]",
    r"\(.*?\)",
    r"subt[ií]tulos.*",
    r"gracias por ver.*",
    r"suscr[ií]bete.*",
]


def limpiar_transcripcion(texto: str) -> str:
    if not texto:
        return ""

    texto = re.sub(r"[\x00-\x1f\x7f]", "", str(texto))
    for pattern in HALLUCINATION_PATTERNS:
        texto = re.sub(pattern, "", texto, flags=re.IGNORECASE)

    # Elimina signos sueltos o símbolos raros manteniendo letras, números y espacios
    texto = re.sub(r"[¿?¡!@#$%^&*~_=+|<>\"'`´]+", " ", texto)
    return " ".join(texto.split()).strip()


class SpeechRecognizer:
    def __init__(
        self,
        model_size: str = MODEL_SIZE,
        device: str = DEVICE,
        compute_type: str = COMPUTE_TYPE,
        language: str = LANGUAGE,
    ):
        self.language = language
        self.model = self._load_model(model_size, device, compute_type)

    def _load_model(self, model_size: str, device: str, compute_type: str) -> WhisperModel:
        if device == "auto":
            try:
                return WhisperModel(model_size, device="cuda", compute_type="float16")
            except Exception:
                return WhisperModel(model_size, device="cpu", compute_type="int8")

        resolved_compute = compute_type
        if compute_type == "auto":
            resolved_compute = "float16" if device == "cuda" else "int8"

        return WhisperModel(model_size, device=device, compute_type=resolved_compute)

    def record_audio(
        self,
        max_seconds: float = MAX_SECONDS,
        silence_threshold: float = SILENCE_THRESHOLD,
        silence_duration: float = SILENCE_DURATION,
    ) -> np.ndarray:
        chunk_duration = 0.1
        chunk_samples = int(SAMPLE_RATE * chunk_duration)
        max_chunks = int(max_seconds / chunk_duration)
        silence_chunks_limit = int(silence_duration / chunk_duration)

        frames = []
        speech_started = False
        silent_chunks = 0

        print("🎤 Escuchando... habla ahora.")
        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            blocksize=chunk_samples,
        ) as stream:
            start_time = time.monotonic()
            for _ in range(max_chunks):
                data, _ = stream.read(chunk_samples)
                chunk = data[:, 0].copy()
                frames.append(chunk)

                rms = float(np.sqrt(np.mean(np.square(chunk))))
                if rms >= silence_threshold:
                    speech_started = True
                    silent_chunks = 0
                elif speech_started:
                    silent_chunks += 1
                    if silent_chunks >= silence_chunks_limit:
                        break
                elif (time.monotonic() - start_time) > max_seconds:
                    break

        if not frames:
            return np.array([], dtype=np.float32)

        audio = np.concatenate(frames).astype(np.float32)
        return np.clip(audio, -1.0, 1.0)

    def transcribe_audio(self, audio: np.ndarray) -> str:
        if audio.size == 0:
            return ""

        overall_rms = float(np.sqrt(np.mean(np.square(audio))))
        if overall_rms < MIN_AUDIO_RMS:
            return ""

        segments, _ = self.model.transcribe(
            audio,
            language=self.language,
            beam_size=5,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500},
            condition_on_previous_text=False,
            no_speech_threshold=0.6,
            log_prob_threshold=-1.0,
            compression_ratio_threshold=2.2,
            temperature=0.0,
        )

        partes = []
        for seg in segments:
            if getattr(seg, "no_speech_prob", 0.0) > 0.65:
                continue
            if getattr(seg, "avg_logprob", 0.0) < -1.2:
                continue
            texto = limpiar_transcripcion(seg.text)
            if texto:
                partes.append(texto)

        return " ".join(partes).strip()

    def listen_once(self) -> str:
        audio = self.record_audio()
        return self.transcribe_audio(audio)


if __name__ == "__main__":
    recognizer = SpeechRecognizer()
    text = recognizer.listen_once()
    print(f"Transcripción limpia: '{text}'")