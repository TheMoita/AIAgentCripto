"""Database engine, SQLite WAL hardening, and session helpers."""

from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sqlalchemy import Engine, create_engine, event, inspect, select, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import BotConfigRow, PaperAccountRow

if TYPE_CHECKING:
    from app.config import Settings


def ensure_sqlite_parent_dir(database_url: str) -> None:
    """Create the parent directory for file-backed SQLite databases if needed."""
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite" and url.database and url.database != ":memory:":
        Path(url.database).expanduser().resolve().parent.mkdir(
            parents=True, exist_ok=True
        )


def ensure_additive_schema_columns(engine: Engine) -> None:
    """Idempotently add non-destructive columns introduced after Alembic 0005."""
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    stmts = []
    if "bot_config" in table_names:
        bot_cols = {col["name"] for col in inspector.get_columns("bot_config")}
        if "pause_new_entries" not in bot_cols:
            stmts.append(
                "ALTER TABLE bot_config "
                "ADD COLUMN pause_new_entries BOOLEAN NOT NULL DEFAULT 0"
            )
    if "paper_positions" in table_names:
        pos_cols = {col["name"] for col in inspector.get_columns("paper_positions")}
        if "universe_source" not in pos_cols:
            stmts.append(
                "ALTER TABLE paper_positions "
                "ADD COLUMN universe_source VARCHAR(16)"
            )
    if stmts:
        with engine.begin() as conn:
            for stmt in stmts:
                conn.execute(text(stmt))


def create_db_engine(database_url: str) -> Engine:
    """Create a SQLAlchemy Engine with SQLite WAL/FK hardening or PostgreSQL pooling."""
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite":
        ensure_sqlite_parent_dir(database_url)
        engine = create_engine(
            database_url,
            connect_args={"check_same_thread": False, "timeout": 5},
        )

        @event.listens_for(engine, "connect")
        def _configure_sqlite_pragmas(dbapi_connection: Any, _record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

        ensure_additive_schema_columns(engine)
        return engine

    engine = create_engine(database_url, pool_pre_ping=True)
    ensure_additive_schema_columns(engine)
    return engine


def create_session_factory(engine: Engine) -> sessionmaker:
    """Create a configured SQLAlchemy sessionmaker."""
    return sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def ensure_bot_config(session: Session, settings: "Settings") -> BotConfigRow:
    """Return the singleton BotConfigRow, seeding from Settings if absent."""
    row = session.scalars(select(BotConfigRow)).first()
    if row is not None:
        return row

    row = BotConfigRow(
        singleton_guard=True,
        trading_mode=settings.trading_mode,
        market_type=settings.market_type,
        exchange_id=settings.exchange_id,
        quote_currency="USDT",
        pair_whitelist=sorted(settings.pair_whitelist),
        max_position_size_pct=settings.max_position_size_pct,
        max_position_size_quote=settings.max_position_size_quote,
        max_open_positions=settings.max_open_positions,
        require_stop_loss=True,
        min_stop_loss_pct=settings.min_stop_loss_pct,
        max_stop_loss_pct=settings.max_stop_loss_pct,
        min_risk_reward_ratio=settings.min_risk_reward_ratio,
        max_daily_drawdown_pct=settings.max_daily_drawdown_pct,
        symbol_cooldown_minutes=settings.symbol_cooldown_minutes,
        min_confidence=settings.min_confidence,
        execution_mode=settings.execution_mode,
        signal_ttl_minutes=settings.signal_ttl_minutes,
        sl_cooldown_hours=settings.sl_cooldown_hours,
        universe_mode=settings.universe_mode,
        scanner_max_candidates=settings.scanner_max_candidates,
        scanner_min_volume_usdt=settings.scanner_min_volume_usdt,
        kill_switch=settings.kill_switch,
        pause_new_entries=False,
        updated_by="auto_seed",
    )
    session.add(row)
    session.flush()
    return row


def ensure_paper_account(session: Session, settings: "Settings") -> PaperAccountRow:
    """Return the singleton PaperAccountRow, seeding initial USDT balance if absent."""
    account = session.scalars(select(PaperAccountRow)).first()
    if account is not None:
        return account

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    initial_balance = settings.paper_initial_balance_usdt
    account = PaperAccountRow(
        singleton_guard=True,
        quote_currency="USDT",
        initial_balance_quote=initial_balance,
        available_quote_balance=initial_balance,
        daily_start_equity_quote=initial_balance,
        daily_start_date=today,
    )
    session.add(account)
    session.flush()
    return account
