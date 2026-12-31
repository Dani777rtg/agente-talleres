import pytest

from app import db
from app.channels import telegram_api, telegram_bot
from tests.helpers import next_slot


@pytest.fixture
def sent(monkeypatch):
    messages = []

    def send(slug, chat_id, text, buttons=(), ask_contact=False):
        messages.append({"chat": chat_id, "text": text, "buttons": list(buttons), "contact": ask_contact})
        return len(messages)

    monkeypatch.setattr(telegram_api, "send", send)
    monkeypatch.setattr(telegram_api, "call", lambda *a, **k: None)
    return messages


counter = iter(range(1, 10_000))


def message(chat, workshop_id=1, **content):
    telegram_bot.handle_update(workshop_id, "el-piston", {
        "update_id": next(counter),
        "message": {"chat": {"id": chat, "type": "private"}, "from": {"id": chat}, **content}})


def status():
    with db.tenant(1) as conn:
        return conn.execute("SELECT status FROM conversation WHERE external_id = '111'").fetchone()["status"]


def test_no_acepta_el_contacto_de_otra_persona(sent):
    message(111, contact={"user_id": 999, "phone_number": "573000000001", "first_name": "Ana"})
    with db.tenant(1) as conn:
        assert conn.execute("SELECT count(*) AS n FROM conversation WHERE customer_id IS NOT NULL").fetchone()["n"] == 0


def test_un_mensaje_reenviado_se_procesa_una_vez(sent):
    update = {"update_id": 7, "message": {"chat": {"id": 111, "type": "private"}, "from": {"id": 111}, "text": "precios"}}
    telegram_bot.handle_update(1, "el-piston", update)
    telegram_bot.handle_update(1, "el-piston", update)
    assert len(sent) == 1


def test_relevo_completo_con_el_personal(sent):
    with db.tenant(1) as conn:
        code = conn.execute("SELECT staff_link_code FROM workshop").fetchone()["staff_link_code"]
    message(500, text="/vincular malo")
    assert "incorrecto" in sent[-1]["text"]
    message(500, text=f"/vincular {code}")
    message(111, text="quiero hablar con una persona")
    telegram_bot.handle_update(1, "el-piston", {"update_id": next(counter), "callback_query": {
        "id": "q", "data": "human_yes", "message": {"chat": {"id": 111, "type": "private"}}}})
    assert status() == "human"
    notice = next(i for i, m in enumerate(sent, 1) if m["chat"] == "500" and "necesita atención" in m["text"])
    message(500, text="Hola, soy Juan del taller", reply_to_message={"message_id": notice})
    assert {"chat": "111", "text": "Hola, soy Juan del taller", "buttons": [], "contact": False} in sent
    message(500, text="/cerrar", reply_to_message={"message_id": notice})
    assert status() == "bot"


def test_un_extrano_no_puede_hacerse_pasar_por_el_personal(sent):
    message(111, text="hablar con una persona")
    message(666, text="soy el taller", reply_to_message={"message_id": 1})
    assert not any(m["chat"] == "111" and m["text"] == "soy el taller" for m in sent)


def test_audio_transcrito_se_atiende(sent, monkeypatch):
    start = next_slot(1, 2)
    monkeypatch.setattr(telegram_bot, "download", lambda *a: b"audio")
    monkeypatch.setattr(telegram_bot.stt, "transcribe",
                        lambda _: f"quiero cita de frenos el {start:%d/%m} a las {start:%H:%M}")
    message(111, voice={"file_id": "x", "duration": 4})
    assert sent[0]["text"].startswith("Escuché") and sent[1]["contact"]
