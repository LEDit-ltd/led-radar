"""Engine, sessions and Alembic migrations."""
from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from .config import Config

MIGRATIONS = Path(__file__).resolve().parent / "migrations"


def make_engine(cfg: Config) -> Engine:
    engine = create_engine(cfg.database_url)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def _pragmas(conn, _):
            cur = conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")   # the crawler threads write while others read
            cur.execute("PRAGMA busy_timeout=30000")
            cur.close()
    return engine


def alembic_config(url: str) -> AlembicConfig:
    ac = AlembicConfig()
    ac.set_main_option("script_location", MIGRATIONS.as_posix())
    ac.attributes["url"] = url  # not an ini option: passwords may contain '%'
    return ac


def migrate(cfg: Config, revision: str = "head") -> None:
    cfg.ensure_dirs()
    command.upgrade(alembic_config(cfg.database_url), revision)


def session_factory(engine: Engine) -> sessionmaker:
    return sessionmaker(engine, expire_on_commit=False)
