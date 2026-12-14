"""Alembic environment configuration supporting SQLite (batch mode) and PostgreSQL."""

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from dotenv import dotenv_values
from sqlalchemy.engine.url import make_url

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db.base import Base  # noqa: E402
import app.db.models  # noqa: E402,F401
from app.db.session import create_db_engine, ensure_sqlite_parent_dir  # noqa: E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

env_database_url = os.getenv("DATABASE_URL")
if not (env_database_url and env_database_url.strip()):
    env_file = BACKEND_ROOT / ".env"
    if env_file.is_file():
        env_database_url = dotenv_values(env_file).get("DATABASE_URL")
if env_database_url and env_database_url.strip():
    config.set_main_option("sqlalchemy.url", env_database_url.strip())

target_metadata = Base.metadata


def _get_url() -> str:
    url = config.get_main_option("sqlalchemy.url")
    if not url:
        raise RuntimeError("sqlalchemy.url is not configured for Alembic.")
    return url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = _get_url()
    is_sqlite = make_url(url).get_backend_name() == "sqlite"
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=is_sqlite,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    url = _get_url()
    ensure_sqlite_parent_dir(url)
    is_sqlite = make_url(url).get_backend_name() == "sqlite"
    connectable = create_db_engine(url)

    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                render_as_batch=is_sqlite,
                compare_type=True,
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
