import os

# Las pruebas usan su propia base y nunca un modelo ni un bot reales.
os.environ["DB_NAME"] = os.environ.get("TEST_DB_NAME", "talleres_test")
os.environ["LLM_PROVIDER"] = "simulado"
for key in [k for k in os.environ if k.startswith(("TELEGRAM_BOT_TOKEN", "PANEL_PASSWORD"))]:
    del os.environ[key]

import pytest  # noqa: E402

from app import config, db  # noqa: E402
from app.migrate import migrate  # noqa: E402

for key in [k for k in os.environ if k.startswith(("TELEGRAM_BOT_TOKEN", "PANEL_PASSWORD"))]:
    del os.environ[key]
os.environ["LLM_PROVIDER"] = "simulado"


@pytest.fixture(autouse=True)
def fresh_database():
    db.close_pools()
    migrate(reset=True)
    yield
    db.close_pools()
