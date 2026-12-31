"""Voz a texto con Deepgram. Sin DEEPGRAM_API_KEY las notas de voz quedan desactivadas."""
import logging

import httpx

from app import config

MAX_SECONDS = 90
URL = "https://api.deepgram.com/v1/listen"
log = logging.getLogger("stt")


def transcribe(audio: bytes) -> str | None:
    """Texto del audio, o None si no se pudo."""
    key = config.get("DEEPGRAM_API_KEY")
    if not key:
        return None
    try:
        response = httpx.post(
            URL, content=audio, timeout=30,
            params={"model": "nova-3", "language": "es", "smart_format": "true"},
            headers={"Authorization": f"Token {key}", "Content-Type": "application/octet-stream"})
        response.raise_for_status()
        return response.json()["results"]["channels"][0]["alternatives"][0]["transcript"].strip() or None
    except Exception:
        log.exception("No se pudo transcribir el audio")
        return None
