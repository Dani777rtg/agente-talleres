from fastapi.testclient import TestClient

from app import db
from app.agent.tools import Turn
from app.main import app
from app.services import booking, conversations


def login(user="admin", password="admin-demo-2026") -> TestClient:
    client = TestClient(app)
    assert client.post("/api/panel/login", json={"username": user, "password": password}).status_code == 200
    return client


def test_el_personal_no_edita_otro_taller_ni_crea_cuentas():
    staff = login("piston", "piston-demo-2026")
    assert staff.get("/api/panel/manage/2").status_code == 404
    body = {"name": "Intruso", "price_cop": 1, "duration_min": 30}
    assert staff.post("/api/panel/manage/2/services/1", json=body).status_code == 404
    assert staff.post("/api/panel/manage/2/hours", json=[]).status_code == 404
    assert staff.get("/api/panel/users").status_code == 403
    account = {"username": "otro", "password": "clave-larga-123", "workshop_id": None}
    assert staff.post("/api/panel/users", json=account).status_code == 403


def test_el_precio_nuevo_lo_usa_el_agente_de_inmediato():
    body = {"name": "Cambio de aceite y filtro", "price_cop": 99000, "duration_min": 30}
    assert login("piston", "piston-demo-2026").post("/api/panel/manage/1/services/1", json=body).status_code == 200
    with db.tenant(1) as conn:
        conversation = conversations.get_or_create(conn, "web", "x")
        assert "$99.000" in Turn(conn, conversation["id"]).ver_catalogo()
    with db.tenant(2) as conn:
        assert booking.service(conn, 1)["price_cop"] == 160000


def test_crear_cliente_y_cambiar_su_celular():
    admin = login()
    body = {"name": "Eva Evaluadora", "phone": "3000000009"}
    assert admin.post("/api/panel/manage/1/customers", json=body).status_code == 200
    assert admin.post("/api/panel/manage/1/customers", json=body).status_code == 409
    customer = next(c for c in admin.get("/api/panel/manage/1").json()["customers"] if c["name"] == body["name"])
    with db.tenant(1) as conn:
        talk = conversations.get_or_create(conn, "web", "y")["id"]
        conn.execute("UPDATE conversation SET customer_id = %s, verified_until = now() + interval '1 day' "
                     "WHERE id = %s", (customer["id"], talk))
    changed = {**body, "phone": "3000000010"}
    assert admin.post(f"/api/panel/manage/1/customers/{customer['id']}", json=changed).status_code == 200
    with db.tenant(1) as conn:
        assert conversations.get(conn, talk)["customer_id"] is None


def test_horario_y_reglas():
    admin = login()
    assert admin.post("/api/panel/manage/1/hours",
                      json=[{"weekday": 0, "opens": "09:00", "closes": "08:00"}]).status_code == 400
    assert admin.post("/api/panel/manage/1/hours",
                      json=[{"weekday": 6, "opens": "09:00", "closes": "12:00"}]).status_code == 200
    rules = {"greeting": "Hola", "discount_percent": 20, "frequent_visits": 2}
    assert admin.post("/api/panel/manage/1/settings", json=rules).status_code == 200
    with db.tenant(1) as conn:
        assert list(booking.hours(conn)) == [6]
        assert booking.workshop(conn)["discount_percent"] == 20


def test_el_administrador_crea_y_borra_cuentas():
    admin = login()
    account = {"username": "evaluador", "password": "clave-de-prueba-123", "workshop_id": None}
    assert admin.post("/api/panel/users", json=account).status_code == 200
    evaluator = login("evaluador", account["password"])
    assert admin.post("/api/panel/users/admin/delete", json={}).status_code == 409
    assert admin.post("/api/panel/users/evaluador/delete", json={}).status_code == 200
    assert evaluator.get("/api/panel/data").status_code == 401
