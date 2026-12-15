from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

# Les tests utilisent une base dédiée, jamais la base de développement.
TEST_DB_URL = os.environ.get("NEORYS_TEST_DATABASE_URL",
                             "postgresql+psycopg://neorys:neorys@localhost:5432/neorys_test")
os.environ["NEORYS_DATABASE_URL"] = TEST_DB_URL
os.environ.setdefault("NEORYS_DEMO_MODE", "true")
os.environ["NEORYS_LLM_PROVIDER"] = "offline"  # les tests n'appellent jamais d'API externe
os.environ["LLM_PROVIDER"] = "offline"  # la forme sans préfixe l'emporte : on la neutralise aussi
os.environ.pop("EXTRACTION_STRATEGY", None)
os.environ["LLM_CACHE"] = "false"  # le cache des réponses est testé explicitement (test_llm_local.py)
os.environ["EMBED_PROVIDER"] = "lexical"  # plongements sans modèle (la forme sans préfixe l'emporte)
os.environ["OIDC_ENABLED"] = "false"  # connexion ENT : activée test par test, avec un Keycloak simulé
os.environ.pop("NEORYS_EXTRACTION_STRATEGY", None)
os.environ.setdefault("NEORYS_STORAGE_DIR", tempfile.mkdtemp(prefix="neorys-test-storage-"))

from app.packs.yaml_source import read_and_validate
from app.services.demo_data import read_demo, read_expected_states

DATA_DIR = Path(os.environ.get("NEORYS_DATA_DIR", Path(__file__).resolve().parents[2] / "data"))
PACK_DIR = DATA_DIR / "packs" / "maths-equations-inequations-1"
DEMO_DIR = DATA_DIR / "demo"


@pytest.fixture(scope="session")
def pack():
    return read_and_validate(PACK_DIR)


@pytest.fixture(scope="session")
def demo():
    return read_demo(DEMO_DIR)


@pytest.fixture(scope="session")
def expected_states():
    return read_expected_states(DEMO_DIR)


# --------------------------------------------------------------------------- base de données
def _db_available() -> bool:
    from sqlalchemy import create_engine, text

    try:
        with create_engine(TEST_DB_URL).connect() as c:
            c.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture(scope="session")
def migrated_db():
    """Base de test vierge, migrée par Alembic (teste aussi les migrations)."""
    if not _db_available():
        pytest.skip(f"PostgreSQL de test indisponible ({TEST_DB_URL})")
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    from alembic import command

    eng = create_engine(TEST_DB_URL)
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    cfg.attributes["database_url"] = TEST_DB_URL
    command.upgrade(cfg, "head")
    return TEST_DB_URL


@pytest.fixture(scope="session")
def seeded_db(migrated_db):
    from app.db import session_factory
    from app.services.seed import reset_demo

    with session_factory(migrated_db)() as db:
        reset_demo(db, DATA_DIR)
    return migrated_db


@pytest.fixture
def db(seeded_db):
    from app.db import session_factory

    s = session_factory(seeded_db)()
    yield s
    s.rollback()
    s.close()
