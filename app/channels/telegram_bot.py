"""Bot de Telegram: un bot (y un hilo) por taller, con long polling."""
import logging
import secrets
import threading

import httpx

from app import config, db
from app.agent import core, texts
from app.channels import stt, telegram_api
from app.services import booking, conversations, identity

log = logging.getLogger("telegram")
HUMAN_BUTTON = [("Hablar con una persona", "human")]


def deliver(slug: str, chat_id: str, reply: core.Reply) -> None:
    if reply.text:
        telegram_api.send(slug, chat_id, reply.text, reply.buttons or HUMAN_BUTTON, reply.ask_contact)


def download(slug: str, file_id: str) -> bytes | None:
    info = telegram_api.call(slug, "getFile", file_id=file_id)
    if not info or info.get("file_size", 0) > 3_000_000:
        return None
    try:
        url = f"https://api.telegram.org/file/bot{config.bot_token(slug)}/{info['file_path']}"
        return httpx.get(url, timeout=30).raise_for_status().content
    except httpx.HTTPError:
        log.warning("No se pudo descargar el audio")
        return None


def handle_update(workshop_id: int, slug: str, update: dict) -> None:
    with db.tenant(workshop_id) as conn:
        fresh = conn.execute(
            """INSERT INTO processed_update VALUES (%s, %s) ON CONFLICT DO NOTHING""",
            (workshop_id, update["update_id"])).rowcount
    if not fresh:
        return  # Telegram lo reenvió
    if query := update.get("callback_query"):
        telegram_api.call(slug, "answerCallbackQuery", callback_query_id=query["id"])
        message = query.get("message") or {}
        if message.get("chat", {}).get("type") == "private":
            chat_id = str(message["chat"]["id"])
            deliver(slug, chat_id, core.handle_action(workshop_id, "telegram", chat_id, query.get("data", "")))
        return
    if message := update.get("message"):
        handle_message(workshop_id, slug, message)


def handle_message(workshop_id: int, slug: str, message: dict) -> None:
    chat_id = str(message["chat"]["id"])
    text = message.get("text", "")
    if text.startswith("/vincular"):
        link_staff(workshop_id, slug, chat_id, text)
        return
    if (original := message.get("reply_to_message")) and staff_message(workshop_id, slug, chat_id,
                                                                     original["message_id"], text):
        return
    if message["chat"].get("type") != "private":
        return  # en grupos solo se atienden las respuestas del personal

    if contact := message.get("contact"):
        # Solo vale el contacto propio; reenviar el de otra persona no sirve.
        if contact.get("user_id") != message["from"]["id"]:
            telegram_api.send(slug, chat_id, "Ese contacto no es el tuyo. Usa el botón «Compartir mi número».",
                              ask_contact=True)
            return
        with db.tenant(workshop_id) as conn:
            conversation = conversations.get_or_create(conn, "telegram", chat_id)
            identity.link_contact(conn, conversation["id"], contact["phone_number"],
                                  contact.get("first_name", "Cliente")[:80])
            w = booking.workshop(conn)
        telegram_api.call(slug, "sendMessage", chat_id=chat_id, reply_markup={"remove_keyboard": True},
                          text=texts.say(w, "¡Gracias! Número confirmado. Dime qué cita quieres.",
                                         "Gracias, su número quedó confirmado. Indíqueme qué cita desea."))
        return

    if audio := message.get("voice") or message.get("audio"):
        data = download(slug, audio["file_id"]) if audio.get("duration", 0) <= stt.MAX_SECONDS else None
        text = stt.transcribe(data) if data else None
        if not text:
            telegram_api.send(slug, chat_id, "No pude entender el audio. ¿Lo repites más corto o lo escribes?")
            return
        telegram_api.send(slug, chat_id, f"Escuché: «{text[:500]}»")

    if text == "/start":
        with db.tenant(workshop_id) as conn:
            w = booking.workshop(conn)
        telegram_api.send(slug, chat_id, w["greeting"], HUMAN_BUTTON)
    elif text:
        deliver(slug, chat_id, core.handle_text(workshop_id, "telegram", chat_id, text))


def link_staff(workshop_id: int, slug: str, chat_id: str, text: str) -> None:
    code = text.partition(" ")[2].strip()
    with db.tenant(workshop_id) as conn:
        expected = booking.workshop(conn)["staff_link_code"]
        ok = secrets.compare_digest(code.encode(), expected.encode())
        if ok:
            conn.execute("UPDATE workshop SET staff_chat_id = %s", (chat_id,))
    telegram_api.send(slug, chat_id, "Este chat recibirá los avisos del taller." if ok else "Código incorrecto.")


def staff_message(workshop_id: int, slug: str, chat_id: str, replied_to: int, text: str) -> bool:
    """True si era una respuesta del personal a un aviso."""
    with db.tenant(workshop_id) as conn:
        if booking.workshop(conn)["staff_chat_id"] != chat_id:
            return False
        row = conn.execute("SELECT conversation_id FROM staff_relay WHERE chat_id = %s AND message_id = %s",
                           (chat_id, replied_to)).fetchone()
        if not row:
            return False
        if text.strip() == "/cerrar":
            conversations.return_to_bot(conn, row["conversation_id"])
            answer = "Listo, la conversación volvió al agente."
        elif text:
            conversations.staff_reply(conn, row["conversation_id"], text)
            answer = "Enviado al cliente."
        else:
            answer = "Solo puedo reenviar texto."
    telegram_api.send(slug, chat_id, answer)
    return True


def poll(workshop_id: int, slug: str, stop: threading.Event) -> None:
    offset = 0
    telegram_api.call(slug, "deleteWebhook")
    while not stop.is_set():
        updates = telegram_api.call(slug, "getUpdates", http_timeout=40, timeout=30, offset=offset,
                                    allowed_updates=["message", "callback_query"])
        if updates is None:
            stop.wait(5)
            continue
        for update in updates:
            offset = update["update_id"] + 1
            try:
                handle_update(workshop_id, slug, update)
            except Exception:
                log.exception("Fallo procesando un mensaje de %s", slug)


def start(stop: threading.Event) -> None:
    for workshop in db.public_workshops():
        if config.bot_token(workshop["slug"]):
            threading.Thread(target=poll, args=(workshop["id"], workshop["slug"], stop), daemon=True).start()
            log.info("Bot de %s activo", workshop["slug"])
