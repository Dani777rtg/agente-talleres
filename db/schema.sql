-- Aislamiento en tres capas:
--   1. Toda tabla de un taller lleva workshop_id dentro de su llave primaria.
--   2. Las llaves foráneas son compuestas: una fila no puede apuntar a otro taller.
--   3. Seguridad por fila (RLS): el rol de la aplicación solo ve el taller fijado
--      en la transacción con app.workshop_id.
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE workshop (
    id              integer PRIMARY KEY,
    slug            text NOT NULL UNIQUE,
    name            text NOT NULL,
    register        text NOT NULL CHECK (register IN ('tu', 'usted')),
    style           text NOT NULL,
    greeting        text NOT NULL,
    service_word    text NOT NULL,
    part_word       text NOT NULL,
    timezone        text NOT NULL DEFAULT 'America/Bogota',
    discount_percent integer NOT NULL CHECK (discount_percent BETWEEN 0 AND 100),
    frequent_visits integer NOT NULL CHECK (frequent_visits > 0),
    staff_link_code text NOT NULL,
    staff_chat_id   text
);

CREATE TABLE workshop_hours (
    workshop_id integer NOT NULL REFERENCES workshop,
    weekday     integer NOT NULL CHECK (weekday BETWEEN 0 AND 6), -- 0 = lunes
    opens       time NOT NULL,
    closes      time NOT NULL CHECK (closes > opens),
    PRIMARY KEY (workshop_id, weekday)
);

CREATE TABLE service (
    workshop_id  integer NOT NULL REFERENCES workshop,
    id           integer NOT NULL,
    name         text NOT NULL,
    price_cop    integer NOT NULL CHECK (price_cop >= 0),
    duration_min integer NOT NULL CHECK (duration_min > 0),
    PRIMARY KEY (workshop_id, id)
);

-- El mismo teléfono en dos talleres son dos clientes distintos.
CREATE TABLE customer (
    workshop_id integer NOT NULL REFERENCES workshop,
    id          bigint GENERATED ALWAYS AS IDENTITY,
    name        text NOT NULL,
    phone       text NOT NULL,
    PRIMARY KEY (workshop_id, id),
    UNIQUE (workshop_id, phone)
);

CREATE TABLE conversation (
    workshop_id    integer NOT NULL REFERENCES workshop,
    id             bigint GENERATED ALWAYS AS IDENTITY,
    channel        text NOT NULL CHECK (channel IN ('web', 'telegram')),
    external_id    text NOT NULL,          -- chat de Telegram o hash de la sesión web
    customer_id    bigint,
    verified_until timestamptz,            -- hasta cuándo se confía en la identidad
    status         text NOT NULL DEFAULT 'bot' CHECK (status IN ('bot', 'human')),
    handoff_reason text,
    pending        jsonb,                  -- acción esperando el botón Confirmar
    unknown_count  integer NOT NULL DEFAULT 0,
    updated_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (workshop_id, id),
    UNIQUE (workshop_id, channel, external_id),
    FOREIGN KEY (workshop_id, customer_id) REFERENCES customer (workshop_id, id)
);

CREATE TABLE message (
    workshop_id     integer NOT NULL,
    id              bigint GENERATED ALWAYS AS IDENTITY,
    conversation_id bigint NOT NULL,
    sender          text NOT NULL CHECK (sender IN ('customer', 'bot', 'staff')),
    content         text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (workshop_id, id),
    FOREIGN KEY (workshop_id, conversation_id) REFERENCES conversation (workshop_id, id)
);
CREATE INDEX ON message (workshop_id, conversation_id, id);

CREATE TABLE appointment (
    workshop_id      integer NOT NULL,
    id               bigint GENERATED ALWAYS AS IDENTITY,
    customer_id      bigint NOT NULL,
    service_id       integer NOT NULL,
    period           tstzrange NOT NULL,
    status           text NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'cancelled')),
    base_price       integer NOT NULL,
    discount_percent integer NOT NULL DEFAULT 0,
    final_price      integer NOT NULL,
    contact_name     text NOT NULL,
    idempotency_key  text NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (workshop_id, id),
    UNIQUE (workshop_id, idempotency_key),
    FOREIGN KEY (workshop_id, customer_id) REFERENCES customer (workshop_id, id),
    FOREIGN KEY (workshop_id, service_id) REFERENCES service (workshop_id, id),
    -- Un puesto por taller: la base rechaza dos citas confirmadas que se crucen,
    -- aunque lleguen exactamente al mismo tiempo.
    CONSTRAINT no_overlap EXCLUDE USING gist (workshop_id WITH =, period WITH &&)
        WHERE (status = 'confirmed')
);

