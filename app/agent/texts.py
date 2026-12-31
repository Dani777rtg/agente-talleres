"""Frases que escribe el código, en el trato de cada taller."""
from datetime import datetime
from zoneinfo import ZoneInfo

from app.services.booking import money

DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def say(w: dict, tu: str, usted: str) -> str:
    return tu if w["register"] == "tu" else usted


def when(w: dict, moment: datetime) -> str:
    local = moment.astimezone(ZoneInfo(w["timezone"]))
    return f"{DAYS[local.weekday()]} {local:%d/%m} a las {local:%H:%M}"


def catalog(w: dict, services: list[dict]) -> str:
    lines = [f"- {s['id']}. {s['name']}: {money(s['price_cop'])} ({s['duration_min']} min)" for s in services]
    return f"Estos son nuestros {w['service_word']}:\n" + "\n".join(lines)


def schedule(hours: dict) -> str:
    lines = [f"- {DAYS[day]}: {opens:%H:%M} a {closes:%H:%M}" for day, (opens, closes) in sorted(hours.items())]
    return "Nuestro horario:\n" + "\n".join(lines)


def handoff_question(w: dict) -> str:
    return say(w,
               "Una persona puede demorarse más en contestar. Yo puedo resolverlo ya, por ejemplo agendando tu cita. ¿Igual quieres hablar con alguien?",
               "Una persona puede tardar más en responder. Puedo resolverlo ahora, por ejemplo agendando su cita. ¿Aun así desea hablar con alguien?")


def handed_off(w: dict) -> str:
    return say(w, "Listo, ya le avisé a una persona del taller. Te contesta por este mismo chat.",
               "Listo, ya avisamos a una persona del taller. Le responderá por este mismo chat.")


def need_contact(w: dict) -> str:
    return say(w, "Para agendar necesito confirmar tu número. Toca «Compartir mi número».",
               "Para agendar necesitamos confirmar su número. Pulse «Compartir mi número».")


def need_verification(w: dict) -> str:
    return say(w, "Para ver o cancelar citas necesito confirmar que eres tú: usa «Verificar mi número» (el código llega a tu Telegram).",
               "Para consultar o cancelar citas debemos confirmar su identidad: use «Verificar mi número» (el código llega a su Telegram).")
