"""Tests for GET /api/v1/agent/status and trigger metadata on GET /api/v1/agent/runs."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.models import AgentRunRow, PaperPositionRow, SignalRow
from app.db.session import ensure_bot_config
from app.main import create_app
from app.market_data import TickerQuote
from app.services.hybrid_trigger import HybridTriggerDetector

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _setup_db(tmp_path: Path, name: str, monkeypatch: pytest.MonkeyPatch) -> str:
    db_url = f"sqlite:///{tmp_path / name}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    return db_url


def _make_settings(db_url: str, **overrides: Any) -> Settings:
    params: Dict[str, Any] = {
        "trading_mode": "PAPER",
        "market_type": "SPOT",
        "database_url": db_url,
        "api_auth_token": "status-test-token",
        "llm_provider": "mock",
        "scheduler_enabled": False,
        "hybrid_trigger_enabled": True,
        "hybrid_price_change_pct": 3.0,
        "hybrid_window_minutes": 60,
        "hybrid_cooldown_minutes": 120,
        "hybrid_skip_near_cycle_minutes": 15,
        "hybrid_max_triggers_per_day": 8,
    }
    params.update(overrides)
    return Settings(**params)


def _quote(symbol: str, price: str) -> TickerQuote:
    val = Decimal(price)
    return TickerQuote(symbol=symbol, bid=val, ask=val, last=val, timestamp_ms=1700000000000)


def test_hybrid_trigger_get_status_tracks_last_event_rollover_and_revert() -> None:
    detector = HybridTriggerDetector(
        enabled=True,
        price_change_pct=3.0,
        window_minutes=60,
        cooldown_minutes=120,
        skip_near_cycle_minutes=0,
        max_triggers_per_day=8,
    )
    t0 = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
    initial = detector.get_status(now=t0)
    assert initial["enabled"] is True
    assert initial["triggers_used_today"] == 0
    assert initial["max_triggers_per_day"] == 8
    assert initial["price_change_pct_threshold"] == 3.0
    assert initial["window_minutes"] == 60
    assert initial["cooldown_minutes"] == 120
    assert initial["last_trigger_at"] is None
    assert initial["last_trigger_symbol"] is None
    assert initial["last_trigger_reason"] is None

    # Seed baseline and trigger +4% move on SOL/USDT.
    detector.evaluate_tickers({"SOL/USDT": _quote("SOL/USDT", "100.0")}, now=t0)
    events1 = detector.evaluate_tickers(
        {"SOL/USDT": _quote("SOL/USDT", "104.0")},
        now=t0 + timedelta(minutes=5),
    )
    assert len(events1) == 1
    st1 = detector.get_status(now=t0 + timedelta(minutes=6))
    assert st1["triggers_used_today"] == 1
    assert st1["last_trigger_symbol"] == "SOL/USDT"
    assert st1["last_trigger_reason"] == "+4.00% in 60m"
    assert st1["last_trigger_at"] == t0 + timedelta(minutes=5)

    # Trigger second event on ETH/USDT and revert it -> restores SOL/USDT as last event.
    t1 = t0 + timedelta(minutes=10)
    detector.evaluate_tickers({"ETH/USDT": _quote("ETH/USDT", "3000.0")}, now=t1)
    events2 = detector.evaluate_tickers(
        {"ETH/USDT": _quote("ETH/USDT", "3120.0")},
        now=t1 + timedelta(minutes=2),
    )
    assert len(events2) == 1
    assert detector.get_status(now=t1 + timedelta(minutes=3))["last_trigger_symbol"] == "ETH/USDT"
    assert detector.get_status(now=t1 + timedelta(minutes=3))["triggers_used_today"] == 2

    detector.revert_trigger("ETH/USDT")
    st_after_revert = detector.get_status(now=t1 + timedelta(minutes=4))
    assert st_after_revert["triggers_used_today"] == 1
    assert st_after_revert["last_trigger_symbol"] == "SOL/USDT"

    # Next UTC day resets triggers_used_today to 0.
    next_day = t0 + timedelta(days=1)
    st_next_day = detector.get_status(now=next_day)
    assert st_next_day["triggers_used_today"] == 0


def test_agent_status_endpoint_auth_and_sl_cooldowns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "agent_status.db", monkeypatch)
    app = create_app(settings=_make_settings(db_url))
    client = TestClient(app)
    headers = {"Authorization": "Bearer status-test-token"}

    # Requires bearer auth.
    unauth = client.get("/api/v1/agent/status")
    assert unauth.status_code == 401

    now = datetime.now(timezone.utc)
    with app.state.session_factory() as session:
        cfg = ensure_bot_config(session, app.state.settings)
        cfg.sl_cooldown_hours = 8
        # Active SL cooldown on BNB/USDT (closed 2h ago -> ~6h remaining).
        session.add(
            PaperPositionRow(
                symbol="BNB/USDT",
                status="CLOSED",
                quantity=Decimal("1.0"),
                entry_price=Decimal("600.0"),
                cost_basis_quote=Decimal("600.0"),
                stop_loss_price=Decimal("580.0"),
                take_profit_price=Decimal("650.0"),
                opened_at=now - timedelta(hours=10),
                closed_at=now - timedelta(hours=2),
                exit_price=Decimal("580.0"),
                close_reason="STOP_LOSS",
                realized_pnl_quote=Decimal("-20.0"),
            )
        )
        # Shorter active SL cooldown on XRP/USDT (closed 6h ago -> ~2h remaining).
        session.add(
            PaperPositionRow(
                symbol="XRP/USDT",
                status="CLOSED",
                quantity=Decimal("100.0"),
                entry_price=Decimal("2.0"),
                cost_basis_quote=Decimal("200.0"),
                stop_loss_price=Decimal("1.9"),
                take_profit_price=Decimal("2.3"),
                opened_at=now - timedelta(hours=12),
                closed_at=now - timedelta(hours=6),
                exit_price=Decimal("1.9"),
                close_reason="STOP_LOSS",
                realized_pnl_quote=Decimal("-10.0"),
            )
        )
        # Expired SL cooldown on ADA/USDT (closed 10h ago).
        session.add(
            PaperPositionRow(
                symbol="ADA/USDT",
                status="CLOSED",
                quantity=Decimal("100.0"),
                entry_price=Decimal("1.0"),
                cost_basis_quote=Decimal("100.0"),
                stop_loss_price=Decimal("0.95"),
                take_profit_price=Decimal("1.15"),
                opened_at=now - timedelta(hours=20),
                closed_at=now - timedelta(hours=10),
                exit_price=Decimal("0.95"),
                close_reason="STOP_LOSS",
                realized_pnl_quote=Decimal("-5.0"),
            )
        )
        # SOL/USDT closed by SL 1h ago, BUT currently has an OPEN position -> excluded.
        session.add(
            PaperPositionRow(
                symbol="SOL/USDT",
                status="CLOSED",
                quantity=Decimal("1.0"),
                entry_price=Decimal("150.0"),
                cost_basis_quote=Decimal("150.0"),
                stop_loss_price=Decimal("140.0"),
                take_profit_price=Decimal("170.0"),
                opened_at=now - timedelta(hours=5),
                closed_at=now - timedelta(hours=1),
                exit_price=Decimal("140.0"),
                close_reason="STOP_LOSS",
                realized_pnl_quote=Decimal("-10.0"),
            )
        )
        session.add(
            PaperPositionRow(
                symbol="SOL/USDT",
                status="OPEN",
                quantity=Decimal("1.0"),
                entry_price=Decimal("145.0"),
                cost_basis_quote=Decimal("145.0"),
                stop_loss_price=Decimal("138.0"),
                take_profit_price=Decimal("165.0"),
                opened_at=now - timedelta(minutes=30),
            )
        )
        session.commit()

    # Fire one hybrid trigger on BTC/USDT so last_trigger_* is populated.
    detector = app.state.scheduler.hybrid_trigger
    detector.evaluate_tickers(
        {"BTC/USDT": _quote("BTC/USDT", "50000.0")},
        now=now - timedelta(minutes=10),
    )
    detector.evaluate_tickers(
        {"BTC/USDT": _quote("BTC/USDT", "52000.0")},
        now=now - timedelta(minutes=2),
    )

    resp = client.get("/api/v1/agent/status", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    hybrid = body["hybrid_trigger"]
    assert hybrid["enabled"] is True
    assert hybrid["triggers_used_today"] == 1
    assert hybrid["max_triggers_per_day"] == 8
    assert hybrid["price_change_pct_threshold"] == 3.0
    assert hybrid["window_minutes"] == 60
    assert hybrid["cooldown_minutes"] == 120
    assert hybrid["last_trigger_symbol"] == "BTC/USDT"
    assert hybrid["last_trigger_reason"] == "+4.00% in 60m"
    assert hybrid["last_trigger_at"].endswith("Z")

    cooldowns = body["sl_cooldowns"]
    assert [c["symbol"] for c in cooldowns] == ["XRP/USDT", "BNB/USDT"]
    assert cooldowns[0]["remaining_seconds"] < cooldowns[1]["remaining_seconds"]
    assert cooldowns[0]["expires_at"].endswith("Z")
    assert cooldowns[1]["expires_at"].endswith("Z")


def test_agent_runs_exposes_trigger_source_reason_and_signal_action(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "agent_runs_meta.db", monkeypatch)
    app = create_app(settings=_make_settings(db_url))
    client = TestClient(app)
    headers = {"Authorization": "Bearer status-test-token"}

    now = datetime.now(timezone.utc)
    with app.state.session_factory() as session:
        sig_buy = SignalRow(
            symbol="SOL/USDT",
            action="BUY",
            timeframe="4h",
            status="EXECUTED",
            risk_status="APPROVED",
            confidence=Decimal("0.80"),
            stop_loss_pct=Decimal("0.03"),
            take_profit_pct=Decimal("0.07"),
            requested_size_pct=Decimal("0.05"),
            rationale="Breakout forte",
            raw_ai_payload={"action": "BUY", "symbol": "SOL/USDT"},
            created_at=now - timedelta(minutes=5),
        )
        sig_hold = SignalRow(
            symbol="BTC/USDT",
            action="HOLD",
            timeframe="4h",
            status="APPROVED",
            risk_status="APPROVED",
            confidence=Decimal("0.55"),
            rationale="Lateral",
            raw_ai_payload={"action": "HOLD", "symbol": "BTC/USDT"},
            created_at=now - timedelta(hours=4),
        )
        session.add_all([sig_buy, sig_hold])
        session.flush()

        # Hybrid event linked to BUY signal.
        session.add(
            AgentRunRow(
                symbol="SOL/USDT",
                timeframe="4h",
                provider="mock",
                model_name="mock-v1",
                status="SUCCESS",
                latency_ms=42,
                input_context_json={
                    "symbol": "SOL/USDT",
                    "trigger": {
                        "source": "hybrid_event",
                        "reason": "+3.50% in 60m",
                    },
                },
                signal_id=sig_buy.id,
                created_at=now - timedelta(minutes=5),
            )
        )
        # Legacy scheduled row without "trigger" key in input_context_json.
        session.add(
            AgentRunRow(
                symbol="BTC/USDT",
                timeframe="4h",
                provider="mock",
                model_name="mock-v1",
                status="SUCCESS",
                latency_ms=19,
                input_context_json={"symbol": "BTC/USDT"},
                signal_id=sig_hold.id,
                created_at=now - timedelta(hours=4),
            )
        )
        session.commit()

    resp = client.get("/api/v1/agent/runs", headers=headers)
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == 2

    hybrid_item = next(item for item in items if item["symbol"] == "SOL/USDT")
    assert hybrid_item["trigger_source"] == "hybrid_event"
    assert hybrid_item["trigger_reason"] == "+3.50% in 60m"
    assert hybrid_item["signal_action"] == "BUY"
    assert hybrid_item["signal_status"] == "EXECUTED"

    legacy_item = next(item for item in items if item["symbol"] == "BTC/USDT")
    assert legacy_item["trigger_source"] == "scheduled"
    assert legacy_item["trigger_reason"] is None
    assert legacy_item["signal_action"] == "HOLD"
    assert legacy_item["signal_status"] == "APPROVED"
