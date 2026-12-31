"""Herramientas del agente.

Ninguna recibe el taller ni el cliente como parámetro: salen de la sesión. Así,
por más que alguien manipule al modelo, no puede pedir datos ajenos.
Agendar y cancelar solo *proponen*; se ejecutan cuando el cliente toca Confirmar.
"""
import secrets
from datetime import date, datetime
from zoneinfo import ZoneInfo

from psycopg.types.json import Json

from app.agent import texts
from app.services import booking, conversations


def _spec(name, description, **properties):
    required = [k for k, v in properties.items() if not v.pop("optional", False)]
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties, "required": required}}}


SPECS = [
    _spec("ver_catalogo", "Servicios, precios, duración y horario del taller."),
    _spec("consultar_horarios_libres", "Horas libres de un servicio en una fecha.",
          servicio_id={"type": "integer"}, fecha={"type": "string", "description": "AAAA-MM-DD"}),
    _spec("proponer_cita", "Prepara una cita para que el cliente la confirme con un botón.",
          servicio_id={"type": "integer"}, fecha_hora={"type": "string", "description": "AAAA-MM-DDTHH:MM"},
          nombre={"type": "string", "optional": True, "description": "Solo si el cliente no está identificado"},
          telefono={"type": "string", "optional": True, "description": "Solo si el cliente no está identificado"}),
    _spec("mis_citas", "Citas pendientes del cliente de esta conversación."),
    _spec("proponer_cancelacion", "Prepara la cancelación de una cita propia.", cita_id={"type": "integer"}),
    _spec("pasar_a_persona", "Úsala si no puedes resolver algo o el cliente está molesto.",
          motivo={"type": "string"}),
]


def next_occurrence(day: date, today: date) -> date:
    """El modelo a veces escribe un año viejo ("4 de enero" dicho en diciembre).

    Si la fecha ya pasó y el mismo día y mes cae dentro de lo que se puede
    agendar, se toma esa. La corrección la hace el código, no el modelo.
    """
    if day >= today:
        return day
    for year in (today.year, today.year + 1):
        try:
            candidate = day.replace(year=year)
        except ValueError:  # 29 de febrero
            continue
        if 0 <= (candidate - today).days <= booking.MAX_DAYS_AHEAD:
            return candidate
    return day


