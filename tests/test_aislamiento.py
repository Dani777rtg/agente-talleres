"""La base de datos, por sí sola, impide que un taller vea o toque lo de otro."""
import psycopg
import pytest

from app import db


@pytest.mark.parametrize("table", ["customer", "appointment", "service", "workshop_hours",
                                   "conversation", "message"])
def test_un_taller_solo_ve_sus_filas(table):
    with db.tenant(1) as conn:
        rows = conn.execute(f"SELECT DISTINCT workshop_id FROM {table}").fetchall()
    assert all(r["workshop_id"] == 1 for r in rows)


def test_consulta_sin_filtro_no_trae_al_otro_taller():
    with db.tenant(1) as conn:
        assert conn.execute("SELECT * FROM customer WHERE workshop_id = 2").fetchall() == []
        names = [r["name"] for r in conn.execute("SELECT name FROM customer").fetchall()]
    assert "Carla Ejemplo" not in names


def test_no_se_puede_escribir_en_otro_taller():
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with db.tenant(1) as conn:
            conn.execute("INSERT INTO customer (workshop_id, name, phone) VALUES (2, 'x', '1')")


def test_llave_foranea_compuesta_impide_mezclar_talleres():
    with db.tenant(2) as conn:
        foreign = conn.execute("SELECT id FROM customer WHERE name = 'Carla Ejemplo'").fetchone()["id"]
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with db.tenant(1) as conn:
            conn.execute(
                """INSERT INTO appointment (workshop_id, customer_id, service_id, period,
                       base_price, final_price, contact_name, idempotency_key)
                   VALUES (1, %s, 1, tstzrange(now(), now() + interval '1 hour'), 1, 1, 'x', 'k')""",
                (foreign,))


def test_sin_taller_fijado_no_se_ve_nada():
    with db._pool("taller_app").connection() as conn:
        assert conn.execute("SELECT * FROM customer").fetchall() == []


def test_el_mismo_telefono_en_dos_talleres_son_dos_clientes():
    with db.platform() as conn:
        rows = conn.execute("SELECT workshop_id FROM customer WHERE phone = '573000000001'").fetchall()
    assert sorted(r["workshop_id"] for r in rows) == [1, 2]
