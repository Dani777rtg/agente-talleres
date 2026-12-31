"""Voz a texto con faster-whisper (gratis, corre en el mismo servidor).

WHISPER_MODEL vacío lo desactiva. El paquete es opcional: requirements-voz.txt.
"""
import io
import logging
import threading

from app import config

MAX_SECONDS = 90
_model, _lock = None, threading.Lock()
log = logging.getLogger("stt")


def transcribe(audio: bytes) -> str | None:
    """Texto del audio, o None si no se pudo."""
    global _model
    name = config.get("WHISPER_MODEL")
    if not name:
        return None
    try:
        with _lock:  # un audio a la vez: cuida la memoria del servidor
            if _model is None:
                from faster_whisper import WhisperModel
                _model = WhisperModel(name, device="cpu", compute_type="int8")
            segments, _ = _model.transcribe(io.BytesIO(audio), language="es", vad_filter=True)
            return " ".join(s.text.strip() for s in segments).strip() or None
    except Exception:
        log.exception("No se pudo transcribir el audio")
        return None
