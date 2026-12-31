"""API del chat web. La sesión es una cookie aleatoria; en la base solo va su hash."""
import secrets

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app import config, db
from app.agent import core
from app.security import token_hash
from app.services import booking, conversations, identity
from app.web.limits import limit

router = APIRouter(prefix="/api")


class Text(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class Action(BaseModel):
    action: str = Field(pattern=r"^(human|human_yes|human_no|(confirm|reject):[0-9a-f]{12})$")


class Phone(BaseModel):
    phone: str = Field(min_length=7, max_length=20)


class Code(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


def workshop_id(slug: str) -> int:
    for w in db.public_workshops():
        if w["slug"] == slug:
            return w["id"]
    raise HTTPException(404, "Taller no encontrado")


def session(request: Request, response: Response, slug: str) -> str:
    name = f"chat_{slug}"
    token = request.cookies.get(name)
    if not token or len(token) < 30:
        token = secrets.token_urlsafe(32)
        response.set_cookie(name, token, max_age=86400, httponly=True, samesite="strict",
                            secure=config.get("COOKIE_SECURE") == "1")
    return token_hash(token)


def as_json(reply: core.Reply, wid: int, external_id: str) -> dict:
    with db.tenant(wid) as conn:
        last = conn.execute(
            """SELECT coalesce(max(m.id), 0) AS id FROM message m JOIN conversation c
                 ON c.workshop_id = m.workshop_id AND c.id = m.conversation_id
               WHERE c.channel = 'web' AND c.external_id = %s""", (external_id,)).fetchone()["id"]
    return {"text": reply.text, "buttons": [{"label": l, "action": a} for l, a in reply.buttons], "last": last}


@router.get("/workshops")
def workshops():
    return db.public_workshops()


@router.get("/chat/{slug}")
def open_chat(slug: str, request: Request, response: Response):
    wid = workshop_id(slug)
    external_id = session(request, response, slug)
    with db.tenant(wid) as conn:
        w = booking.workshop(conn)
        rows = conn.execute(
            """SELECT m.id, m.sender, m.content FROM message m JOIN conversation c
                 ON c.workshop_id = m.workshop_id AND c.id = m.conversation_id
               WHERE c.channel = 'web' AND c.external_id = %s ORDER BY m.id""", (external_id,)).fetchall()
    return {"name": w["name"], "slug": slug, "greeting": w["greeting"], "messages": rows}


@router.post("/chat/{slug}/message")
def message(slug: str, body: Text, request: Request, response: Response):
    limit(request, "chat", 30)
    wid = workshop_id(slug)
    external_id = session(request, response, slug)
    return as_json(core.handle_text(wid, "web", external_id, body.text), wid, external_id)


@router.post("/chat/{slug}/action")
def action(slug: str, body: Action, request: Request, response: Response):
    limit(request, "chat", 30)
    wid = workshop_id(slug)
    external_id = session(request, response, slug)
    return as_json(core.handle_action(wid, "web", external_id, body.action), wid, external_id)


@router.get("/chat/{slug}/messages")
def new_messages(slug: str, after: int, request: Request, response: Response):
    """El navegador consulta aquí las respuestas de una persona del taller."""
    wid = workshop_id(slug)
    external_id = session(request, response, slug)
    with db.tenant(wid) as conn:
        return conn.execute(
            """SELECT m.id, m.sender, m.content FROM message m JOIN conversation c
                 ON c.workshop_id = m.workshop_id AND c.id = m.conversation_id
               WHERE c.channel = 'web' AND c.external_id = %s AND m.id > %s AND m.sender = 'staff'
               ORDER BY m.id""", (external_id, after)).fetchall()


@router.post("/chat/{slug}/code")
def send_code(slug: str, body: Phone, request: Request, response: Response):
    limit(request, "code", 5, 600)
    wid = workshop_id(slug)
    external_id = session(request, response, slug)
    try:
        with db.tenant(wid) as conn:
            conversation = conversations.get_or_create(conn, "web", external_id)
            identity.request_code(conn, conversation["id"], body.phone)
    except booking.BookingError as error:
        raise HTTPException(422, str(error)) from None
    return {"detail": "Si ese número está vinculado a nuestro Telegram, te llegó un código."}


@router.post("/chat/{slug}/verify")
def verify(slug: str, body: Code, request: Request, response: Response):
    limit(request, "verify", 10, 600)
    wid = workshop_id(slug)
    external_id = session(request, response, slug)
    with db.tenant(wid) as conn:
        conversation = conversations.get_or_create(conn, "web", external_id)
        ok = identity.check_code(conn, conversation["id"], body.code)
    if not ok:
        raise HTTPException(403, "Código incorrecto o vencido.")
    return {"detail": "Identidad confirmada por una hora."}
