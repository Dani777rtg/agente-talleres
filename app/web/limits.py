"""Límite de peticiones en memoria (suficiente para un solo proceso)."""
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

_hits: dict[str, deque] = defaultdict(deque)


def limit(request: Request, bucket: str, maximum: int, seconds: int = 60) -> None:
    key = f"{bucket}:{request.client.host if request.client else '-'}"
    now, hits = time.monotonic(), _hits[key]
    while hits and now - hits[0] > seconds:
        hits.popleft()
    if len(hits) >= maximum:
        raise HTTPException(429, "Demasiadas peticiones. Espera un momento.")
    hits.append(now)


def reset() -> None:
    _hits.clear()