class Turn:
    """Lo que las herramientas pueden tocar en un mensaje: un taller y una conversación."""

    def __init__(self, conn, conversation_id: int):
        self.conn = conn
        self.conversation = conversations.get(conn, conversation_id, lock=True)
        self.w = booking.workshop(conn)
        self.buttons: list[tuple[str, str]] = []
        self.ask_contact = False
        self.handed_off = False
        self.final = ""  # respuesta que escribe el código y corta el turno

    def attach(self, conn) -> None:
        """Sigue el mismo turno en una transacción nueva, con la conversación al día."""
        self.conn = conn
        self.conversation = conversations.get(conn, self.conversation["id"], lock=True)

    @property
    def verified(self) -> bool:
        return conversations.verified(self.conversation, booking.now(self.conn))

    def propose(self, kind: str, data: dict, summary: str) -> str:
        action_id = secrets.token_hex(6)
        self.conn.execute("UPDATE conversation SET pending = %s WHERE id = %s",
                          (Json({"id": action_id, "kind": kind, **data}), self.conversation["id"]))
        self.buttons = [("Confirmar", f"confirm:{action_id}"), ("No, gracias", f"reject:{action_id}")]
        return summary

    # Herramientas -------------------------------------------------------

    def ver_catalogo(self) -> str:
        return (texts.catalog(self.w, booking.services(self.conn)) + "\n\n"
                + texts.schedule(booking.hours(self.conn)))

    def consultar_horarios_libres(self, servicio_id: int, fecha: str) -> str:
        today = booking.now(self.conn).date()
        day = next_occurrence(date.fromisoformat(fecha), today)
        if day < today:
            return "Esa fecha ya pasó. " + texts.say(self.w, "¿Qué otro día te sirve?", "¿Qué otro día desea?")
        if (day - today).days > booking.MAX_DAYS_AHEAD:
            return f"Solo se agenda hasta {booking.MAX_DAYS_AHEAD} días adelante."
        slots = booking.available_slots(self.conn, int(servicio_id), day)
        name = booking.service(self.conn, int(servicio_id))["name"]
        if not slots:
            return f"No hay horas libres para {name} el {day:%d/%m}. ¿Probamos otro día?"
        return (f"Horas libres para {name} el {texts.DAYS[day.weekday()]} {day:%d/%m}: "
                + ", ".join(f"{s:%H:%M}" for s in slots) + ". ¿Cuál le reservo?"
                if self.w["register"] == "usted" else
                f"Para {name} el {texts.DAYS[day.weekday()]} {day:%d/%m} hay: "
                + ", ".join(f"{s:%H:%M}" for s in slots) + ". ¿Cuál te aparto?")

    def proponer_cita(self, servicio_id: int, fecha_hora: str, nombre: str = "", telefono: str = "") -> str:
        item = booking.service(self.conn, int(servicio_id))
        start = datetime.fromisoformat(fecha_hora)
        start = datetime.combine(next_occurrence(start.date(), booking.now(self.conn).date()), start.timetz())
        start = start.replace(tzinfo=start.tzinfo or ZoneInfo(self.w["timezone"]))
        try:
            booking.check_slot(self.conn, item["id"], start)
        except booking.BookingError as error:
            # Que el modelo no cambie la hora por su cuenta: se avisa y el cliente elige.
            slots = self.consultar_horarios_libres(item["id"], start.date().isoformat())
            self.final = slots if slots.startswith(str(error)) else f"{error} {slots}"
            return self.final
        customer_id = self.conversation["customer_id"] if self.verified else None
        if customer_id:
            nombre = self.conn.execute("SELECT name FROM customer WHERE id = %s",
                                       (customer_id,)).fetchone()["name"]
            telefono = ""
        elif self.conversation["channel"] == "telegram":
            self.ask_contact = True
            return texts.need_contact(self.w)
        elif not (nombre.strip() and telefono.strip()):
            return texts.say(self.w, "Para agendar dime tu nombre y tu celular.",
                             "Para agendar indíquenos su nombre y celular.")
        else:
            telefono = booking.normalize_phone(telefono)
        percent = booking.discount_for(self.conn, customer_id, bool(customer_id))
        price = item["price_cop"] * (100 - percent) // 100
        extra = f" (incluye {percent}% de descuento por cliente frecuente)" if percent else ""
        summary = (f"{item['name']}, {texts.when(self.w, start)}, a nombre de {nombre}. "
                   f"Valor: {booking.money(price)}{extra}.")
        summary += texts.say(self.w, " ¿Confirmas?", " ¿Confirma?")
        return self.propose("book", {"service_id": item["id"], "start": start.isoformat(),
                                     "name": nombre.strip()[:80], "phone": telefono,
                                     "customer_id": customer_id}, summary)

    def mis_citas(self) -> str:
        if not self.verified:
            return texts.need_verification(self.w)
        rows = booking.upcoming(self.conn, self.conversation["customer_id"])
        if not rows:
            return texts.say(self.w, "No tienes citas pendientes.", "No tiene citas pendientes.")
        return "Citas pendientes:\n" + "\n".join(
            f"- #{r['id']} {r['service']}, {texts.when(self.w, r['starts'])}, "
            f"{booking.money(r['final_price'])}" for r in rows)

    def proponer_cancelacion(self, cita_id: int) -> str:
        if not self.verified:
            return texts.need_verification(self.w)
        rows = booking.upcoming(self.conn, self.conversation["customer_id"])
        row = next((r for r in rows if r["id"] == int(cita_id)), None)
        if not row:
            raise booking.BookingError("No encontré esa cita entre las pendientes.")
        summary = f"Cancelar la cita #{row['id']}: {row['service']}, {texts.when(self.w, row['starts'])}."
        return self.propose("cancel", {"appointment_id": row["id"]}, summary)

    def pasar_a_persona(self, motivo: str) -> str:
        conversations.hand_off(self.conn, self.conversation["id"], motivo)
        self.handed_off = True
        return texts.handed_off(self.w)

    def run(self, name: str, arguments: dict) -> str:
        if name not in {s["function"]["name"] for s in SPECS}:
            return "Herramienta desconocida."
        try:
            with self.conn.transaction():
                return getattr(self, name)(**arguments)
        except booking.BookingError as error:
            return str(error)
        except (TypeError, ValueError):
            return "Datos incompletos o con formato incorrecto."
