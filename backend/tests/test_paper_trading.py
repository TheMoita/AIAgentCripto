"""Offline tests for PaperBroker, Copilot workflow, SL/TP & drawdown triggers, and API endpoints."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.db.models import BotConfigRow, OrderRow, PaperPositionRow, PortfolioSnapshotRow, SignalRow
from app.db.session import create_db_engine, create_session_factory, ensure_bot_config
from app.execution.base import (
    DuplicateSignalOrderError,
    InsufficientBalanceError,
    InsufficientPositionError,
    OrderRequest,
)
from app.execution.paper_broker import PaperBroker
from app.market_data import MarketDataProvider, TickerQuote
from app.services.trading_service import approve_signal, reject_signal, submit_paper_signal
from app.models import TradeSignal
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[1]
AUTH_TOKEN = "phase2-test-token"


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
        "api_auth_token": AUTH_TOKEN,
    }
    params.update(overrides)
    return Settings(**params)


def test_paper_broker_buy_sell_exact_slippage_fee_and_snapshots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "broker_exact.db", monkeypatch)
    settings = _make_settings(db_url)
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)
    broker = PaperBroker(session_factory=SessionFactory, settings=settings)

    try:
        # BUY 100.00000000 USDT notional of BTC/USDT at ask=10000.00
        # fill_price = 10000 * 1.0005 = 10005.00000000
        # fee = 100 * 0.001 = 0.10000000
        # qty = 100 / 10005 = 0.00999500
        # remaining USDT = 1000 - 100.1 = 899.90000000
        buy_ticker = TickerQuote(
            symbol="BTC/USDT",
            bid=Decimal("9999"),
            ask=Decimal("10000"),
            last=Decimal("10000"),
        )
        buy_res = broker.submit_order(
            OrderRequest(
                symbol="BTC/USDT",
                side="BUY",
                notional_quote=Decimal("100"),
                stop_loss_price=Decimal("9500"),
                take_profit_price=Decimal("11000"),
            ),
            ticker=buy_ticker,
        )
        assert buy_res.fill_price == Decimal("10005.00000000")
        assert buy_res.fee == Decimal("0.10000000")
        assert buy_res.quantity == Decimal("0.00999500")

        bal_after_buy = broker.get_balances({"BTC/USDT": buy_ticker})
        assert bal_after_buy.available_quote_balance == Decimal("899.90000000")

        positions = broker.get_open_positions({"BTC/USDT": buy_ticker})
        assert len(positions) == 1
        assert positions[0].quantity == Decimal("0.00999500")

        # Insufficient balance rejected
        with pytest.raises(InsufficientBalanceError):
            broker.submit_order(
                OrderRequest(
                    symbol="BTC/USDT",
                    side="BUY",
                    notional_quote=Decimal("900"),
                ),
                ticker=buy_ticker,
            )

        # SELL full position at bid=11000.00
        # fill_price = 11000 * 0.9995 = 10994.50000000
        # gross = 0.00999500 * 10994.5 = 109.89002750
        # fee = 109.89002750 * 0.001 = 0.10989003
        # net = 109.89002750 - 0.10989003 = 109.78013747
        sell_ticker = TickerQuote(
            symbol="BTC/USDT",
            bid=Decimal("11000"),
            ask=Decimal("11001"),
            last=Decimal("11000"),
        )
        sell_res = broker.submit_order(
            OrderRequest(symbol="BTC/USDT", side="SELL"),
            ticker=sell_ticker,
        )
        assert sell_res.fill_price == Decimal("10994.50000000")
        assert sell_res.notional_quote == Decimal("109.89002750")
        assert sell_res.fee == Decimal("0.10989003")
        expected_net = Decimal("109.89002750") - Decimal("0.10989003")
        expected_pnl = expected_net - Decimal("100.10000000")
        assert sell_res.realized_pnl_quote == expected_pnl

        bal_after_sell = broker.get_balances()
        assert bal_after_sell.available_quote_balance == Decimal("899.90000000") + expected_net
        assert broker.get_open_positions() == []

        with pytest.raises(InsufficientPositionError):
            broker.submit_order(
                OrderRequest(symbol="BTC/USDT", side="SELL"),
                ticker=sell_ticker,
            )

        with SessionFactory() as session:
            snapshots = session.scalars(select(PortfolioSnapshotRow)).all()
            assert len(snapshots) == 2
            orders = session.scalars(select(OrderRow)).all()
            assert len(orders) == 2
            assert Decimal(orders[0].fee) == Decimal("0.10000000")
            assert Decimal(orders[1].fee) == Decimal("0.10989003")
    finally:
        engine.dispose()


def test_paper_broker_signal_id_idempotency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "idempotency.db", monkeypatch)
    settings = _make_settings(db_url)
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)
    broker = PaperBroker(session_factory=SessionFactory, settings=settings)

    try:
        with SessionFactory() as session:
            sig = SignalRow(
                symbol="BTC/USDT",
                action="BUY",
                confidence=Decimal("0.8"),
                rationale="Idempotency test.",
                raw_ai_payload={"symbol": "BTC/USDT", "action": "BUY"},
                status="APPROVED",
                risk_status="APPROVED",
            )
            session.add(sig)
            session.commit()
            signal_id = sig.id

        ticker = TickerQuote(
            symbol="BTC/USDT",
            bid=Decimal("50000"),
            ask=Decimal("50000"),
            last=Decimal("50000"),
        )
        broker.submit_order(
            OrderRequest(
                symbol="BTC/USDT",
                side="BUY",
                notional_quote=Decimal("50"),
                signal_id=signal_id,
            ),
            ticker=ticker,
        )

        with pytest.raises(DuplicateSignalOrderError):
            broker.submit_order(
                OrderRequest(
                    symbol="BTC/USDT",
                    side="BUY",
                    notional_quote=Decimal("50"),
                    signal_id=signal_id,
                ),
                ticker=ticker,
            )
    finally:
        engine.dispose()


def test_mark_to_market_triggers_sl_tp_and_drawdown_kill_switch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "mtm.db", monkeypatch)
    settings = _make_settings(db_url)
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)
    broker = PaperBroker(session_factory=SessionFactory, settings=settings)

    try:
        # Open BTC (SL=48000, TP=55000) and ETH (SL=2800, TP=3300)
        btc_entry = TickerQuote(
            symbol="BTC/USDT",
            bid=Decimal("50000"),
            ask=Decimal("50000"),
            last=Decimal("50000"),
        )
        eth_entry = TickerQuote(
            symbol="ETH/USDT",
            bid=Decimal("3000"),
            ask=Decimal("3000"),
            last=Decimal("3000"),
        )
        broker.submit_order(
            OrderRequest(
                symbol="BTC/USDT",
                side="BUY",
                notional_quote=Decimal("100"),
                stop_loss_price=Decimal("48000"),
                take_profit_price=Decimal("55000"),
            ),
            ticker=btc_entry,
        )
        broker.submit_order(
            OrderRequest(
                symbol="ETH/USDT",
                side="BUY",
                notional_quote=Decimal("100"),
                stop_loss_price=Decimal("2800"),
                take_profit_price=Decimal("3300"),
            ),
            ticker=eth_entry,
        )

        # BTC hits stop_loss (bid <= 48000), ETH hits take_profit (bid >= 3300)
        report = broker.evaluate_open_positions(
            {
                "BTC/USDT": TickerQuote(
                    symbol="BTC/USDT",
                    bid=Decimal("47900"),
                    ask=Decimal("47950"),
                    last=Decimal("47900"),
                ),
                "ETH/USDT": TickerQuote(
                    symbol="ETH/USDT",
                    bid=Decimal("3350"),
                    ask=Decimal("3360"),
                    last=Decimal("3350"),
                ),
            }
        )
        assert report.stop_loss_triggered == 1
        assert report.take_profit_triggered == 1
        assert len(report.closed_orders) == 2
        assert {o.trigger_source for o in report.closed_orders} == {
            "STOP_LOSS",
            "TAKE_PROFIT",
        }
        assert not report.kill_switch_triggered

        # Now open a large SOL position (100 USDT) and drop SOL price by 40%
        # -> portfolio drawdown ~4% >= 3% -> automatic kill_switch=True!
        sol_entry = TickerQuote(
            symbol="SOL/USDT",
            bid=Decimal("100"),
            ask=Decimal("100"),
            last=Decimal("100"),
        )
        broker.submit_order(
            OrderRequest(
                symbol="SOL/USDT",
                side="BUY",
                notional_quote=Decimal("100"),
                stop_loss_price=Decimal("50"),
                take_profit_price=Decimal("150"),
            ),
            ticker=sol_entry,
        )
        dd_report = broker.evaluate_open_positions(
            {
                "SOL/USDT": TickerQuote(
                    symbol="SOL/USDT",
                    bid=Decimal("60"),
                    ask=Decimal("61"),
                    last=Decimal("60"),
                )
            }
        )
        assert dd_report.kill_switch_triggered
        assert dd_report.balance.daily_drawdown_pct >= Decimal("0.03")

        with SessionFactory() as session:
            bot_cfg = ensure_bot_config(session, settings)
            assert bot_cfg.kill_switch is True
            assert "daily drawdown" in (bot_cfg.kill_switch_reason or "")
    finally:
        engine.dispose()


def test_signal_expiration_and_copilot_service_transitions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "copilot_ttl.db", monkeypatch)
    settings = _make_settings(db_url)
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)
    broker = PaperBroker(session_factory=SessionFactory, settings=settings)

    try:
        t0 = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        ticker = TickerQuote(
            symbol="BTC/USDT",
            bid=Decimal("50000"),
            ask=Decimal("50010"),
            last=Decimal("50005"),
        )
        signal = TradeSignal(
            symbol="BTC/USDT",
            action="BUY",
            timeframe="4h",
            stop_loss_pct=Decimal("0.03"),
            take_profit_pct=Decimal("0.07"),
            position_size_pct=Decimal("0.05"),
            confidence=Decimal("0.80"),
            rationale="4h breakout.",
        )

        with SessionFactory() as session:
            row, decision, execution, err = submit_paper_signal(
                session=session,
                settings=settings,
                broker=broker,
                signal=signal,
                ticker=ticker,
                auto_execute=False,
                now=t0,
            )
            session.commit()
            assert decision.approved
            assert execution is None
            assert err is None
            assert row.status == "PENDING_APPROVAL"
            expired_id = row.id

        # Attempt to approve after 31 minutes (> 30 min TTL) -> marks EXPIRED
        with SessionFactory() as session:
            with pytest.raises(Exception, match="expired"):
                approve_signal(
                    session=session,
                    settings=settings,
                    broker=broker,
                    signal_id=expired_id,
                    ticker=ticker,
                    now=t0 + timedelta(minutes=31),
                )

        with SessionFactory() as session:
            refreshed = session.get(SignalRow, expired_id)
            assert refreshed is not None
            assert refreshed.status == "EXPIRED"

        # Submit another signal and reject manually
        with SessionFactory() as session:
            row2, _, _, _ = submit_paper_signal(
                session=session,
                settings=settings,
                broker=broker,
                signal=signal,
                ticker=ticker,
                auto_execute=False,
                now=t0,
            )
            session.commit()
            rejected_id = row2.id

        with SessionFactory() as session:
            rejected = reject_signal(
                session=session,
                signal_id=rejected_id,
                reason="Too close to resistance.",
                now=t0 + timedelta(minutes=5),
            )
            session.commit()
            assert rejected.status == "REJECTED_BY_USER"
            assert rejected.rejection_reason == "Too close to resistance."
    finally:
        engine.dispose()


class _FakeCcxtForApi:
    def fetch_ohlcv(self, symbol: str, timeframe: str = "4h", limit: int = 100) -> list:
        return []

    def fetch_ticker(self, symbol: str) -> Dict[str, Any]:
        return {
            "symbol": symbol,
            "bid": 50000,
            "ask": 50000,
            "last": 50000,
            "timestamp": 1700000000000,
        }


def test_fastapi_phase2_endpoints_copilot_execute_orders_portfolio_and_kill_switch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "api_phase2.db", monkeypatch)
    settings = _make_settings(db_url)
    market_data = MarketDataProvider(
        exchange_id="binance",
        whitelist_symbols=settings.pair_whitelist,
        exchange_client=_FakeCcxtForApi(),
    )
    app = create_app(settings=settings, market_data_provider=market_data)
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {AUTH_TOKEN}"}

    # 1. Initial portfolio check (1000 USDT free)
    port_resp = client.get("/api/v1/portfolio", headers=headers)
    assert port_resp.status_code == 200
    assert Decimal(port_resp.json()["balance"]["available_quote_balance"]) == Decimal(
        "1000.00000000"
    )
    assert port_resp.json()["open_positions"] == []

    # 2. Submit valid BUY signal in COPILOT mode -> PENDING_APPROVAL
    buy_payload = {
        "signal": {
            "action": "BUY",
            "symbol": "BTC/USDT",
            "timeframe": "4h",
            "confidence": "0.80",
            "stop_loss_pct": "0.03",
            "take_profit_pct": "0.07",
            "position_size_pct": "0.05",
            "reasoning": "EMA20 > EMA50 with RSI confirmation.",
        },
        "ticker": {
            "symbol": "BTC/USDT",
            "bid": "50000",
            "ask": "50000",
            "last": "50000",
        },
        "auto_execute": False,
    }
    sub_resp = client.post(
        "/api/v1/paper/execute-signal", headers=headers, json=buy_payload
    )
    assert sub_resp.status_code == 200
    sub_body = sub_resp.json()
    assert sub_body["signal"]["status"] == "PENDING_APPROVAL"
    assert sub_body["execution"] is None
    signal_id = sub_body["signal"]["id"]

    # 3. GET /api/v1/signals returns paginated signal with reasoning
    sig_list = client.get("/api/v1/signals?limit=10&offset=0", headers=headers)
    assert sig_list.status_code == 200
    assert sig_list.json()["total"] == 1
    assert sig_list.json()["items"][0]["id"] == signal_id
    assert "EMA20" in sig_list.json()["items"][0]["reasoning"]

    # 4. Approve signal -> EXECUTED, creates 1 order & updates portfolio
    app_resp = client.post(
        f"/api/v1/signals/{signal_id}/approve",
        headers=headers,
        json={"ticker": buy_payload["ticker"]},
    )
    assert app_resp.status_code == 200
    app_body = app_resp.json()
    assert app_body["signal"]["status"] == "EXECUTED"
    assert app_body["execution"]["side"] == "BUY"
    assert Decimal(app_body["execution"]["notional_quote"]) == Decimal("50.00000000")
    assert Decimal(app_body["execution"]["fee"]) == Decimal("0.05000000")

    # Second approve on already EXECUTED signal -> 409 Conflict
    dup_resp = client.post(f"/api/v1/signals/{signal_id}/approve", headers=headers)
    assert dup_resp.status_code == 409

    # 5. GET /api/v1/orders returns the executed order
    orders_resp = client.get("/api/v1/orders?limit=10&offset=0", headers=headers)
    assert orders_resp.status_code == 200
    assert orders_resp.json()["total"] == 1
    assert orders_resp.json()["items"][0]["signal_id"] == signal_id

    # 6. GET /api/v1/portfolio reflects open position and latest snapshot
    port_after = client.get("/api/v1/portfolio", headers=headers)
    assert port_after.status_code == 200
    assert Decimal(
        port_after.json()["balance"]["available_quote_balance"]
    ) == Decimal("949.95000000")
    assert len(port_after.json()["open_positions"]) == 1
    assert port_after.json()["latest_snapshot"] is not None

    # 7. Toggle kill_switch ON -> subsequent BUY signal is BLOCKED_BY_RISK
    ks_on = client.post(
        "/api/v1/config/kill-switch",
        headers=headers,
        json={"enabled": True, "reason": "Manual pause"},
    )
    assert ks_on.status_code == 200
    assert ks_on.json()["kill_switch"] is True

    blocked_resp = client.post(
        "/api/v1/paper/execute-signal",
        headers=headers,
        json={
            "signal": {
                "action": "BUY",
                "symbol": "ETH/USDT",
                "timeframe": "4h",
                "confidence": "0.85",
                "stop_loss_pct": "0.03",
                "take_profit_pct": "0.07",
                "position_size_pct": "0.05",
                "reasoning": "Should be blocked by kill switch.",
            },
            "ticker": {
                "symbol": "ETH/USDT",
                "bid": "3000",
                "ask": "3000",
                "last": "3000",
            },
            "auto_execute": True,
        },
    )
    assert blocked_resp.status_code == 200
    assert blocked_resp.json()["signal"]["status"] == "BLOCKED_BY_RISK"
    assert "KILL_SWITCH_ACTIVE" in blocked_resp.json()["signal"]["risk_rejection_reasons"]

    # 8. Turn kill_switch OFF and test auto_execute=True SELL close of BTC/USDT
    ks_off = client.post(
        "/api/v1/config/kill-switch",
        headers=headers,
        json={"enabled": False, "reason": "Resume"},
    )
    assert ks_off.status_code == 200
    assert ks_off.json()["kill_switch"] is False

    sell_resp = client.post(
        "/api/v1/paper/execute-signal",
        headers=headers,
        json={
            "signal": {
                "action": "SELL",
                "symbol": "BTC/USDT",
                "timeframe": "4h",
                "confidence": "0.80",
                "reasoning": "Close BTC paper position.",
            },
            "ticker": {
                "symbol": "BTC/USDT",
                "bid": "51000",
                "ask": "51010",
                "last": "51000",
            },
            "auto_execute": True,
        },
    )
    assert sell_resp.status_code == 200
    assert sell_resp.json()["signal"]["status"] == "EXECUTED"
    assert sell_resp.json()["execution"]["side"] == "SELL"


class _DynamicPriceCcxt:
    def __init__(self, initial_price: float) -> None:
        self.price = initial_price
        self.fail = False
        self.batch_calls = 0

    def fetch_tickers(self, symbols=None):
        self.batch_calls += 1
        if self.fail:
            raise TimeoutError("Binance simulated timeout")
        target = symbols or ["BTC/USDT"]
        return {
            sym: {
                "bid": self.price,
                "ask": self.price,
                "last": self.price,
                "timestamp": 1700000000000,
            }
            for sym in target
        }

    def fetch_ticker(self, symbol):
        if self.fail:
            raise TimeoutError("Binance simulated timeout")
        return {
            "bid": self.price,
            "ask": self.price,
            "last": self.price,
            "timestamp": 1700000000000,
        }


def test_portfolio_live_prices_refresh_cache_and_graceful_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "portfolio_live_prices.db", monkeypatch)
    settings = _make_settings(db_url)
    exchange = _DynamicPriceCcxt(initial_price=50000.0)
    market_data = MarketDataProvider(
        exchange_id="binance",
        whitelist_symbols=settings.pair_whitelist,
        exchange_client=exchange,
    )
    app = create_app(settings=settings, market_data_provider=market_data)
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {AUTH_TOKEN}"}

    # Open BTC/USDT position (fill price = 50000 * 1.0005 = 50025.00; notional = 100 USDT)
    buy_resp = client.post(
        "/api/v1/paper/execute-signal",
        headers=headers,
        json={
            "signal": {
                "action": "BUY",
                "symbol": "BTC/USDT",
                "timeframe": "4h",
                "confidence": "0.85",
                "stop_loss_pct": "0.03",
                "take_profit_pct": "0.08",
                "position_size_pct": "0.10",
                "reasoning": "Test live mark-to-market.",
            },
            "ticker": {
                "symbol": "BTC/USDT",
                "bid": "50000",
                "ask": "50000",
                "last": "50000",
            },
            "auto_execute": True,
        },
    )
    assert buy_resp.status_code == 200
    assert buy_resp.json()["signal"]["status"] == "EXECUTED"

    # Market rises to 55000 -> force refresh reflects real market price & unrealized PnL
    exchange.price = 55000.0
    calls_before = exchange.batch_calls
    live_resp = client.get("/api/v1/portfolio?refresh_prices=true", headers=headers)
    assert live_resp.status_code == 200
    assert exchange.batch_calls == calls_before + 1

    body = live_resp.json()
    pos = body["open_positions"][0]
    assert Decimal(pos["current_price"]) == Decimal("55000")
    assert Decimal(pos["current_price"]) != Decimal(pos["entry_price"])
    assert Decimal(pos["market_value_quote"]) > Decimal(pos["cost_basis_quote"])
    assert Decimal(pos["unrealized_pnl_quote"]) > Decimal("0")
    assert Decimal(pos["unrealized_pnl_pct"]) > Decimal("0")
    assert Decimal(body["balance"]["unrealized_pnl_quote"]) == Decimal(
        pos["unrealized_pnl_quote"]
    )
    assert Decimal(body["balance"]["total_equity_quote"]) > Decimal("1000")

    # Within short TTL cache (8s), normal GET avoids extra Binance batch call
    cached_resp = client.get("/api/v1/portfolio", headers=headers)
    assert cached_resp.status_code == 200
    assert exchange.batch_calls == calls_before + 1
    assert Decimal(cached_resp.json()["open_positions"][0]["current_price"]) == Decimal(
        "55000"
    )

    # Market moves to 52500 -> refresh_prices=true bypasses cache and fetches fresh quote
    exchange.price = 52500.0
    refreshed_resp = client.get(
        "/api/v1/portfolio?refresh_prices=true", headers=headers
    )
    assert refreshed_resp.status_code == 200
    assert exchange.batch_calls == calls_before + 2
    assert Decimal(
        refreshed_resp.json()["open_positions"][0]["current_price"]
    ) == Decimal("52500")

    # Also update snapshot via monitor cycle at 53000 so snapshot holds latest price
    exchange.price = 53000.0
    mon_resp = client.post("/api/v1/monitor/run", headers=headers)
    assert mon_resp.status_code == 200

    # Binance outage / timeout -> HTTP 200 graceful fallback to last cached price (53000)
    exchange.fail = True
    fallback_resp = client.get(
        "/api/v1/portfolio?refresh_prices=true", headers=headers
    )
    assert fallback_resp.status_code == 200
    assert Decimal(
        fallback_resp.json()["open_positions"][0]["current_price"]
    ) == Decimal("53000")

    # Cold-cache restart + Binance outage -> falls back to latest DB snapshot price (53000)
    cold_exchange = _DynamicPriceCcxt(initial_price=50000.0)
    cold_exchange.fail = True
    cold_market = MarketDataProvider(
        exchange_id="binance",
        whitelist_symbols=settings.pair_whitelist,
        exchange_client=cold_exchange,
    )
    cold_app = create_app(settings=settings, market_data_provider=cold_market)
    cold_client = TestClient(cold_app)
    cold_resp = cold_client.get(
        "/api/v1/portfolio?refresh_prices=true", headers=headers
    )
    assert cold_resp.status_code == 200
    assert Decimal(
        cold_resp.json()["open_positions"][0]["current_price"]
    ) == Decimal("53000")


def test_pnl_calendar_endpoint_aggregation_timezone_and_empty_month(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "pnl_calendar.db", monkeypatch)
    settings = _make_settings(db_url)
    app = create_app(settings=settings)
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {AUTH_TOKEN}"}

    session_factory = app.state.session_factory
    with session_factory() as session:
        # 2026-12-05: 2 trades -> +15.00 and +4.31 => green day (+19.31)
        session.add(
            PaperPositionRow(
                symbol="BTC/USDT",
                status="CLOSED",
                quantity=Decimal("0.002"),
                entry_price=Decimal("50000"),
                cost_basis_quote=Decimal("100.00000000"),
                close_reason="TAKE_PROFIT",
                exit_price=Decimal("57500"),
                realized_pnl_quote=Decimal("15.00000000"),
                opened_at=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
                closed_at=datetime(2026, 12, 5, 11, 30, tzinfo=timezone.utc),
            )
        )
        session.add(
            PaperPositionRow(
                symbol="ETH/USDT",
                status="CLOSED",
                quantity=Decimal("0.05"),
                entry_price=Decimal("2000"),
                cost_basis_quote=Decimal("100.00000000"),
                close_reason="SIGNAL",
                exit_price=Decimal("2086.2"),
                realized_pnl_quote=Decimal("4.31000000"),
                opened_at=datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc),
                closed_at=datetime(2026, 12, 5, 16, 45, tzinfo=timezone.utc),
            )
        )
        # 2026-12-08: 1 losing trade -> -9.86 => red day
        session.add(
            PaperPositionRow(
                symbol="SOL/USDT",
                status="CLOSED",
                quantity=Decimal("1"),
                entry_price=Decimal("150"),
                cost_basis_quote=Decimal("150.00000000"),
                close_reason="STOP_LOSS",
                exit_price=Decimal("140.14"),
                realized_pnl_quote=Decimal("-9.86000000"),
                opened_at=datetime(2026, 12, 7, 14, 0, tzinfo=timezone.utc),
                closed_at=datetime(2026, 12, 8, 9, 15, tzinfo=timezone.utc),
            )
        )
        # Boundary trade: 2026-11-30 23:30 UTC -> Nov in UTC (offset=0), Dec 1 in UTC+1 (offset=60)!
        session.add(
            PaperPositionRow(
                symbol="BNB/USDT",
                status="CLOSED",
                quantity=Decimal("0.2"),
                entry_price=Decimal("500"),
                cost_basis_quote=Decimal("100.00000000"),
                close_reason="TAKE_PROFIT",
                exit_price=Decimal("530"),
                realized_pnl_quote=Decimal("6.00000000"),
                opened_at=datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc),
                closed_at=datetime(2026, 11, 30, 23, 30, tzinfo=timezone.utc),
            )
        )
        # OPEN position must NEVER be included
        session.add(
            PaperPositionRow(
                symbol="AVAX/USDT",
                status="OPEN",
                quantity=Decimal("3"),
                entry_price=Decimal("30"),
                cost_basis_quote=Decimal("90.00000000"),
                opened_at=datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc),
            )
        )
        session.commit()

    # Unauthorized request blocked
    assert client.get("/api/v1/portfolio/pnl-calendar").status_code == 401

    # UTC (tz_offset_minutes=0) for December 2026: only Dec 5 & Dec 8
    dec_utc = client.get(
        "/api/v1/portfolio/pnl-calendar?year=2026&month=12&tz_offset_minutes=0",
        headers=headers,
    )
    assert dec_utc.status_code == 200
    body = dec_utc.json()
    assert body["year"] == 2026
    assert body["month"] == 12
    assert Decimal(body["total_pnl_quote"]) == Decimal("9.45000000")
    assert body["total_trades"] == 3
    assert body["win_count"] == 2
    assert body["loss_count"] == 1
    assert Decimal(body["win_rate_pct"]) == Decimal("66.66666667")
    assert body["green_days"] == 1
    assert body["red_days"] == 1
    assert [d["date"] for d in body["days"]] == ["2026-12-05", "2026-12-08"]
    assert body["days"][0]["trade_count"] == 2
    assert Decimal(body["days"][0]["realized_pnl_quote"]) == Decimal("19.31000000")
    assert len(body["days"][0]["trades"]) == 2
    assert body["days"][0]["trades"][0]["exit_reason"] == "TAKE_PROFIT"
    assert body["days"][0]["trades"][0]["closed_at"].endswith("Z")

    # UTC+1 (tz_offset_minutes=60): 2026-11-30 23:30 UTC rolls into 2026-12-01!
    dec_plus1 = client.get(
        "/api/v1/portfolio/pnl-calendar?year=2026&month=12&tz_offset_minutes=60",
        headers=headers,
    )
    assert dec_plus1.status_code == 200
    b1 = dec_plus1.json()
    assert b1["total_trades"] == 4
    assert b1["green_days"] == 2
    assert [d["date"] for d in b1["days"]] == ["2026-12-01", "2026-12-05", "2026-12-08"]
    assert Decimal(b1["days"][0]["realized_pnl_quote"]) == Decimal("6.00000000")
    assert Decimal(b1["total_pnl_quote"]) == Decimal("15.45000000")

    # Empty month returns 200 with zeroes and empty days list
    empty_resp = client.get(
        "/api/v1/portfolio/pnl-calendar?year=2026&month=10&tz_offset_minutes=0",
        headers=headers,
    )
    assert empty_resp.status_code == 200
    eb = empty_resp.json()
    assert eb["total_trades"] == 0
    assert Decimal(eb["total_pnl_quote"]) == Decimal("0.00000000")
    assert Decimal(eb["win_rate_pct"]) == Decimal("0.00000000")
    assert eb["green_days"] == 0
    assert eb["red_days"] == 0
    assert eb["days"] == []
