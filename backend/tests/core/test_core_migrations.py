"""La migration Alembic initiale crée exactement le schéma des modèles, et se défait proprement."""
from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from app.models import Base

BACKEND = Path(__file__).resolve().parents[2]
TABLES = {"users", "courses", "documents", "document_chunks", "generations", "questions", "flashcards",
          "quiz_attempts", "user_progress", "api_usage_daily"}


def _cfg(url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def test_upgrade_matches_models_then_downgrade(tmp_path):
    url = f"sqlite:///{(tmp_path / 'mig.db').as_posix()}"
    cfg = _cfg(url)
    command.upgrade(cfg, "head")

    engine = create_engine(url)
    with engine.connect() as conn:
        assert TABLES <= set(inspect(conn).get_table_names())
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
        assert diff == [], diff

    command.downgrade(cfg, "base")
    with engine.connect() as conn:
        assert not (TABLES & set(inspect(conn).get_table_names()))
    engine.dispose()


def test_migration_0002_adds_and_removes_api_usage_daily(tmp_path):
    url = f"sqlite:///{(tmp_path / 'mig2.db').as_posix()}"
    cfg = _cfg(url)
    command.upgrade(cfg, "0001_initial")
    engine = create_engine(url)
    with engine.connect() as conn:
        assert "api_usage_daily" not in inspect(conn).get_table_names()
    command.upgrade(cfg, "0002_api_usage_quota")
    with engine.connect() as conn:
        insp = inspect(conn)
        assert "api_usage_daily" in insp.get_table_names()
        uniques = {tuple(u["column_names"]) for u in insp.get_unique_constraints("api_usage_daily")}
        assert ("user_id", "day") in uniques
    command.downgrade(cfg, "0001_initial")
    with engine.connect() as conn:
        assert "api_usage_daily" not in inspect(conn).get_table_names()
        assert "users" in inspect(conn).get_table_names()
    engine.dispose()
