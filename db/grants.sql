-- Permisos de la edición desde el panel. Se aplican en cada arranque (son idempotentes),
-- así una base que ya existe los recibe sin borrar datos.
-- El personal escribe con taller_app: la seguridad por fila lo limita a su taller.
GRANT INSERT, UPDATE ON service TO taller_app;
GRANT INSERT, UPDATE, DELETE ON workshop_hours TO taller_app;
GRANT UPDATE (greeting, discount_percent, frequent_visits) ON workshop TO taller_app;
-- Las cuentas del panel solo las maneja el administrador de plataforma.
GRANT INSERT, DELETE ON panel_user TO taller_admin;