CREATE TABLE verification_code (
    workshop_id     integer NOT NULL,
    conversation_id bigint NOT NULL,
    customer_id     bigint NOT NULL,
    code_hash       text NOT NULL,
    attempts        integer NOT NULL DEFAULT 0,
    expires_at      timestamptz NOT NULL,
    PRIMARY KEY (workshop_id, conversation_id),
    FOREIGN KEY (workshop_id, conversation_id) REFERENCES conversation (workshop_id, id),
    FOREIGN KEY (workshop_id, customer_id) REFERENCES customer (workshop_id, id)
);

-- Relaciona el aviso que recibe el personal en Telegram con su conversación.
CREATE TABLE staff_relay (
    workshop_id     integer NOT NULL,
    chat_id         text NOT NULL,
    message_id      bigint NOT NULL,
    conversation_id bigint NOT NULL,
    PRIMARY KEY (workshop_id, chat_id, message_id),
    FOREIGN KEY (workshop_id, conversation_id) REFERENCES conversation (workshop_id, id)
);

-- Telegram puede reenviar un mismo mensaje.
CREATE TABLE processed_update (
    workshop_id integer NOT NULL REFERENCES workshop,
    update_id   bigint NOT NULL,
    PRIMARY KEY (workshop_id, update_id)
);

CREATE TABLE panel_user (
    username      text PRIMARY KEY,
    password_hash text NOT NULL,
    role          text NOT NULL CHECK (role IN ('platform', 'staff')),
    workshop_id   integer REFERENCES workshop,
    CHECK ((role = 'platform') = (workshop_id IS NULL))
);

CREATE TABLE panel_session (
    token_hash text PRIMARY KEY,
    username   text NOT NULL REFERENCES panel_user ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);

-- Roles ------------------------------------------------------------------
REVOKE ALL ON SCHEMA public FROM public;
GRANT USAGE ON SCHEMA public TO taller_app, taller_admin;

-- Rol del agente y del personal: siempre limitado a un taller.
GRANT SELECT ON workshop, workshop_hours, service TO taller_app;
GRANT UPDATE (staff_chat_id) ON workshop TO taller_app;
GRANT SELECT, INSERT, UPDATE ON customer, conversation, appointment TO taller_app;
GRANT SELECT, INSERT ON message TO taller_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON verification_code, staff_relay TO taller_app;
GRANT SELECT, INSERT ON processed_update TO taller_app;
-- Rol del administrador de plataforma: ve todo y maneja las cuentas del panel.
GRANT SELECT ON ALL TABLES IN SCHEMA public TO taller_admin;
GRANT INSERT, UPDATE, DELETE ON panel_session TO taller_admin;

DO $$
DECLARE t text; col text;
BEGIN
  FOREACH t IN ARRAY ARRAY['workshop','workshop_hours','service','customer','conversation',
                           'message','appointment','verification_code','staff_relay',
                           'processed_update'] LOOP
    col := CASE WHEN t = 'workshop' THEN 'id' ELSE 'workshop_id' END;
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant ON %I TO taller_app
         USING (%I = nullif(current_setting(''app.workshop_id'', true), '''')::int)
         WITH CHECK (%I = nullif(current_setting(''app.workshop_id'', true), '''')::int)',
      t, col, col);
    EXECUTE format('CREATE POLICY platform ON %I FOR SELECT TO taller_admin USING (true)', t);
  END LOOP;
END $$;

-- Única consulta permitida sin taller fijado: traducir la URL a un id.
CREATE FUNCTION public_workshops() RETURNS TABLE (id integer, slug text, name text)
    LANGUAGE sql SECURITY DEFINER SET search_path = public AS
    'SELECT id, slug, name FROM workshop ORDER BY id';
REVOKE ALL ON FUNCTION public_workshops() FROM public;
GRANT EXECUTE ON FUNCTION public_workshops() TO taller_app, taller_admin;
