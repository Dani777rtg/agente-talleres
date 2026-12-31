# Por qué se decidió cada cosa

"Yo" es Daniel. Las elecciones técnicas que no pedí las propuso la IA; aquí está la razón de cada una.

## Lenguaje y herramientas

| Decisión | Por qué | Alternativa y costo |
|---|---|---|
| Python 3.12 | Todo el problema es pegar un modelo, una base y dos canales; es corto de leer y de modificar. | Node serviría igual. Python rinde menos en CPU, que aquí no es el cuello de botella. |
| FastAPI | Valida las entradas con tipos (Pydantic) y es ligero. | Django trae panel y ORM, pero más piezas que explicar. |
| PostgreSQL (lo pedí) | Transacciones, seguridad por fila y restricción de exclusión: aislamiento y citas sin cruce los garantiza la base. | SQLite es más simple, pero no tiene seguridad por fila ni exclusión. |
| SQL directo, sin ORM | Se ve exactamente qué se consulta. | Más SQL escrito a mano. |
| Sin framework de agentes | El ciclo de herramientas es corto y se puede depurar línea por línea. | Sin utilidades ya hechas (trazas, reintentos). |
| HTML y JavaScript sin framework | El diseño no se califica; no hay paso de compilación. | La interfaz es básica, sobre todo en celular. |
| Docker Compose | Se levanta igual en mi equipo y en el servidor. | Requiere Docker (hay instrucciones sin él). |

## Arquitectura

- **Un solo servicio, separado por capas** (canales, agente, reglas, base). Para dos talleres, varios servicios
  solo agregan fallos. Un canal nuevo (WhatsApp) es otro archivo.
- **El modelo conversa, el código decide.** Un modelo se puede equivocar o dejar manipular: precios, descuentos
  y permisos salen del código, y agendar o cancelar exige un botón.
- **Aislamiento en la base**, no en el texto que se le da al modelo: aunque falte un `WHERE` o el modelo
  obedezca un engaño, la base no entrega datos de otro taller.
- **Cruce de citas con `EXCLUDE`:** revisar antes de insertar no alcanza si dos personas confirman a la vez.
- **Clave de idempotencia:** un doble clic o un mensaje reenviado no crea dos citas.
- **Telegram por consulta periódica (long polling):** no necesita webhook ni configuración pública por bot.
  Con mucho volumen convendría webhook y cola.

## Servicios externos

- **DeepSeek** (lo elegí): es barato. El código acepta cualquier API compatible con OpenAI y trae un modelo
  simulado para correrlo gratis. Se desactiva el razonamiento para que responda más rápido y cueste menos.
- **Deepgram** (lo elegí) para las notas de voz: evita correr un modelo de voz en el servidor. A cambio, el
  audio sale hacia un tercero.
- **Telegram** (lo elegí): crear un bot por taller es gratis e inmediato.

## Producto

- **Un bot por taller** (lo pedí): cada uno con su nombre, logo y forma de hablar.
- **Identidad por número de Telegram y código para la web** (lo pedí): nadie ve las citas de otro.
- **Un puesto por taller** (lo pedí): la regla de cruces queda clara. Varios puestos serían una columna más.
- **Paso a persona con confirmación** (lo pedí): evita pasar a alguien por un toque accidental.
- **Edición desde el panel** (la pedí): para probar cambios de precios y horarios sin tocar la base.
