"""Database schema, SQLite WAL hardening, Alembic migration, and constraint tests."""

from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.db.models import (
    AgentRunRow,
    BotConfigRow,
    OrderRow,
    PaperAccountRow,
    PaperPositionRow,
    PortfolioSnapshotRow,
    SignalRow,
)
from app.db.session import create_db_engine, create_session_factory

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _alembic_config(db_url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def _migrate_fresh_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    db_path = tmp_path / "nested" / "test_crypto.db"
    db_url = f"sqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    command.upgrade(_alembic_config(db_url), "head")
    return db_url


def test_sqlite_wal_busy_timeout_and_foreign_keys_pragmas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _migrate_fresh_db(tmp_path, monkeypatch)
    engine = create_db_engine(db_url)
    try:
        with engine.connect() as conn:
            journal_mode = conn.execute(text("PRAGMA journal_mode")).scalar()
            busy_timeout = conn.execute(text("PRAGMA busy_timeout")).scalar()
            foreign_keys = conn.execute(text("PRAGMA foreign_keys")).scalar()
            assert str(journal_mode).lower() == "wal"
            assert int(busy_timeout) == 5000
            assert int(foreign_keys) == 1
    finally:
        engine.dispose()


def test_alembic_upgrade_downgrade_and_phase2_seeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _migrate_fresh_db(tmp_path, monkeypatch)
    cfg = _alembic_config(db_url)

    engine = create_db_engine(db_url)
    try:
        table_names = set(inspect(engine).get_table_names())
        assert {
            "bot_config",
            "signals",
            "orders",
            "portfolio_snapshots",
            "paper_accounts",
            "paper_positions",
            "agent_runs",
            "alembic_version",
        }.issubset(table_names)
        signal_cols = {col["name"] for col in inspect(engine).get_columns("signals")}
        assert "reference_price" in signal_cols
        agent_run_cols = {
            col["name"] for col in inspect(engine).get_columns("agent_runs")
        }
        assert {
            "prompt_tokens",
            "output_tokens",
            "thoughts_tokens",
            "total_tokens",
        }.issubset(agent_run_cols)

        SessionFactory = create_session_factory(engine)
        with SessionFactory() as session:
            bot_rows = session.scalars(select(BotConfigRow)).all()
            assert len(bot_rows) == 1
            seeded = bot_rows[0]
            assert seeded.singleton_guard is True
            assert seeded.trading_mode == "PAPER"
            assert seeded.market_type == "SPOT"
            assert seeded.pair_whitelist == ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
            assert seeded.max_open_positions == 3
            assert Decimal(seeded.min_stop_loss_pct) == Decimal("0.01")
            assert Decimal(seeded.max_stop_loss_pct) == Decimal("0.08")
            assert Decimal(seeded.min_risk_reward_ratio) == Decimal("1.5")
            assert Decimal(seeded.max_daily_drawdown_pct) == Decimal("0.03")
            assert seeded.symbol_cooldown_minutes == 240
            assert Decimal(seeded.min_confidence) == Decimal("0.65")
            assert seeded.execution_mode == "COPILOT"
            assert seeded.signal_ttl_minutes == 30
            assert seeded.sl_cooldown_hours == 8
            assert seeded.universe_mode == "WHITELIST"
            assert seeded.scanner_max_candidates == 4
            assert Decimal(seeded.scanner_min_volume_usdt) == Decimal("50000000")
            assert seeded.kill_switch is False

            paper_rows = session.scalars(select(PaperAccountRow)).all()
            assert len(paper_rows) == 1
            assert Decimal(paper_rows[0].initial_balance_quote) == Decimal(
                "1000.00000000"
            )
            assert Decimal(paper_rows[0].available_quote_balance) == Decimal(
                "1000.00000000"
            )
    finally:
        engine.dispose()

    command.downgrade(cfg, "0004_agent_run_tokens")
    engine_phase4 = create_db_engine(db_url)
    try:
        bot_cols_p4 = {
            col["name"] for col in inspect(engine_phase4).get_columns("bot_config")
        }
        assert "sl_cooldown_hours" not in bot_cols_p4
        assert "universe_mode" not in bot_cols_p4
        assert "scanner_max_candidates" not in bot_cols_p4
        assert "scanner_min_volume_usdt" not in bot_cols_p4
    finally:
        engine_phase4.dispose()

    command.downgrade(cfg, "0003_phase3_agent_audit")
    engine_phase3 = create_db_engine(db_url)
    try:
        agent_cols_p3 = {
            col["name"] for col in inspect(engine_phase3).get_columns("agent_runs")
        }
        assert "prompt_tokens" not in agent_cols_p3
        assert "total_tokens" not in agent_cols_p3
    finally:
        engine_phase3.dispose()

    command.downgrade(cfg, "0002_phase2_spec_alignment")
    engine_phase2 = create_db_engine(db_url)
    try:
        tables_phase2 = set(inspect(engine_phase2).get_table_names())
        assert "agent_runs" not in tables_phase2
        signal_cols_p2 = {
            col["name"] for col in inspect(engine_phase2).get_columns("signals")
        }
        assert "reference_price" not in signal_cols_p2
    finally:
        engine_phase2.dispose()

    command.downgrade(cfg, "0001_initial_schema")
    engine_mid = create_db_engine(db_url)
    try:
        tables_mid = set(inspect(engine_mid).get_table_names())
        assert "paper_accounts" not in tables_mid
        assert "paper_positions" not in tables_mid
        assert {"bot_config", "signals", "orders", "portfolio_snapshots"}.issubset(
            tables_mid
        )
    finally:
        engine_mid.dispose()

    command.downgrade(cfg, "base")
    engine_base = create_db_engine(db_url)
    try:
        tables_base = set(inspect(engine_base).get_table_names())
        assert "bot_config" not in tables_base
    finally:
        engine_base.dispose()

    command.upgrade(cfg, "head")
    engine_reup = create_db_engine(db_url)
    try:
        tables_reup = set(inspect(engine_reup).get_table_names())
        assert {
            "paper_accounts",
            "paper_positions",
            "bot_config",
            "agent_runs",
        }.issubset(tables_reup)
    finally:
        engine_reup.dispose()


def test_bot_config_constraints_enforced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _migrate_fresh_db(tmp_path, monkeypatch)
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)

    try:
        with SessionFactory() as session:
            session.add(BotConfigRow())
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

        with SessionFactory() as session:
            cfg = session.scalars(select(BotConfigRow)).one()
            cfg.market_type = "FUTURES"
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

        with SessionFactory() as session:
            cfg = session.scalars(select(BotConfigRow)).one()
            cfg.execution_mode = "INVALID"
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
    finally:
        engine.dispose()


