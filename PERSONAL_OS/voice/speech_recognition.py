import re
import time
from collections import deque
import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

# ------------------------------------------------------------
# CONFIGURACIÓN OPTIMIZADA PARA RYZEN 5 3500U (CPU + BAJO CALOR)
# ------------------------------------------------------------
LANGUAGE = "es"
MODEL_SIZE = "base"           # Usa "tiny" si quieres aún menos consumo/temperatura
DEVICE = "cpu"
COMPUTE_TYPE = "int8"
CPU_THREADS = 2

SAMPLE_RATE = 16000
MAX_SECONDS = 6
SILENCE_DURATION = 0.85
SILENCE_THRESHOLD = 0.015     # Sube a 0.020 si hay ruido ambiente que active el micro solo
MIN_AUDIO_RMS = 0.008

INITIAL_PROMPT = (
    "Comandos de voz en español: abre Chrome, cierra Chrome, abre documentos, "
    "abre Calculadora, abre Obsidian, abre Visual Studio Code, abre Personal OS, "
    "busca la carpeta PhD, busca un archivo que contenga, abre el juego, "
    "prepara mi entorno de programación, actualiza el índice."
)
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

    texto = re.sub(r"[¿?¡!@#$%^&*~_=+|<>\"'`´]+", " ", texto)
    return " ".join(texto.split()).strip()


class SpeechRecognizer:
    def __init__(
        self,
        model_size: str = MODEL_SIZE,
        device: str = DEVICE,
        compute_type: str = COMPUTE_TYPE,
        language: str = LANGUAGE,
        cpu_threads: int = CPU_THREADS,
    ):
        self.language = language
        self.model = WhisperModel(
            model_size,
            device=device,
            compute_type=compute_type,
            cpu_threads=cpu_threads,
            num_workers=1,
        )

    def _record(
        self,
        wait_indefinitely: bool,
        max_seconds: float = MAX_SECONDS,
        silence_threshold: float = SILENCE_THRESHOLD,
        silence_duration: float = SILENCE_DURATION,
    ) -> np.ndarray:
        chunk_duration = 0.1
        chunk_samples = int(SAMPLE_RATE * chunk_duration)
        max_chunks = int(max_seconds / chunk_duration)
        silence_chunks_limit = int(silence_duration / chunk_duration)

        # Guarda 0.4s previos para no cortar la primera sílaba al empezar a hablar
        pre_buffer = deque(maxlen=4)
        frames = []
        speech_started = False
        consecutive_speech = 0
        last_speech_idx = 0
        silent_chunks = 0
        wait_start = time.monotonic()

        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            blocksize=chunk_samples,
        ) as stream:
            # Calibrar 0.3s de ruido ambiente (ventilador / música)
            noise_samples = []
            for _ in range(3):
                n_data, _ = stream.read(chunk_samples)
                noise_samples.append(float(np.sqrt(np.mean(np.square(n_data[:, 0])))))
            ambient_rms = float(np.mean(noise_samples)) if noise_samples else 0.0
            effective_threshold = max(silence_threshold, min(ambient_rms * 2.0, 0.06))
            
            while True:
                data, _ = stream.read(chunk_samples)
                chunk = data[:, 0].copy()
                rms = float(np.sqrt(np.mean(np.square(chunk))))

                if not speech_started:
                    pre_buffer.append(chunk)
                    if rms >= effective_threshold:
                        consecutive_speech += 1
                        # Exige 0.2s seguidos de voz para ignorar clics o golpes cortos
                        if consecutive_speech >= 2:
                            speech_started = True
                            frames.extend(pre_buffer)
                            last_speech_idx = len(frames) - 1
                            silent_chunks = 0
                    else:
                        consecutive_speech = 0

                    if not wait_indefinitely and (time.monotonic() - wait_start) > max_seconds:
                        return np.array([], dtype=np.float32)
                    continue

                frames.append(chunk)
                if rms >= effective_threshold:
                    last_speech_idx = len(frames) - 1
                    silent_chunks = 0
                else:
                    silent_chunks += 1
                    if silent_chunks >= silence_chunks_limit:
                        break

                if len(frames) >= max_chunks:
                    break

        end_idx = min(len(frames), last_speech_idx + 3)
        audio = np.concatenate(frames[:end_idx]).astype(np.float32)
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
            beam_size=1,
            best_of=1,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 400},
            condition_on_previous_text=False,
            no_speech_threshold=0.6,
            log_prob_threshold=-1.0,
            compression_ratio_threshold=2.2,
            temperature=0.0,
            initial_prompt=INITIAL_PROMPT,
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
        print("🎤 Escuchando... habla ahora.")
        audio = self._record(wait_indefinitely=False)
        return self.transcribe_audio(audio)

    def wait_and_listen(self) -> str:
        """Espera pasiva para segundo plano: no usa Whisper hasta detectar voz real."""
        audio = self._record(wait_indefinitely=True)
        return self.transcribe_audio(audio)