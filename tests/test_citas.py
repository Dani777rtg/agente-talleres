from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest

from app import db
from app.services import booking
from tests.helpers import customer_id, next_slot


def book(workshop_id, name, start, key, service_id=1, verified=True):
    cid = customer_id(workshop_id, name)
    with db.tenant(workshop_id) as conn:
        return booking.book(conn, customer_id=cid, contact_name=name, service_id=service_id,
                            start=start, idempotency_key=key, verified=verified)


def test_agendar_consultar_y_cancelar():
    start = next_slot(1)
    appt = book(1, "Beto Ficticio", start, "a")
    cid = customer_id(1, "Beto Ficticio")
    with db.tenant(1) as conn:
        assert [a["id"] for a in booking.upcoming(conn, cid)] == [appt["id"]]
        booking.cancel(conn, appt["id"], cid)
        assert booking.upcoming(conn, cid) == []
        assert start in booking.available_slots(conn, 1, start.date())


def test_no_se_cruzan_citas():
    start = next_slot(1, service_id=2)  # 60 minutos
    book(1, "Beto Ficticio", start, "a", service_id=2)
    with pytest.raises(booking.BookingError):
        book(1, "Ana Prueba", start + timedelta(minutes=30), "b")


def test_dos_personas_a_la_vez_solo_una_gana():
    """Se salta la validación previa: la garantía tiene que estar en la base."""
    start = next_slot(1)
    ids = [customer_id(1, n) for n in ("Ana Prueba", "Beto Ficticio")]
    barrier = Barrier(2)

    def insert(i):
        with db.tenant(1) as conn:
            barrier.wait()
            conn.execute(
                """INSERT INTO appointment (workshop_id, customer_id, service_id, period,
                       base_price, final_price, contact_name, idempotency_key)
                   VALUES (1, %s, 1, tstzrange(%s, %s), 1, 1, 'x', %s)""",
                (ids[i], start, start + timedelta(minutes=30), f"race-{i}"))
        return True

    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(insert, i) for i in range(2)]
    results = [f.exception() is None for f in futures]
    assert sorted(results) == [False, True]


def test_cada_taller_tiene_su_propia_agenda():
    start = next_slot(1)
    book(1, "Ana Prueba", start, "a")
    book(2, "Ana Prueba", start, "b")


def test_repetir_la_confirmacion_no_duplica():
    start = next_slot(1)
    assert book(1, "Beto Ficticio", start, "k")["id"] == book(1, "Beto Ficticio", start, "k")["id"]


def test_fuera_de_horario_o_en_el_pasado():
    start = next_slot(1)
    for bad in (start.replace(hour=3), start - timedelta(days=30)):
        with pytest.raises(booking.BookingError):
            book(1, "Beto Ficticio", bad, "x")


def test_nadie_cancela_la_cita_de_otro():
    appt = book(1, "Beto Ficticio", next_slot(1), "a")
    other = customer_id(1, "Ana Prueba")
    with pytest.raises(booking.BookingError):
        with db.tenant(1) as conn:
            booking.cancel(conn, appt["id"], other)


@pytest.mark.parametrize("workshop_id,name,verified,expected", [
    (1, "Ana Prueba", True, 10),      # 3 visitas en El Pistón
    (1, "Beto Ficticio", True, 0),    # 1 visita
    (2, "Ana Prueba", True, 0),       # sus visitas en el otro taller no cuentan
    (2, "Carla Ejemplo", True, 15),
    (1, "Ana Prueba", False, 0),      # sin verificar no hay descuento
])
def test_descuento_de_cliente_frecuente(workshop_id, name, verified, expected):
    appt = book(workshop_id, name, next_slot(workshop_id), "d", verified=verified)
    assert appt["discount_percent"] == expected
    assert appt["final_price"] == appt["base_price"] * (100 - expected) // 100
