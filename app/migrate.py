"""Crea la base, los roles, el esquema y los datos inventados.

    python -m app.migrate           # crea lo que falte
    python -m app.migrate --reset   # borra todo y vuelve a empezar
"""
import secrets
import sys
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import psycopg
from psycopg import sql

from app import config
from app.security import hash_password

WORKSHOPS = [
    dict(id=1, slug="el-piston", name="Taller El Pistón", register="tu",
         style="Familiar y de barrio. Tutea, cercano, con humor paisa suave.",
         greeting="¡Quiubo! Bienvenido a Taller El Pistón. ¿En qué te colaboro?",
         service_word="servicios", part_word="repuestos", discount=10, visits=3,
         days=range(0, 6), opens=time(8), closes=time(17),
         services=[("Cambio de aceite y filtro", 90000, 30), ("Revisión de frenos", 70000, 60),
                   ("Alineación y balanceo", 110000, 90), ("Sincronización", 180000, 120),
                   ("Cambio de kit de embrague", 650000, 240)]),
    dict(id=2, slug="autopro", name="AutoPro Centro", register="usted",
         style="Formal y de marca. Trata de usted, directo y profesional.",
         greeting="Bienvenido a AutoPro Centro. ¿En qué podemos servirle?",
         service_word="mantenimientos", part_word="insumos", discount=15, visits=4,
         days=range(0, 5), opens=time(7), closes=time(19),
         services=[("Cambio de aceite sintético", 160000, 60), ("Diagnóstico por escáner", 95000, 30),
                   ("Mantenimiento preventivo 10.000 km", 420000, 180),
                   ("Cambio de pastillas de freno", 230000, 90), ("Carga de aire acondicionado", 190000, 60)]),
]

# Clientes inventados. Ana va a los dos talleres.
CUSTOMERS = [(1, "Ana Prueba", "573000000001", 3), (1, "Beto Ficticio", "573000000002", 1),
             (2, "Ana Prueba", "573000000001", 1), (2, "Carla Ejemplo", "573000000003", 4)]

DEMO_PASSWORDS = {"admin": "admin-demo-2026", "piston": "piston-demo-2026", "autopro": "autopro-demo-2026"}


def ensure_database_and_roles() -> None:
    name = config.get("DB_NAME", "talleres")
    admin_url = config.db_url("owner").replace(f"dbname={name}", "dbname=postgres")
    with psycopg.connect(admin_url, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        for role, variable in (("taller_app", "DB_APP_PASSWORD"), ("taller_admin", "DB_ADMIN_PASSWORD")):
            exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
            verb = sql.SQL("ALTER" if exists else "CREATE")
            conn.execute(sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(
                verb, sql.Identifier(role), sql.Literal(config.get(variable, "local-only"))))


def seed(conn: psycopg.Connection) -> None:
    for w in WORKSHOPS:
        conn.execute(
            """INSERT INTO workshop (id, slug, name, register, style, greeting, service_word,
                   part_word, discount_percent, frequent_visits, staff_link_code)
               VALUES (%(id)s, %(slug)s, %(name)s, %(register)s, %(style)s, %(greeting)s,
                   %(service_word)s, %(part_word)s, %(discount)s, %(visits)s, %(code)s)""",
            {**w, "code": secrets.token_hex(4)})
        for day in w["days"]:
            closes = time(13) if day == 5 else w["closes"]
            conn.execute("INSERT INTO workshop_hours VALUES (%s, %s, %s, %s)",
                         (w["id"], day, w["opens"], closes))
        for number, (name, price, minutes) in enumerate(w["services"], 1):
            conn.execute("INSERT INTO service VALUES (%s, %s, %s, %s, %s)",
                         (w["id"], number, name, price, minutes))

    # Visitas pasadas para que haya clientes frecuentes desde el primer día.
    tz = ZoneInfo("America/Bogota")
    slot = 0
    for workshop_id, name, phone, visits in CUSTOMERS:
        customer_id = conn.execute(
            "INSERT INTO customer (workshop_id, name, phone) VALUES (%s, %s, %s) RETURNING id",
            (workshop_id, name, phone)).fetchone()[0]
        for _ in range(visits):
            slot += 1
            start = datetime.combine(datetime.now(tz).date() - timedelta(days=7 * slot), time(9), tz)
            conn.execute(
                """INSERT INTO appointment (workshop_id, customer_id, service_id, period,
                       base_price, final_price, contact_name, idempotency_key)
                   SELECT %(w)s, %(c)s, 1, tstzrange(%(s)s, %(s)s + make_interval(mins => duration_min)),
                       price_cop, price_cop, %(n)s, %(k)s FROM service WHERE workshop_id = %(w)s AND id = 1""",
                {"w": workshop_id, "c": customer_id, "s": start, "n": name, "k": f"seed-{slot}"})

    for username, role, workshop_id in (("admin", "platform", None), ("piston", "staff", 1),
                                        ("autopro", "staff", 2)):
        password = config.get(f"PANEL_PASSWORD_{username.upper()}", DEMO_PASSWORDS[username])
        conn.execute("INSERT INTO panel_user VALUES (%s, %s, %s, %s)",
                     (username, hash_password(password), role, workshop_id))


def migrate(reset: bool = False) -> None:
    ensure_database_and_roles()
    with psycopg.connect(config.db_url("owner")) as conn:
        if reset:
            conn.execute("DROP SCHEMA public CASCADE")
            conn.execute("CREATE SCHEMA public")
        if conn.execute("SELECT to_regclass('public.workshop')").fetchone()[0] is None:
            conn.execute((config.ROOT / "db" / "schema.sql").read_text(encoding="utf-8"))
            seed(conn)
        conn.execute((config.ROOT / "db" / "grants.sql").read_text(encoding="utf-8"))


if __name__ == "__main__":
    migrate(reset="--reset" in sys.argv)
    print("Base de datos lista.")
