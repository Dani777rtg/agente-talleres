"""Modelo simulado: entiende por palabras clave y usa las mismas herramientas.

Sirve para correr y probar todo sin llave. No pretende conversar como un modelo real.
"""
import re
import time
import unicodedata
from datetime import date, timedelta

from app import config

WEEKDAYS = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]


def plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


def parse_date(text: str, today: date) -> date | None:
    if "pasado manana" in text:
        return today + timedelta(days=2)
    if re.search(r"(?<!de la )(?<!por la )\bmanana\b", text):
        return today + timedelta(days=1)
    if re.search(r"\bhoy\b", text):
        return today
    if m := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text):
        year, month, day = map(int, m.groups())
    elif m := re.search(r"\b(\d{1,2})/(\d{1,2})\b", text):
        day, month, year = int(m[1]), int(m[2]), today.year
    else:
        for number, name in enumerate(WEEKDAYS):
            if name in text:
                return today + timedelta(days=(number - today.weekday()) % 7 or 7)
        return None
    try:
        found = date(year, month, day)
        return found.replace(year=found.year + 1) if found < today else found
    except ValueError:
        return None


def parse_time(text: str) -> str | None:
    m = (re.search(r"\b(\d{1,2}):(\d{2})\s*(am|pm)?", text)
         or re.search(r"\ba las? (\d{1,2})()\s*(am|pm|de la tarde)?", text)
         or re.search(r"\b(\d{1,2})()\s*(am|pm)\b", text))
    if not m:
        return None
    hour, minute, half = int(m[1]), int(m[2] or 0), m[3] or ""
    if (half in ("pm", "de la tarde") and hour < 12) or (not half and 1 <= hour <= 6):
        hour += 12
    return f"{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else None


def find_service(text: str, services: dict[int, str]) -> int | None:
    stop = {"cambio", "de", "y", "kit", "para", "el", "la", "km"}
    scores = {i: sum(w in text for w in plain(name).split() if w not in stop and len(w) > 2)
              for i, name in services.items()}
    best = max(scores, key=scores.get, default=None)
    return best if best is not None and scores[best] else None


class SimulatedModel:
    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        time.sleep(int(config.get("SIM_LATENCY_MS", "0")) / 1000)  # pruebas de carga: imitar al modelo real
        last = messages[-1]
        if last["role"] == "tool":
            return {"content": last["content"], "tool_calls": []}
        system = messages[0]["content"]
        today = date.fromisoformat(re.search(r"HOY: (\d{4}-\d{2}-\d{2})", system)[1])
        services = {int(i): name for i, name in re.findall(r"^- (\d+)\. (.+?):", system, re.M)}
        text = plain(last["content"])
        earlier = [plain(m["content"]) for m in messages[1:-1] if m["role"] == "user"][-5:]

        def call(name, **arguments):
            return {"content": None, "tool_calls": [{"id": "sim", "name": name, "arguments": arguments}]}

        def say(content):
            return {"content": content, "tool_calls": []}

        def latest(finder):
            for candidate in [text, *reversed(earlier)]:
                if (value := finder(candidate)) is not None:
                    return value
            return None

        if re.search(r"molest|pesimo|reclamo|estafa|garantia|demanda|inutil|que mal", text):
            return call("pasar_a_persona", motivo="El cliente está molesto o tiene un reclamo")
        if "cancel" in text:
            number = re.search(r"#?\b(\d+)\b", text)
            return call("proponer_cancelacion", cita_id=int(number[1])) if number else call("mis_citas")
        if re.search(r"mis? citas?\b|que citas|tengo cita", text):
            return call("mis_citas")
        if re.search(r"descuento|rebaja|promo", text) and not re.search(r"cita|agend|reserv|apart|turno", text):
            percent, visits = re.search(r"DESCUENTO: (\d+)% desde (\d+)", system).groups()
            return say(f"El descuento por cliente frecuente es del {percent}% a partir de {visits} visitas, "
                       "con el número verificado. Lo aplica el sistema al agendar; por chat no se puede cambiar.")
        if re.search(r"precio|cuanto|servicio|mantenimiento|horario|a que hora|abren|atienden", text):
            return call("ver_catalogo")

        phone = latest(lambda t: (m := re.search(r"\b(3\d{9}|57\d{10})\b", t)) and m[1])
        name = latest(lambda t: (m := re.search(r"(?:me llamo|soy|a nombre de) ([a-z]+(?: [a-z]+)?)", t)) and m[1])
        booking_words = r"cita|agend|reserv|apart|turno"
        wants_booking = re.search(booking_words, " ".join([text, *earlier]))
        gives_data = any((find_service(text, services) is not None, parse_date(text, today),
                          parse_time(text), re.search(r"\b3\d{9}\b|me llamo|soy ", text),
                          re.search(booking_words, text)))
        if wants_booking and gives_data:
            service_id = latest(lambda t: find_service(t, services))
            day = latest(lambda t: parse_date(t, today))
            hour = latest(parse_time)
            if service_id is None:
                return call("ver_catalogo")
            if day is None:
                return say("¿Para qué día quiere la cita?")
            if hour is None:
                return call("consultar_horarios_libres", servicio_id=service_id, fecha=day.isoformat())
            return call("proponer_cita", servicio_id=service_id, fecha_hora=f"{day}T{hour}",
                        nombre=(name or "").title(), telefono=phone or "")
        if re.search(r"^(hola|buen|quiubo|que tal|hey|saludos|gracias)", text):
            greeting = re.search(r"SALUDO: (.+)", system)[1]
            return say("Con mucho gusto." if "gracias" in text else greeting)
        return say("NO_ENTENDI")
