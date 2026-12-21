"""Tests for pause_new_entries, manual position close, system health-summary, and portfolio analytics."""

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from app.agent.providers import LLMProvider, LLMResponse
from app.config import Settings
from app.db.models import AgentRunRow, OrderRow, PaperPositionRow
from app.db.session import create_db_engine, ensure_additive_schema_columns, ensure_bot_config
from app.main import create_app
from app.market_data import Candle, MarketDataProvider, TickerQuote
from app.services.telegram_notifier import TelegramNotifier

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
        "api_auth_token": "upgrade-test-token",
        "llm_provider": "gemini",
        "llm_model": "gemini-3.5-flash-lite",
        "llm_symbol_delay_seconds": 0.0,
        "scheduler_enabled": False,
        "telegram_enabled": True,
        "telegram_bot_token": "tg-token",
        "telegram_chat_id": "123456",
        "hybrid_trigger_enabled": True,
        "hybrid_price_change_pct": 3.0,
        "hybrid_window_minutes": 60,
        "hybrid_cooldown_minutes": 120,
        "hybrid_skip_near_cycle_minutes": 0,
        "hybrid_max_triggers_per_day": 8,
    }
    params.update(overrides)
    return Settings(**params)


def _quote(symbol: str, bid: str, ask: str, last: str) -> TickerQuote:
    return TickerQuote(
        symbol=symbol,
        bid=Decimal(bid),
        ask=Decimal(ask),
        last=Decimal(last),
        timestamp_ms=1700000000000,
    )


class _RecordingNotifier(TelegramNotifier):
    def __init__(self) -> None:
        super().__init__(enabled=True, bot_token="tg-token", chat_id="123456")
        self.messages: List[str] = []

    def send(self, text: str) -> bool:
        self.messages.append(text)
        return True


class _FakeMarketData(MarketDataProvider):
    def __init__(self, quotes: Dict[str, TickerQuote]) -> None:
        super().__init__(
            exchange_id="binance",
            whitelist_symbols=frozenset(quotes.keys()),
        )
        self._quotes = dict(quotes)

    def fetch_ticker(self, symbol: str, allow_dynamic: bool = False) -> TickerQuote:
        return self._quotes[symbol]

    def fetch_tickers_for_symbols(
        self, symbols: Any, allow_dynamic_symbols: Any = None
    ) -> Dict[str, TickerQuote]:
        return {sym: self._quotes[sym] for sym in symbols if sym in self._quotes}

    def fetch_ohlcv(
        self, symbol: str, timeframe: str = "4h", limit: int = 100, allow_dynamic: bool = False
    ) -> List[Candle]:
        candles: List[Candle] = []
        base = self._quotes[symbol].last
        for i in range(60):
            px = base + Decimal(str(i * 0.1))
            candles.append(
                Candle(
                    timestamp_ms=1700000000000 + i * 14400000,
                    open=px,
                    high=px + Decimal("1"),
                    low=px - Decimal("1"),
                    close=px,
                    volume=Decimal("1000"),
                )
            )
        return candles


class _AlwaysBuyLLM(LLMProvider):
    provider_name = "gemini"
    model_name = "gemini-3.5-flash-lite"

    def __init__(self) -> None:
        self.calls: List[str] = []

    def generate_signal(
        self,
        system_prompt: str,
        user_payload: Dict[str, Any],
        model_override: Any = None,
        skip_models: Any = None,
    ) -> LLMResponse:
        symbol = user_payload["symbol"]
        self.calls.append(symbol)
        body = {
            "action": "BUY",
            "symbol": symbol,
            "timeframe": "4h",
            "confidence": 0.85,
            "stop_loss_pct": 0.03,
            "take_profit_pct": 0.07,
            "position_size_pct": 0.05,
            "reasoning": "Sinal de compra de teste.",
        }
        return LLMResponse(
            provider=self.provider_name,
            model_name=self.model_name,
            raw_text=json.dumps(body),
            latency_ms=15,
        )


