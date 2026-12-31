"""Acceso a la base. El taller se fija por transacción, nunca por lo que diga el modelo."""
from contextlib import contextmanager

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app import config

_pools: dict[str, ConnectionPool] = {}


def _pool(role: str) -> ConnectionPool:
    if role not in _pools:
        _pools[role] = ConnectionPool(
            config.db_url(role), min_size=1, max_size=20, open=True,
            kwargs={"row_factory": dict_row, "autocommit": True},
        )
    return _pools[role]


def close_pools() -> None:
    for pool in _pools.values():
        pool.close()
    _pools.clear()


@contextmanager
def tenant(workshop_id: int):
    """Transacción que solo puede ver y escribir datos de un taller."""
    with _pool("taller_app").connection() as conn, conn.transaction():
        # set_config(..., true) vale solo para esta transacción: la conexión
        # vuelve limpia al pool.
        conn.execute("SELECT set_config('app.workshop_id', %s, true)", (str(int(workshop_id)),))
        yield conn


@contextmanager
def platform():
    """Transacción del administrador de plataforma (ve todos los talleres)."""
    with _pool("taller_admin").connection() as conn, conn.transaction():
        yield conn


def public_workshops() -> list[dict]:
    with _pool("taller_app").connection() as conn:
        return conn.execute("SELECT * FROM public_workshops()").fetchall()
