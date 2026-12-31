from datetime import datetime, timedelta

from app import db
from app.services import booking


def next_slot(workshop_id: int, service_id: int = 1, skip_days: int = 1) -> datetime:
    """Primer hueco libre a partir de mañana (las pruebas no dependen de la hora)."""
    with db.tenant(workshop_id) as conn:
        day = booking.now(conn).date() + timedelta(days=skip_days)
        while True:
            slots = booking.available_slots(conn, service_id, day)
            if slots:
                return slots[0]
            day += timedelta(days=1)


def customer_id(workshop_id: int, name: str) -> int:
    with db.tenant(workshop_id) as conn:
        return conn.execute("SELECT id FROM customer WHERE name = %s", (name,)).fetchone()["id"]
