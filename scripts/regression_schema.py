"""Read the schema revision required by the current checkout."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def expected_revision():
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    return ScriptDirectory.from_config(config).get_current_head()
