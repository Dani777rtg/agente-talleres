import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.web import limits
from tests.helpers import next_slot


@pytest.fixture(autouse=True)
def clean_limits():
    limits.reset()


def client():
    return TestClient(app)


def login(user, password):
    c = client()
    assert c.post("/api/panel/login", json={"username": user, "password": password}).status_code == 200
    return c


def book(c, slug="el-piston"):
    start = next_slot(1, 2)
    proposal = c.post(f"/api/chat/{slug}/message", json={"text":
        f"cita de frenos el {start:%d/%m} a las {start:%H:%M}, me llamo Dora, 3000000099"}).json()
    return c.post(f"/api/chat/{slug}/action", json={"action": proposal["buttons"][0]["action"]}).json()


def test_chat_web_agenda_de_punta_a_punta():
    c = client()
    assert c.get("/api/chat/el-piston").json()["name"] == "Taller El Pistón"
    assert "Listo" in book(c)["text"]


def test_un_visitante_no_ve_la_conversacion_de_otro():
    first, second = client(), client()
    book(first)
    assert second.get("/api/chat/el-piston").json()["messages"] == []


def test_panel_exige_sesion_y_clave_correcta():
    c = client()
    assert c.get("/api/panel/data").status_code == 401
    assert c.post("/api/panel/login", json={"username": "admin", "password": "no"}).status_code == 401


def test_el_personal_solo_ve_su_taller():
    data = login("piston", "piston-demo-2026").get("/api/panel/data").json()
    assert {w["id"] for w in data["workshops"]} == {1}
    assert {a["workshop_id"] for a in data["appointments"]} == {1}
    assert "Carla Ejemplo" not in str(data)


def test_el_administrador_ve_todo():
    data = login("admin", "admin-demo-2026").get("/api/panel/data").json()
    assert {w["id"] for w in data["workshops"]} == {1, 2}
    assert {a["workshop_id"] for a in data["appointments"]} == {1, 2}


def test_el_personal_no_puede_tocar_el_otro_taller_cambiando_la_url():
    visitor = client()
    visitor.post("/api/chat/autopro/message", json={"text": "hola"})
    admin = login("admin", "admin-demo-2026").get("/api/panel/data").json()
    conversation = next(c["id"] for c in admin["conversations"] if c["workshop_id"] == 2)
    appointment = next(a["id"] for a in admin["appointments"] if a["workshop_id"] == 2)
    staff = login("piston", "piston-demo-2026")
    assert staff.get(f"/api/panel/conversations/2/{conversation}").status_code == 404
    assert staff.get(f"/api/panel/conversations/1/{conversation}").status_code == 404
    assert staff.post(f"/api/panel/appointments/2/{appointment}/cancel").status_code == 404


def test_personal_responde_y_el_cliente_lo_recibe():
    visitor = client()
    visitor.post("/api/chat/el-piston/message", json={"text": "hola"})
    staff = login("piston", "piston-demo-2026")
    conversation = staff.get("/api/panel/data").json()["conversations"][0]["id"]
    staff.post(f"/api/panel/conversations/1/{conversation}/reply", json={"text": "Soy Juan"})
    assert visitor.get("/api/chat/el-piston/messages?after=0").json()[0]["content"] == "Soy Juan"
    assert visitor.post("/api/chat/el-piston/message", json={"text": "hola Juan"}).json()["text"] == ""


def test_limite_de_mensajes():
    c = client()
    codes = [c.post("/api/chat/el-piston/message", json={"text": "hola"}).status_code for _ in range(31)]
    assert codes[-1] == 429
