"""Quién está del otro lado.

Telegram: el cliente comparte su contacto y Telegram garantiza que el número es suyo.
Web: se manda un código por el bot del taller al Telegram ya vinculado a ese número.
"""
import secrets

from app.channels import telegram_api
from app.security import token_hash
from app.services import booking

MAX_ATTEMPTS = 5


def link_contact(conn, conversation_id: int, phone: str, name: str) -> int:
    customer_id = booking.customer_by_phone(conn, booking.normalize_phone(phone), name)
    conn.execute(
        """UPDATE conversation SET customer_id = %s, verified_until = now() + interval '30 days'
           WHERE id = %s AND channel = 'telegram'""", (customer_id, conversation_id))
    return customer_id


def request_code(conn, conversation_id: int, phone: str) -> None:
    """No devuelve nada a propósito: la respuesta es igual exista o no el número."""
    customer = conn.execute("SELECT id FROM customer WHERE phone = %s",
                            (booking.normalize_phone(phone),)).fetchone()
    if not customer:
        return
    chat = conn.execute(
        """SELECT external_id FROM conversation WHERE channel = 'telegram' AND customer_id = %s
           AND verified_until > now() ORDER BY updated_at DESC LIMIT 1""", (customer["id"],)).fetchone()
    mine = conn.execute(
        """SELECT attempts, expires_at > now() + interval '9 minutes' AS recent
           FROM verification_code WHERE conversation_id = %s AND expires_at > now()""",
        (conversation_id,)).fetchone()
    others = conn.execute(
        """SELECT count(*) AS n FROM verification_code
           WHERE customer_id = %s AND conversation_id <> %s AND expires_at > now()""",
        (customer["id"], conversation_id)).fetchone()["n"]
    blocked = mine and (mine["attempts"] >= MAX_ATTEMPTS or mine["recent"])  # no reenviar en bucle
    if not chat or blocked or others >= 3:
        return
    code = f"{secrets.randbelow(10**6):06d}"
    conn.execute(
        """INSERT INTO verification_code (workshop_id, conversation_id, customer_id, code_hash, expires_at)
           VALUES (current_setting('app.workshop_id')::int, %s, %s, %s, now() + interval '10 minutes')
           ON CONFLICT (workshop_id, conversation_id) DO UPDATE
           SET customer_id = excluded.customer_id, code_hash = excluded.code_hash,
               expires_at = excluded.expires_at,
               attempts = CASE WHEN verification_code.expires_at > now()
                               THEN verification_code.attempts ELSE 0 END""",
        (conversation_id, customer["id"], token_hash(code)))
    slug = conn.execute("SELECT slug FROM workshop").fetchone()["slug"]
    telegram_api.send(slug, chat["external_id"],
                      f"Tu código de verificación es {code}. Vence en 10 minutos. Si no lo pediste, ignóralo.")


def check_code(conn, conversation_id: int, code: str) -> bool:
    row = conn.execute(
        """UPDATE verification_code SET attempts = attempts + 1
           WHERE conversation_id = %s AND expires_at > now() AND attempts < %s RETURNING *""",
        (conversation_id, MAX_ATTEMPTS)).fetchone()
    if not row or not secrets.compare_digest(row["code_hash"], token_hash(code.strip())):
        return False
    conn.execute(
        """UPDATE conversation SET customer_id = %s, verified_until = now() + interval '1 hour'
           WHERE id = %s""", (row["customer_id"], conversation_id))
    conn.execute("DELETE FROM verification_code WHERE conversation_id = %s", (conversation_id,))
    return True
