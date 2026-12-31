# Agentes de IA para talleres

Plataforma para varios talleres de mecánica. Cada uno tiene un agente que responde por chat web y
Telegram, agenda, consulta y cancela citas, y pasa la conversación a una persona cuando hace falta.
Todos los datos son inventados.

## Correrlo

Con Docker:

    docker compose up --build
    # http://localhost:8000        chat
    # http://localhost:8000/panel  panel

Sin Docker (Python 3.12+ y PostgreSQL 16 corriendo):

    pip install -r requirements-dev.txt
    cp .env.example .env            # poner DB_PORT y DB_OWNER_PASSWORD de su Postgres
    uvicorn app.main:app --port 8000

La base, los roles y los datos de ejemplo se crean solos al arrancar.

Desde el panel se crean y editan clientes, servicios, precios, horarios, saludo y regla de cliente frecuente
(el agente usa los cambios de inmediato). El personal solo toca su taller; solo el administrador crea y borra cuentas.

Usuarios del panel en local: `admin` / `admin-demo-2026` (ve todo), `piston` / `piston-demo-2026`,
`autopro` / `autopro-demo-2026`.

**Modelo real:** poner `DEEPSEEK_API_KEY` en `.env`. Sin llave responde un modelo simulado por
palabras clave. Otro proveedor compatible con OpenAI: `LLM_BASE_URL` y `LLM_MODEL`.

**Telegram:** crear un bot por taller con @BotFather y poner los tokens en `.env`. El personal entra al
panel con su usuario, copia `/vincular <código>` y lo envía al bot (en privado o en su grupo).
Responder a un aviso le escribe al cliente; `/cerrar` en respuesta devuelve la conversación al agente.

**Notas de voz:** poner `DEEPGRAM_API_KEY` en `.env`. Sin llave, el bot pide escribir el mensaje.
El audio se envía a Deepgram para transcribirlo.

## Pruebas

    DB_PORT=5432 pytest        # usa la base talleres_test, que borra en cada prueba

Cubren lo que más importa: aislamiento entre talleres, citas cruzadas (incluida la carrera entre dos
personas), descuento, identidad, permisos del panel, relevo a persona e intentos de manipulación.

## Arquitectura

    Chat web ─┐
              ├─> agent/core ─> modelo (simulado | DeepSeek) ─> agent/tools ─> services ─> PostgreSQL
    Telegram ─┘        └─> botones Confirmar (ejecuta el código, no el modelo)
    Panel ─────────> web/panel ─────────────────────────────────> services ─> PostgreSQL

| Carpeta | Qué hace |
|---|---|
| `db/schema.sql` | Tablas, llaves compuestas, exclusión de cruces, roles y seguridad por fila |
| `app/services` | Reglas: citas, descuento, identidad, conversaciones |
| `app/agent` | Turno del agente, herramientas, modelos |
| `app/channels` | Telegram y voz a texto |
| `app/web` | API del chat y del panel |

## Decisiones

- **El modelo conversa, el código decide.** Las herramientas no reciben taller ni cliente: salen de la
  sesión. Agendar y cancelar solo se proponen; se ejecutan cuando el cliente toca Confirmar.
- **Aislamiento en la base.** `workshop_id` en todas las llaves, foráneas compuestas y seguridad por fila
  con un rol sin privilegios. Un `WHERE` olvidado no filtra datos.
- **Un cliente en dos talleres son dos registros.** Ninguno sabe del otro.
- **Sin citas cruzadas:** restricción `EXCLUDE` de PostgreSQL, un puesto por taller.
- **Cliente frecuente:** N citas cumplidas *en ese taller* (3 con 10 % en El Pistón, 4 con 15 % en AutoPro).
  Solo con identidad verificada.
- **Identidad:** en Telegram, el número compartido con el botón (se rechaza el contacto de otra persona).
  En la web se puede preguntar y agendar como invitado; para ver o cancelar hay que escribir un código
  que llega al Telegram vinculado. La respuesta es la misma exista o no el número.
- **Paso a persona:** si el cliente lo pide (con confirmación), se molesta, el agente no entiende dos veces
  o algo falla. Mientras atiende una persona, el agente calla.
- **Precios inventados:** si el modelo escribe un valor que el sistema no le dio, se descarta la respuesta.
- **Sin ORM ni framework de agentes:** SQL directo y un ciclo de herramientas corto, para poder explicar y
  cambiar cada parte.

El porqué de cada decisión está en [DECISIONES.md](DECISIONES.md).

## Límites conocidos

- Un invitado web puede agendar con un número que no es suyo (no ve nada de esa persona). En producción
  pediría verificar antes de agendar.
- La llamada al modelo ya no retiene conexiones a la base, pero sí un hilo (200); con más tráfico haría
  falta una cola. El orden de mensajes por conversación vive en memoria (un solo proceso).
- Cada bot procesa sus mensajes de uno en uno.
- No se manejan festivos, varios puestos ni recordatorios; al cancelar desde el panel no se avisa al cliente.
- El límite de peticiones vive en memoria (un solo proceso).
- El filtro de precios solo revisa valores escritos con `$`.
- Sin llamadas de voz. WhatsApp no está integrado; sería otro archivo en `app/channels`.

## Informe de pruebas

Casos, capturas, errores corregidos y carga con k6: [docs/Informe-de-pruebas.pdf](docs/Informe-de-pruebas.pdf).
