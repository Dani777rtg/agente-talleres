"""Panel. El administrador de plataforma ve todo; el personal, solo su taller."""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app import config, db
from app.security import check_password, hash_password, token_hash
from app.services import booking, conversations
from app.web.limits import limit

router = APIRouter(prefix="/api/panel")
COOKIE = "panel"
DUMMY_HASH = hash_password(secrets.token_hex(8))


class Login(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=100)


class Text(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


@router.post("/login")
def login(body: Login, request: Request, response: Response):
    limit(request, "login", 10, 300)
    token = secrets.token_urlsafe(32)
    with db.platform() as conn:
        user = conn.execute("SELECT * FROM panel_user WHERE username = %s", (body.username,)).fetchone()
        # Siempre se calcula el hash: el tiempo no revela si el usuario existe.
        if not check_password(body.password, user["password_hash"] if user else DUMMY_HASH) or not user:
            raise HTTPException(401, "Usuario o contraseña incorrectos")
        conn.execute("INSERT INTO panel_session VALUES (%s, %s, now() + interval '8 hours')",
                     (token_hash(token), user["username"]))
    response.set_cookie(COOKIE, token, max_age=28800, httponly=True, samesite="strict",
                        secure=config.get("COOKIE_SECURE") == "1")
    return {"ok": True}


def current_user(request: Request) -> dict:
    with db.platform() as conn:
        user = conn.execute(
            """SELECT u.username, u.role, u.workshop_id FROM panel_session s
               JOIN panel_user u USING (username) WHERE s.token_hash = %s AND s.expires_at > now()""",
            (token_hash(request.cookies.get(COOKIE, "")),)).fetchone()
    if not user:
        raise HTTPException(401, "Inicia sesión")
    return user


def allowed(user: dict, workshop_id: int) -> int:
    if user["role"] != "platform" and user["workshop_id"] != workshop_id:
        raise HTTPException(404, "No encontrado")  # ni siquiera confirma que existe
    return workshop_id


@router.post("/logout")
def logout(request: Request, response: Response):
    with db.platform() as conn:
        conn.execute("DELETE FROM panel_session WHERE token_hash = %s",
                     (token_hash(request.cookies.get(COOKIE, "")),))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/data")
def data(user: dict = Depends(current_user)):
    scope = db.platform() if user["role"] == "platform" else db.tenant(user["workshop_id"])
    with scope as conn:
        workshops = conn.execute(
            "SELECT id, name, staff_link_code, staff_chat_id IS NOT NULL AS linked FROM workshop ORDER BY id"
        ).fetchall()
        appointments = conn.execute(
            """SELECT a.id, a.workshop_id, a.contact_name, c.phone, s.name AS service,
                      lower(a.period) AS starts, a.status, a.final_price, a.discount_percent,
                      upper(a.period) > now() AS future
               FROM appointment a
               JOIN customer c ON c.workshop_id = a.workshop_id AND c.id = a.customer_id
               JOIN service s ON s.workshop_id = a.workshop_id AND s.id = a.service_id
               ORDER BY lower(a.period) DESC LIMIT 200""").fetchall()
        talks = conn.execute(
            """SELECT c.id, c.workshop_id, c.channel, c.status, c.handoff_reason, c.updated_at, k.name, k.phone
               FROM conversation c LEFT JOIN customer k
                 ON k.workshop_id = c.workshop_id AND k.id = c.customer_id
               ORDER BY (c.status = 'human') DESC, c.updated_at DESC LIMIT 200""").fetchall()
    return {"user": user, "workshops": workshops, "appointments": appointments, "conversations": talks}


@router.get("/conversations/{workshop_id}/{conversation_id}")
def messages(workshop_id: int, conversation_id: int, user: dict = Depends(current_user)):
    with db.tenant(allowed(user, workshop_id)) as conn:
        if not conversations.get(conn, conversation_id):
            raise HTTPException(404, "No encontrado")
        return conversations.history(conn, conversation_id, 200)


@router.post("/appointments/{workshop_id}/{appointment_id}/cancel")
def cancel(workshop_id: int, appointment_id: int, user: dict = Depends(current_user)):
    try:
        with db.tenant(allowed(user, workshop_id)) as conn:
            booking.cancel(conn, appointment_id)
    except booking.BookingError as error:
        raise HTTPException(409, str(error)) from None
    return {"ok": True}


@router.post("/conversations/{workshop_id}/{conversation_id}/reply")
def reply(workshop_id: int, conversation_id: int, body: Text, user: dict = Depends(current_user)):
    with db.tenant(allowed(user, workshop_id)) as conn:
        conversation = conversations.get(conn, conversation_id)
        if not conversation:
            raise HTTPException(404, "No encontrado")
        if conversation["status"] != "human":  # al responder, el agente se calla
            conn.execute("UPDATE conversation SET status = 'human', pending = NULL WHERE id = %s",
                         (conversation_id,))
        conversations.staff_reply(conn, conversation_id, body.text)
    return {"ok": True}


@router.post("/conversations/{workshop_id}/{conversation_id}/return")
def give_back(workshop_id: int, conversation_id: int, user: dict = Depends(current_user)):
    with db.tenant(allowed(user, workshop_id)) as conn:
        conversations.return_to_bot(conn, conversation_id)
    return {"ok": True}