def test_additive_schema_helper_upgrades_legacy_sqlite_idempotently(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE bot_config (id TEXT PRIMARY KEY, kill_switch BOOLEAN NOT NULL DEFAULT 0)")
    conn.execute("CREATE TABLE paper_positions (id TEXT PRIMARY KEY, symbol TEXT NOT NULL)")
    conn.commit()
    conn.close()

    engine = create_db_engine(f"sqlite:///{db_path}")
    try:
        # Calling twice must be strictly idempotent.
        ensure_additive_schema_columns(engine)
        ensure_additive_schema_columns(engine)
        bot_cols = {c["name"] for c in inspect(engine).get_columns("bot_config")}
        pos_cols = {c["name"] for c in inspect(engine).get_columns("paper_positions")}
        assert "pause_new_entries" in bot_cols
        assert "universe_source" in pos_cols
    finally:
        engine.dispose()


def test_pause_blocks_buy_in_4h_and_hybrid_but_keeps_sl_tp_monitor_active(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "pause.db", monkeypatch)
    notifier = _RecordingNotifier()
    llm = _AlwaysBuyLLM()
    market_data = _FakeMarketData(
        {
            "BTC/USDT": _quote("BTC/USDT", "50000", "50010", "50005"),
            "ETH/USDT": _quote("ETH/USDT", "3000", "3001", "3000.5"),
            "SOL/USDT": _quote("SOL/USDT", "150", "150.1", "150.05"),
        }
    )
    app = create_app(
        settings=_make_settings(db_url),
        market_data_provider=market_data,
        llm_provider=llm,
        telegram_notifier=notifier,
    )
    client = TestClient(app)
    headers = {"Authorization": "Bearer upgrade-test-token"}

    # Toggle pause ON via API -> Telegram alert sent.
    resp = client.post("/api/v1/controls/pause", json={"paused": True}, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["pause_new_entries"] is True
    assert any("Pausadas" in msg for msg in notifier.messages)

    # Seed an OPEN position on SOL/USDT to verify monitor SL/TP still closes it while paused.
    now = datetime.now(timezone.utc)
    with app.state.session_factory() as session:
        session.add(
            PaperPositionRow(
                symbol="SOL/USDT",
                status="OPEN",
                quantity=Decimal("1.0"),
                entry_price=Decimal("150.0"),
                cost_basis_quote=Decimal("150.0"),
                stop_loss_price=Decimal("140.0"),
                take_profit_price=Decimal("165.0"),
                opened_at=now - timedelta(hours=1),
            )
        )
        session.commit()

    # 1. Hybrid trigger suppresses BTC/USDT (no open position) without burning quota.
    detector = app.state.scheduler.hybrid_trigger
    t0 = now - timedelta(minutes=10)
    app.state.scheduler.run_monitor_cycle(
        tickers_override={"BTC/USDT": _quote("BTC/USDT", "50000", "50010", "50000")},
        now=t0,
    )
    app.state.scheduler.run_monitor_cycle(
        tickers_override={"BTC/USDT": _quote("BTC/USDT", "52500", "52510", "52500")},
        now=t0 + timedelta(minutes=2),
    )
    assert detector.get_daily_count(now=t0 + timedelta(minutes=2)) == 0

    # 2. Regular 4h cycle skips symbols without open positions (no BUY opened for BTC/ETH).
    cycle_res = app.state.scheduler.run_analysis_cycle(now=now)
    assert cycle_res.kill_switch_active is False
    skipped_syms = {item.symbol for item in cycle_res.items if item.status == "SKIPPED"}
    assert "BTC/USDT" in skipped_syms
    assert "ETH/USDT" in skipped_syms
    # Any BUY emitted for SOL/USDT (even though open) is blocked by submit_paper_signal.
    with app.state.session_factory() as session:
        open_positions = list(
            session.scalars(
                select(PaperPositionRow).where(PaperPositionRow.status == "OPEN")
            ).all()
        )
        assert [p.symbol for p in open_positions] == ["SOL/USDT"]

    # 3. Monitor 60s STILL executes STOP_LOSS on SOL/USDT while paused.
    mon_res = app.state.scheduler.run_monitor_cycle(
        tickers_override={"SOL/USDT": _quote("SOL/USDT", "139.0", "139.2", "139.1")},
        now=now + timedelta(minutes=1),
    )
    assert mon_res.mark_to_market is not None
    assert mon_res.mark_to_market.stop_loss_triggered == 1
    with app.state.session_factory() as session:
        assert (
            session.scalars(
                select(PaperPositionRow).where(PaperPositionRow.status == "OPEN")
            ).first()
            is None
        )


def test_manual_close_position_respects_sqlite_constraints_and_prevents_duplicates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "manual_close.db", monkeypatch)
    notifier = _RecordingNotifier()
    market_data = _FakeMarketData(
        {"BTC/USDT": _quote("BTC/USDT", "52000", "52010", "52005")}
    )
    app = create_app(
        settings=_make_settings(db_url),
        market_data_provider=market_data,
        telegram_notifier=notifier,
    )
    client = TestClient(app)
    headers = {"Authorization": "Bearer upgrade-test-token"}

    now = datetime.now(timezone.utc)
    with app.state.session_factory() as session:
        pos = PaperPositionRow(
            symbol="BTC/USDT",
            status="OPEN",
            quantity=Decimal("0.002"),
            entry_price=Decimal("50000"),
            cost_basis_quote=Decimal("100.10"),
            stop_loss_price=Decimal("48000"),
            take_profit_price=Decimal("55000"),
            universe_source="WHITELIST",
            opened_at=now - timedelta(hours=2),
        )
        session.add(pos)
        session.commit()
        pos_id = pos.id

    # Unknown position -> 404.
    assert client.post("/api/v1/positions/nonexistent/close", headers=headers).status_code == 404

    # First close -> 200, obeys CHECK constraint ('MANUAL'), sends Telegram alert.
    resp = client.post(f"/api/v1/positions/{pos_id}/close", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["position_id"] == pos_id
    assert body["status"] == "CLOSED"
    assert body["close_reason"] == "MANUAL"
    assert Decimal(body["realized_pnl_quote"]) > Decimal("0")
    assert any("Fecho Manual" in msg for msg in notifier.messages)

    with app.state.session_factory() as session:
        closed_pos = session.get(PaperPositionRow, pos_id)
        assert closed_pos is not None
        assert closed_pos.status == "CLOSED"
        assert closed_pos.close_reason == "MANUAL"
        order = session.get(OrderRow, body["order_id"])
        assert order is not None
        assert order.trigger_source == "MANUAL"
        assert order.exchange_response["manual_close"] is True

    # Duplicate close -> 409 Conflict.
    dup = client.post(f"/api/v1/positions/{pos_id}/close", headers=headers)
    assert dup.status_code == 409


def test_system_health_summary_auth_monitor_age_and_failover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "health_summary.db", monkeypatch)
    app = create_app(settings=_make_settings(db_url))
    client = TestClient(app)
    headers = {"Authorization": "Bearer upgrade-test-token"}

    assert client.get("/api/v1/system/health-summary").status_code == 401

    now = datetime.now(timezone.utc)
    # Record a monitor tick 30s ago and a fallback LLM success 10m ago.
    app.state.scheduler.run_monitor_cycle(
        tickers_override={},
        now=now - timedelta(seconds=30),
    )
    with app.state.session_factory() as session:
        cfg = ensure_bot_config(session, app.state.settings)
        cfg.pause_new_entries = True
        session.add(
            AgentRunRow(
                symbol="BTC/USDT",
                timeframe="4h",
                provider="gemini",
                model_name="gemini-4-hydrogen",
                status="SUCCESS",
                latency_ms=850,
                input_context_json={"symbol": "BTC/USDT"},
                created_at=now - timedelta(minutes=10),
            )
        )
        session.commit()

    resp = client.get("/api/v1/system/health-summary", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["trading_mode"] == "PAPER"
    assert body["pause_new_entries"] is True
    assert body["last_monitor_tick_at"] is not None
    assert body["last_monitor_age_seconds"] is not None
    assert body["last_monitor_age_seconds"] >= 25
    assert body["active_llm_provider"] == "gemini"
    assert body["active_llm_model"] == "gemini-4-hydrogen"
    assert body["has_recent_failover"] is True
    assert body["recent_failover"]["primary_model"] == "gemini-3.5-flash-lite"
    assert body["recent_failover"]["fallback_model"] == "gemini-4-hydrogen"


def test_portfolio_analytics_empty_and_populated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "analytics.db", monkeypatch)
    app = create_app(settings=_make_settings(db_url))
    client = TestClient(app)
    headers = {"Authorization": "Bearer upgrade-test-token"}

    # Empty state returns clean zeros and nulls (never invented values).
    empty = client.get("/api/v1/portfolio/analytics", headers=headers)
    assert empty.status_code == 200
    eb = empty.json()
    assert eb["total_closed_trades"] == 0
    assert eb["profit_factor"] is None
    assert eb["avg_slippage_bps"] is None
    assert eb["avg_slippage_pct"] is None
    assert eb["by_symbol"] == []
    assert [s["source"] for s in eb["by_source"]] == ["WHITELIST", "SCANNER"]

    now = datetime.now(timezone.utc)
    with app.state.session_factory() as session:
        # Recent winning WHITELIST trade (BTC/USDT, TAKE_PROFIT, +20 USDT)
        session.add(
            PaperPositionRow(
                symbol="BTC/USDT",
                status="CLOSED",
                quantity=Decimal("0.01"),
                entry_price=Decimal("50000"),
                cost_basis_quote=Decimal("500"),
                close_reason="TAKE_PROFIT",
                universe_source="WHITELIST",
                exit_price=Decimal("52000"),
                realized_pnl_quote=Decimal("20.00"),
                opened_at=now - timedelta(days=3),
                closed_at=now - timedelta(days=2),
            )
        )
        # Recent losing SCANNER trade inferred via legacy NULL universe_source (DOGE/USDT, STOP_LOSS, -10 USDT)
        session.add(
            PaperPositionRow(
                symbol="DOGE/USDT",
                status="CLOSED",
                quantity=Decimal("1000"),
                entry_price=Decimal("0.20"),
                cost_basis_quote=Decimal("200"),
                close_reason="STOP_LOSS",
                universe_source=None,
                exit_price=Decimal("0.19"),
                realized_pnl_quote=Decimal("-10.00"),
                opened_at=now - timedelta(days=5),
                closed_at=now - timedelta(days=4),
            )
        )
        # Older trade (>30d) excluded when ?days=30
        session.add(
            PaperPositionRow(
                symbol="ETH/USDT",
                status="CLOSED",
                quantity=Decimal("0.1"),
                entry_price=Decimal("3000"),
                cost_basis_quote=Decimal("300"),
                close_reason="MANUAL",
                universe_source="WHITELIST",
                exit_price=Decimal("3050"),
                realized_pnl_quote=Decimal("5.00"),
                opened_at=now - timedelta(days=45),
                closed_at=now - timedelta(days=40),
            )
        )
        # Filled order with explicit slippage (expected=100.00, fill=100.05 -> 5 bps)
        session.add(
            OrderRow(
                client_order_id="slip-ord-1",
                trigger_source="SIGNAL",
                trading_mode="PAPER",
                market_type="SPOT",
                exchange_id="binance",
                symbol="BTC/USDT",
                side="BUY",
                order_type="MARKET",
                status="FILLED",
                quantity=Decimal("1.0"),
                filled_quantity=Decimal("1.0"),
                average_fill_price=Decimal("100.05"),
                notional_quote=Decimal("100.05"),
                fee=Decimal("0.10"),
                fee_currency="USDT",
                exchange_response={"expected_price": "100.00"},
                filled_at=now - timedelta(days=2),
            )
        )
        session.commit()

    # 30d window
    res_30 = client.get("/api/v1/portfolio/analytics?days=30", headers=headers)
    assert res_30.status_code == 200
    b30 = res_30.json()
    assert b30["total_closed_trades"] == 2
    assert Decimal(b30["total_realized_pnl_quote"]) == Decimal("10.00000000")
    assert Decimal(b30["profit_factor"]) == Decimal("2.00")
    assert Decimal(b30["total_fees_quote"]) == Decimal("0.10000000")
    assert Decimal(b30["avg_slippage_bps"]) == Decimal("5.00")
    assert [x["symbol"] for x in b30["by_symbol"]] == ["BTC/USDT", "DOGE/USDT"]
    assert b30["by_symbol"][0]["source"] == "WHITELIST"
    assert b30["by_symbol"][1]["source"] == "SCANNER"
    by_src = {s["source"]: s for s in b30["by_source"]}
    assert by_src["WHITELIST"]["trade_count"] == 1
    assert by_src["SCANNER"]["trade_count"] == 1

    # Full history includes ETH/USDT MANUAL close
    res_all = client.get("/api/v1/portfolio/analytics", headers=headers)
    assert res_all.status_code == 200
    ba = res_all.json()
    assert ba["total_closed_trades"] == 3
    reasons = {r["reason"] for r in ba["by_exit_reason"]}
    assert reasons == {"TAKE_PROFIT", "STOP_LOSS", "MANUAL"}
