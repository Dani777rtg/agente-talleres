"""Reglas de citas y descuento. Aquí decide el código; el modelo no calcula nada.

Todas las funciones reciben una conexión ya limitada a un taller (db.tenant).
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg

SLOT_STEP = timedelta(minutes=30)
MAX_DAYS_AHEAD = 60
MAX_FUTURE_PER_CUSTOMER = 3


class BookingError(Exception):
    """El mensaje se le puede mostrar al cliente tal cual."""


def normalize_phone(raw: str) -> str:
    digits = "".join(c for c in raw or "" if c.isdigit())
    if len(digits) == 10 and digits.startswith("3"):  # celular colombiano sin indicativo
        digits = "57" + digits
    if not 10 <= len(digits) <= 15:
        raise BookingError("Ese número de celular no parece válido.")
    return digits


def money(value: int) -> str:
    return "$" + f"{value:,}".replace(",", ".")


def workshop(conn) -> dict:
    return conn.execute("SELECT * FROM workshop").fetchone()


def now(conn) -> datetime:
    return datetime.now(ZoneInfo(workshop(conn)["timezone"]))


def services(conn) -> list[dict]:
    return conn.execute("SELECT * FROM service ORDER BY id").fetchall()


def service(conn, service_id: int) -> dict:
    row = conn.execute("SELECT * FROM service WHERE id = %s", (service_id,)).fetchone()
    if not row:
        raise BookingError("Ese servicio no existe en este taller.")
    return row


def hours(conn) -> dict[int, tuple]:
    rows = conn.execute("SELECT * FROM workshop_hours").fetchall()
    return {r["weekday"]: (r["opens"], r["closes"]) for r in rows}


def available_slots(conn, service_id: int, day: date, current: datetime | None = None) -> list[datetime]:
    current = current or now(conn)
    opening = hours(conn).get(day.weekday())
    if not opening or not current.date() <= day <= current.date() + timedelta(days=MAX_DAYS_AHEAD):
        return []
    duration = timedelta(minutes=service(conn, service_id)["duration_min"])
    start = datetime.combine(day, opening[0], current.tzinfo)
    end = datetime.combine(day, opening[1], current.tzinfo)
    busy = conn.execute(
        """SELECT lower(period) AS a, upper(period) AS b FROM appointment
           WHERE status = 'confirmed' AND period && tstzrange(%s, %s)""", (start, end)).fetchall()
    slots = []
    while start + duration <= end:
        if start > current and all(start + duration <= x["a"] or start >= x["b"] for x in busy):
            slots.append(start)
        start += SLOT_STEP
    return slots


def check_slot(conn, service_id: int, start: datetime, current: datetime | None = None) -> None:
    current = current or now(conn)
    if start <= current:
        raise BookingError("Esa fecha ya pasó.")
    if start.date() > current.date() + timedelta(days=MAX_DAYS_AHEAD):
        raise BookingError(f"Solo se agenda hasta {MAX_DAYS_AHEAD} días adelante.")
    if start not in available_slots(conn, service_id, start.date(), current):
        raise BookingError("Ese horario no está disponible.")


def completed_visits(conn, customer_id: int) -> int:
    return conn.execute(
        """SELECT count(*) AS n FROM appointment
           WHERE customer_id = %s AND status = 'confirmed' AND upper(period) <= now()""",
        (customer_id,)).fetchone()["n"]


def discount_for(conn, customer_id: int | None, verified: bool) -> int:
    """Solo un cliente con identidad verificada recibe descuento."""
    if not customer_id or not verified:
        return 0
    w = workshop(conn)
    return w["discount_percent"] if completed_visits(conn, customer_id) >= w["frequent_visits"] else 0


def customer_by_phone(conn, phone: str, name: str) -> int:
    """Crea el cliente si no existe; nunca cambia el nombre de uno existente."""
    conn.execute(
        """INSERT INTO customer (workshop_id, name, phone)
           VALUES (current_setting('app.workshop_id')::int, %s, %s)
           ON CONFLICT (workshop_id, phone) DO NOTHING""", (name, phone))
    return conn.execute("SELECT id FROM customer WHERE phone = %s", (phone,)).fetchone()["id"]


def book(conn, *, customer_id: int, contact_name: str, service_id: int, start: datetime,
         idempotency_key: str, verified: bool) -> dict:
    previous = conn.execute("SELECT * FROM appointment WHERE idempotency_key = %s",
                            (idempotency_key,)).fetchone()
    if previous:  # doble clic o mensaje reenviado
        return previous
    future = conn.execute(
        """SELECT count(*) AS n FROM appointment
           WHERE customer_id = %s AND status = 'confirmed' AND lower(period) > now()""",
        (customer_id,)).fetchone()["n"]
    if future >= MAX_FUTURE_PER_CUSTOMER:
        raise BookingError(f"Ya hay {MAX_FUTURE_PER_CUSTOMER} citas pendientes con ese número. Para otra, cancela una o pide hablar con una persona.")
    check_slot(conn, service_id, start)
    item = service(conn, service_id)
    percent = discount_for(conn, customer_id, verified)
    final = item["price_cop"] * (100 - percent) // 100
    try:
        with conn.transaction():  # savepoint: un cruce no tumba la transacción de afuera
            return conn.execute(
                """INSERT INTO appointment (workshop_id, customer_id, service_id, period,
                       base_price, discount_percent, final_price, contact_name, idempotency_key)
                   VALUES (current_setting('app.workshop_id')::int, %s, %s, tstzrange(%s, %s),
                           %s, %s, %s, %s, %s) RETURNING *""",
                (customer_id, service_id, start, start + timedelta(minutes=item["duration_min"]),
                 item["price_cop"], percent, final, contact_name, idempotency_key)).fetchone()
    except psycopg.errors.ExclusionViolation:
        # Alguien tomó el horario entre la consulta y la escritura.
        raise BookingError("Ese horario se acaba de ocupar.") from None


def upcoming(conn, customer_id: int) -> list[dict]:
    return conn.execute(
        """SELECT a.id, lower(a.period) AS starts, a.final_price, a.discount_percent, s.name AS service
           FROM appointment a JOIN service s ON s.workshop_id = a.workshop_id AND s.id = a.service_id
           WHERE a.customer_id = %s AND a.status = 'confirmed' AND lower(a.period) > now()
           ORDER BY starts""", (customer_id,)).fetchall()


def cancel(conn, appointment_id: int, customer_id: int | None = None) -> None:
    """Con customer_id solo cancela citas de ese cliente. Sin él, es el personal."""
    query = """UPDATE appointment SET status = 'cancelled'
               WHERE id = %s AND status = 'confirmed' AND upper(period) > now()"""
    params = [appointment_id]
    if customer_id is not None:
        query += " AND customer_id = %s"
        params.append(customer_id)
    if conn.execute(query, params).rowcount != 1:
        raise BookingError("No encontré esa cita entre las pendientes.")
