"""Cliente mínimo de la API de bots de Telegram. Cada taller usa su propio token."""
import logging

import httpx

from app import config

log = logging.getLogger("telegram")


def call(slug: str, method: str, http_timeout: float = 20, **payload):
    token = config.bot_token(slug)
    if not token:
        return None
    try:
        data = httpx.post(f"https://api.telegram.org/bot{token}/{method}",
                          json=payload, timeout=http_timeout).json()
    except (httpx.HTTPError, ValueError) as error:
        log.warning("Telegram %s falló: %s", method, type(error).__name__)  # sin el token
        return None
    if not data.get("ok"):
        log.warning("Telegram %s: %s", method, data.get("description"))
        return None
    return data["result"]


def send(slug: str, chat_id: str, text: str, buttons=(), ask_contact: bool = False):
    """Devuelve el id del mensaje enviado, o None si no se pudo."""
    payload = {"chat_id": chat_id, "text": text[:4000]}
    if ask_contact:
        payload["reply_markup"] = {"keyboard": [[{"text": "Compartir mi número", "request_contact": True}]],
                                   "one_time_keyboard": True, "resize_keyboard": True}
    elif buttons:
        payload["reply_markup"] = {"inline_keyboard": [[{"text": label, "callback_data": action}]
                                                       for label, action in buttons]}
    result = call(slug, "sendMessage", **payload)
    return result["message_id"] if result else None