def test_signal_states_and_order_signal_id_uniqueness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _migrate_fresh_db(tmp_path, monkeypatch)
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)

    try:
        with SessionFactory() as session:
            sig = SignalRow(
                symbol="BTC/USDT",
                action="BUY",
                timeframe="4h",
                market_type="SPOT",
                trading_mode="PAPER",
                confidence=Decimal("0.85"),
                entry_price=Decimal("50000"),
                stop_loss_price=Decimal("48500"),
                take_profit_price=Decimal("53500"),
                stop_loss_pct=Decimal("0.03"),
                take_profit_pct=Decimal("0.07"),
                requested_size_pct=Decimal("0.05"),
                rationale="Breakout confirmed.",
                raw_ai_payload={"symbol": "BTC/USDT", "action": "BUY"},
                status="PENDING_APPROVAL",
                risk_status="APPROVED",
            )
            session.add(sig)
            session.flush()

            order1 = OrderRow(
                signal_id=sig.id,
                trigger_source="SIGNAL",
                trading_mode="PAPER",
                market_type="SPOT",
                exchange_id="binance",
                client_order_id="paper-001",
                symbol="BTC/USDT",
                side="BUY",
                order_type="MARKET",
                status="FILLED",
                quantity=Decimal("0.01"),
                filled_quantity=Decimal("0.01"),
                notional_quote=Decimal("500"),
                fee=Decimal("0.5"),
            )
            session.add(order1)
            session.commit()
            signal_id = sig.id

        # Second order for the same signal_id violates UNIQUE constraint
        with SessionFactory() as session:
            session.add(
                OrderRow(
                    signal_id=signal_id,
                    trigger_source="SIGNAL",
                    client_order_id="paper-002-duplicate",
                    symbol="BTC/USDT",
                    side="BUY",
                    order_type="MARKET",
                    quantity=Decimal("0.01"),
                    notional_quote=Decimal("500"),
                    fee=Decimal("0.5"),
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

        # Multiple protective orders with signal_id=None are allowed
        with SessionFactory() as session:
            session.add(
                OrderRow(
                    signal_id=None,
                    trigger_source="STOP_LOSS",
                    client_order_id="paper-sl-1",
                    symbol="BTC/USDT",
                    side="SELL",
                    order_type="MARKET",
                    quantity=Decimal("0.005"),
                    notional_quote=Decimal("240"),
                    fee=Decimal("0.24"),
                )
            )
            session.add(
                OrderRow(
                    signal_id=None,
                    trigger_source="TAKE_PROFIT",
                    client_order_id="paper-tp-1",
                    symbol="ETH/USDT",
                    side="SELL",
                    order_type="MARKET",
                    quantity=Decimal("0.1"),
                    notional_quote=Decimal("300"),
                    fee=Decimal("0.30"),
                )
            )
            session.commit()

        # Invalid signal status rejected
        with SessionFactory() as session:
            session.add(
                SignalRow(
                    symbol="BTC/USDT",
                    action="HOLD",
                    confidence=Decimal("0.5"),
                    rationale="Test.",
                    raw_ai_payload={},
                    status="UNKNOWN_STATE",
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

        # Orphan order rejected via PRAGMA foreign_keys=ON
        with SessionFactory() as session:
            session.add(
                OrderRow(
                    signal_id="missing-signal-id",
                    client_order_id="paper-orphan",
                    symbol="BTC/USDT",
                    side="BUY",
                    order_type="MARKET",
                    quantity=Decimal("0.01"),
                    notional_quote=Decimal("500"),
                    fee=Decimal("0.5"),
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

        # PaperPosition & PortfolioSnapshot sanity checks
        with SessionFactory() as session:
            session.add(
                PaperPositionRow(
                    symbol="BTC/USDT",
                    status="OPEN",
                    quantity=Decimal("0.01"),
                    entry_price=Decimal("50000"),
                    cost_basis_quote=Decimal("500.5"),
                )
            )
            session.add(
                PortfolioSnapshotRow(
                    total_equity_quote=Decimal("1000"),
                    available_quote_balance=Decimal("499.5"),
                    allocated_quote_value=Decimal("500.5"),
                    daily_start_equity_quote=Decimal("1000"),
                    daily_drawdown_pct=Decimal("0"),
                )
            )
            session.commit()

        # AgentRunRow valid + invalid status check
        with SessionFactory() as session:
            session.add(
                AgentRunRow(
                    symbol="BTC/USDT",
                    timeframe="4h",
                    provider="mock",
                    model_name="mock-deterministic-v1",
                    status="SUCCESS",
                    latency_ms=12,
                    input_context_json={"symbol": "BTC/USDT"},
                    raw_output_text='{"action":"HOLD"}',
                    signal_id=signal_id,
                )
            )
            session.commit()

        with SessionFactory() as session:
            session.add(
                AgentRunRow(
                    symbol="BTC/USDT",
                    timeframe="4h",
                    provider="mock",
                    model_name="mock-deterministic-v1",
                    status="INVALID_STATUS",
                    latency_ms=5,
                    input_context_json={},
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
    finally:
        engine.dispose()
