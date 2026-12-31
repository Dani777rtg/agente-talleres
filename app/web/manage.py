"""Edición desde el panel: clientes, servicios, horarios, reglas y cuentas.

El personal solo toca su taller (allowed + seguridad por fila). Las cuentas del
panel son solo del administrador de plataforma.
"""
from datetime import time

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import db
from app.security import hash_password
from app.services import booking
from app.web.panel import allowed, current_user

router = APIRouter(prefix="/api/panel")


class Customer(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    phone: str = Field(min_length=10, max_length=25)


class Service(BaseModel):
    name: str = Field(min_length=3, max_length=80)
    price_cop: int = Field(ge=0, le=100_000_000)
    duration_min: int = Field(ge=15, le=600)


class Day(BaseModel):
    weekday: int = Field(ge=0, le=6)
    opens: time
    closes: time


class Settings(BaseModel):
    greeting: str = Field(min_length=3, max_length=200)
    discount_percent: int = Field(ge=0, le=50)
    frequent_visits: int = Field(ge=1, le=100)


class Account(BaseModel):
    username: str = Field(pattern=r"^[a-z0-9_.-]{3,40}$")
    password: str = Field(min_length=10, max_length=100)
    workshop_id: int | None = None  # sin taller = administrador


def phone_or_400(raw: str) -> str:
    try:
        return booking.normalize_phone(raw)
    except booking.BookingError as error:
        raise HTTPException(400, str(error)) from None


def admin_only(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "platform":
        raise HTTPException(403, "Solo el administrador")
    return user


@router.get("/manage/{workshop_id}")
def manage(workshop_id: int, user: dict = Depends(current_user)):
    with db.tenant(allowed(user, workshop_id)) as conn:
        w = booking.workshop(conn)
        if not w:
            raise HTTPException(404, "No encontrado")
        return {
            "settings": {k: w[k] for k in ("greeting", "discount_percent", "frequent_visits")},
            "services": booking.services(conn),
            "hours": conn.execute("SELECT weekday, opens, closes FROM workshop_hours ORDER BY weekday").fetchall(),
            "customers": conn.execute(
                """SELECT c.id, c.name, c.phone,
                          count(a.id) FILTER (WHERE a.status = 'confirmed' AND upper(a.period) <= now()) AS visits
                   FROM customer c LEFT JOIN appointment a
                     ON a.workshop_id = c.workshop_id AND a.customer_id = c.id
                   GROUP BY c.workshop_id, c.id ORDER BY c.name LIMIT 500""").fetchall(),
        }


@router.post("/manage/{workshop_id}/customers")
@router.post("/manage/{workshop_id}/customers/{customer_id}")
def save_customer(workshop_id: int, body: Customer, customer_id: int | None = None,
                  user: dict = Depends(current_user)):
    phone = phone_or_400(body.phone)
    try:
        with db.tenant(allowed(user, workshop_id)) as conn:
            if customer_id is None:
                conn.execute("INSERT INTO customer (workshop_id, name, phone) VALUES (%s, %s, %s)",
                             (workshop_id, body.name.strip(), phone))
                return {"ok": True}
            old = conn.execute("SELECT phone FROM customer WHERE id = %s", (customer_id,)).fetchone()
            if not old:
                raise HTTPException(404, "No encontrado")
            conn.execute("UPDATE customer SET name = %s, phone = %s WHERE id = %s",
                         (body.name.strip(), phone, customer_id))
            if old["phone"] != phone:  # quien verificó el número anterior deja de estar identificado
                conn.execute("""UPDATE conversation SET customer_id = NULL, verified_until = NULL,
                                pending = NULL WHERE customer_id = %s""", (customer_id,))
                conn.execute("DELETE FROM verification_code WHERE customer_id = %s", (customer_id,))
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "Ya hay un cliente con ese celular en este taller") from None
    return {"ok": True}


@router.post("/manage/{workshop_id}/services")
@router.post("/manage/{workshop_id}/services/{service_id}")
def save_service(workshop_id: int, body: Service, service_id: int | None = None,
                 user: dict = Depends(current_user)):
    try:
        with db.tenant(allowed(user, workshop_id)) as conn:
            values = (body.name.strip(), body.price_cop, body.duration_min)
            if service_id is None:
                conn.execute("""INSERT INTO service (workshop_id, id, name, price_cop, duration_min)
                                SELECT %s, coalesce(max(id), 0) + 1, %s, %s, %s FROM service""",
                             (workshop_id, *values))
            elif conn.execute("UPDATE service SET name = %s, price_cop = %s, duration_min = %s WHERE id = %s",
                              (*values, service_id)).rowcount != 1:
                raise HTTPException(404, "No encontrado")
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "Intenta de nuevo") from None
    return {"ok": True}


@router.post("/manage/{workshop_id}/hours")
def save_hours(workshop_id: int, days: list[Day], user: dict = Depends(current_user)):
    """Reemplaza la semana completa; un día que no llega queda cerrado."""
    if len({d.weekday for d in days}) != len(days) or any(d.closes <= d.opens for d in days):
        raise HTTPException(400, "Revisa el horario: cada día abre antes de cerrar")
    with db.tenant(allowed(user, workshop_id)) as conn:
        conn.execute("DELETE FROM workshop_hours")
        for d in days:
            conn.execute("INSERT INTO workshop_hours VALUES (%s, %s, %s, %s)",
                         (workshop_id, d.weekday, d.opens, d.closes))
    return {"ok": True}


@router.post("/manage/{workshop_id}/settings")
def save_settings(workshop_id: int, body: Settings, user: dict = Depends(current_user)):
    with db.tenant(allowed(user, workshop_id)) as conn:
        conn.execute("UPDATE workshop SET greeting = %s, discount_percent = %s, frequent_visits = %s",
                     (body.greeting.strip(), body.discount_percent, body.frequent_visits))
    return {"ok": True}


@router.get("/users")
def users(user: dict = Depends(admin_only)):
    with db.platform() as conn:
        return conn.execute("SELECT username, role, workshop_id FROM panel_user ORDER BY username").fetchall()


@router.post("/users")
def create_user(body: Account, user: dict = Depends(admin_only)):
    role = "platform" if body.workshop_id is None else "staff"
    try:
        with db.platform() as conn:
            conn.execute("INSERT INTO panel_user VALUES (%s, %s, %s, %s)",
                         (body.username, hash_password(body.password), role, body.workshop_id))
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "Ese usuario ya existe") from None
    except psycopg.errors.ForeignKeyViolation:
        raise HTTPException(400, "Ese taller no existe") from None
    return {"ok": True}


@router.post("/users/{username}/delete")
def delete_user(username: str, user: dict = Depends(admin_only)):
    if username == user["username"]:
        raise HTTPException(409, "No puedes borrar tu propia cuenta")
    with db.platform() as conn:  # sus sesiones se borran en cascada
        if conn.execute("DELETE FROM panel_user WHERE username = %s", (username,)).rowcount != 1:
            raise HTTPException(404, "No encontrado")
    return {"ok": True}
