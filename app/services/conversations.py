"""Conversaciones, mensajes y el paso a una persona."""
from app.channels import telegram_api


def get_or_create(conn, channel: str, external_id: str) -> dict:
    conn.execute(
        """INSERT INTO conversation (workshop_id, channel, external_id)
           VALUES (current_setting('app.workshop_id')::int, %s, %s)
           ON CONFLICT (workshop_id, channel, external_id) DO NOTHING""", (channel, external_id))
    return conn.execute("SELECT * FROM conversation WHERE channel = %s AND external_id = %s",
                        (channel, external_id)).fetchone()


def get(conn, conversation_id: int, lock: bool = False) -> dict | None:
    return conn.execute("SELECT * FROM conversation WHERE id = %s" + (" FOR UPDATE" if lock else ""),
                        (conversation_id,)).fetchone()


def verified(conversation: dict, current) -> bool:
    return bool(conversation["customer_id"] and conversation["verified_until"]
                and conversation["verified_until"] > current)


def add_message(conn, conversation_id: int, sender: str, content: str) -> int:
    conn.execute("UPDATE conversation SET updated_at = now() WHERE id = %s", (conversation_id,))
    return conn.execute(
        """INSERT INTO message (workshop_id, conversation_id, sender, content)
           VALUES (current_setting('app.workshop_id')::int, %s, %s, %s) RETURNING id""",
        (conversation_id, sender, content[:4000])).fetchone()["id"]


def history(conn, conversation_id: int, limit: int = 12) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM message WHERE conversation_id = %s ORDER BY id DESC LIMIT %s",
        (conversation_id, limit)).fetchall()
    return rows[::-1]


def notify_staff(conn, conversation_id: int, headline: str) -> None:
    """Aviso al grupo o chat del personal. Responder a ese mensaje le escribe al cliente."""
    w = conn.execute("SELECT * FROM workshop").fetchone()
    if not w["staff_chat_id"]:
        return  # sin Telegram configurado, el personal atiende desde el panel
    conversation = get(conn, conversation_id)
    who = "cliente web"
    if conversation["customer_id"]:
        customer = conn.execute("SELECT name, phone FROM customer WHERE id = %s",
                                (conversation["customer_id"],)).fetchone()
        who = f"{customer['name']} (+{customer['phone']})"
    labels = {"customer": "Cliente", "bot": "Agente", "staff": "Personal"}
    lines = "\n".join(f"{labels[m['sender']]}: {m['content'][:300]}"
                      for m in history(conn, conversation_id, 10))
    text = (f"{headline}\nConversación #{conversation_id} · {who}\n\n{lines}\n\n"
            "Responde a este mensaje para contestarle. Escribe /cerrar respondiendo para devolverlo al agente.")
    message_id = telegram_api.send(w["slug"], w["staff_chat_id"], text)
    if message_id:
        conn.execute(
            """INSERT INTO staff_relay VALUES (current_setting('app.workshop_id')::int, %s, %s, %s)
               ON CONFLICT DO NOTHING""", (w["staff_chat_id"], message_id, conversation_id))


def hand_off(conn, conversation_id: int, reason: str) -> None:
    conn.execute(
        """UPDATE conversation SET status = 'human', handoff_reason = %s, pending = NULL,
               unknown_count = 0 WHERE id = %s""", (reason[:200], conversation_id))
    notify_staff(conn, conversation_id, f"Un cliente necesita atención. Motivo: {reason[:200]}")


def return_to_bot(conn, conversation_id: int) -> None:
    conn.execute("UPDATE conversation SET status = 'bot', handoff_reason = NULL WHERE id = %s",
                 (conversation_id,))


def staff_reply(conn, conversation_id: int, text: str) -> bool:
    conversation = get(conn, conversation_id)
    if not conversation:
        return False
    add_message(conn, conversation_id, "staff", text)
    if conversation["channel"] == "telegram":
        slug = conn.execute("SELECT slug FROM workshop").fetchone()["slug"]
        telegram_api.send(slug, conversation["external_id"], text)
    return True
