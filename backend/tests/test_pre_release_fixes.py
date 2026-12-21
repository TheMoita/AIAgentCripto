"""Pre-release regression tests: tokenized equities filter, LLM latency budget, PnL Dia alignment, Order P&L."""

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.agent.providers import GeminiLLMProvider
from app.config import Settings
from app.db.models import OrderRow, PaperAccountRow, PaperPositionRow
from app.db.session import ensure_paper_account
from app.main import create_app
from app.market.scanner import is_eligible_spot_usdt_symbol
from app.market_data import MarketDataProvider, TickerQuote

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
        "api_auth_token": "pre-release-token",
        "llm_provider": "mock",
        "scheduler_enabled": False,
    }
    params.update(overrides)
    return Settings(**params)


def test_scanner_excludes_tokenized_equities_and_etfs_preserving_legit_crypto() -> None:
    # Must exclude tokenized equities / ETFs.
    for blocked in (
        "SOXLB/USDT",
        "NVDAB/USDT",
        "TSLAB/USDT",
        "AAPLB/USDT",
        "AMZNB/USDT",
        "MSFTB/USDT",
        "METAB/USDT",
        "GOOGLB/USDT",
        "COINB/USDT",
        "MSTRB/USDT",
        "QQQB/USDT",
        "SPYB/USDT",
        "TQQQB/USDT",
        "AMDB/USDT",
        "PLTRB/USDT",
        "NVDAX/USDT",
        "TSLAX/USDT",
    ):
        assert is_eligible_spot_usdt_symbol(blocked) is False, f"{blocked} should be blocked"

    # Must exclude symbols flagged as non-crypto by exchange metadata.
    assert (
        is_eligible_spot_usdt_symbol(
            "ACME/USDT",
            ticker_data={"info": {"tags": ["tokenized_stock"]}},
        )
        is False
    )
    assert (
        is_eligible_spot_usdt_symbol(
            "FOO/USDT",
            market_meta={"type": "spot", "info": {"category": "equity"}},
        )
        is False
    )

    # Must preserve legitimate crypto assets ending in 'B' (no blind suffix rule!).
    for allowed in ("BNB/USDT", "ARB/USDT", "SHIB/USDT", "BTC/USDT", "ETH/USDT", "SOL/USDT"):
        assert is_eligible_spot_usdt_symbol(allowed) is True, f"{allowed} should be allowed"


def test_gemini_model_budget_forces_fast_failover() -> None:
    calls = []
    slept = []
    clock_state = {"now": 0.0}

    def fake_clock() -> float:
        return clock_state["now"]

    def fake_sleep(seconds: float) -> None:
        slept.append(seconds)
        clock_state["now"] += seconds

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if "gemini-3.5-flash-lite" in request.url.path:
            # Simulate a slow transient 503 taking 38s on primary.
            clock_state["now"] += 38.0
            return httpx.Response(503, json={"error": {"message": "Overloaded"}})
        payload = {
            "candidates": [
                {
                    "finishReason": "STOP",
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "action": "HOLD",
                                        "symbol": "ETH/USDT",
                                        "timeframe": "4h",
                                        "confidence": 0.5,
                                        "stop_loss_pct": None,
                                        "take_profit_pct": None,
                                        "position_size_pct": None,
                                        "reasoning": "Aguardar confirmação.",
                                    }
                                )
                            }
                        ]
                    },
                }
            ]
        }
        return httpx.Response(200, json=payload)

    provider = GeminiLLMProvider(
        api_key="test-key",
        model_name="gemini-3.5-flash-lite",
        fallback_models=("gemini-4-hydrogen",),
        timeout_seconds=18.0,
        model_budget_seconds=40.0,
        max_retries=3,
        sleep_fn=fake_sleep,
        clock_fn=fake_clock,
        jitter_fn=lambda: 0.0,
        transport=httpx.MockTransport(handler),
    )

    resp = provider.generate_signal(
        "sys", {"symbol": "ETH/USDT", "timeframe": "4h"}
    )
    assert resp.model_name == "gemini-4-hydrogen"
    # Primary was attempted ONCE, skipped sleeping/retries because budget was nearly spent, and failed over!
    primary_calls = [c for c in calls if "gemini-3.5-flash-lite" in c]
    assert len(primary_calls) == 1
    assert slept == []
    assert "gemini-3.5-flash-lite" in resp.degraded_models


class _StaticMarketData(MarketDataProvider):
    def __init__(self, quotes: Dict[str, TickerQuote]) -> None:
        super().__init__(exchange_id="binance", whitelist_symbols=frozenset(quotes.keys()))
        self._quotes = quotes

    def fetch_tickers_for_symbols(
        self, symbols: Any, allow_dynamic_symbols: Any = None
    ) -> Dict[str, TickerQuote]:
        return {s: self._quotes[s] for s in symbols if s in self._quotes}


def test_pnl_dia_matches_calendar_and_orders_expose_realized_pnl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "align_pnl.db", monkeypatch)
    market_data = _StaticMarketData(
        {
            "ETH/USDT": TickerQuote(
                symbol="ETH/USDT",
                bid=Decimal("2950"),
                ask=Decimal("2951"),
                last=Decimal("2950"),
            )
        }
    )
    app = create_app(settings=_make_settings(db_url), market_data_provider=market_data)
    client = TestClient(app)
    headers = {"Authorization": "Bearer pre-release-token"}

    now = datetime.now(timezone.utc)
    with app.state.session_factory() as session:
        account: PaperAccountRow = ensure_paper_account(session, app.state.settings)
        account.available_quote_balance = Decimal("895.00000000")
        account.daily_start_equity_quote = Decimal("1000.00000000")

        buy_order = OrderRow(
            client_order_id="buy-btc-1",
            trigger_source="SIGNAL",
            trading_mode="PAPER",
            market_type="SPOT",
            exchange_id="binance",
            symbol="BTC/USDT",
            side="BUY",
            order_type="MARKET",
            status="FILLED",
            quantity=Decimal("0.002"),
            filled_quantity=Decimal("0.002"),
            average_fill_price=Decimal("50000"),
            notional_quote=Decimal("100.00"),
            fee=Decimal("0.10"),
            fee_currency="USDT",
            filled_at=now - timedelta(hours=3),
        )
        sell_order = OrderRow(
            client_order_id="sell-btc-1",
            trigger_source="STOP_LOSS",
            trading_mode="PAPER",
            market_type="SPOT",
            exchange_id="binance",
            symbol="BTC/USDT",
            side="SELL",
            order_type="MARKET",
            status="FILLED",
            quantity=Decimal("0.002"),
            filled_quantity=Decimal("0.002"),
            average_fill_price=Decimal("47800"),
            notional_quote=Decimal("95.60"),
            fee=Decimal("0.0956"),
            fee_currency="USDT",
            filled_at=now - timedelta(minutes=20),
        )
        session.add_all([buy_order, sell_order])
        session.flush()

        # Closed position today with net realized PnL = -4.53 USDT.
        session.add(
            PaperPositionRow(
                symbol="BTC/USDT",
                status="CLOSED",
                quantity=Decimal("0.002"),
                entry_price=Decimal("50000"),
                cost_basis_quote=Decimal("100.10"),
                opened_order_id=buy_order.id,
                closed_order_id=sell_order.id,
                close_reason="STOP_LOSS",
                exit_price=Decimal("47800"),
                realized_pnl_quote=Decimal("-4.53000000"),
                opened_at=now - timedelta(hours=3),
                closed_at=now - timedelta(minutes=20),
            )
        )
        # Open position with unrealized loss (must NOT distort realized PnL Dia,
        # while daily_drawdown_pct STILL reflects equity drawdown!).
        session.add(
            PaperPositionRow(
                symbol="ETH/USDT",
                status="OPEN",
                quantity=Decimal("0.03"),
                entry_price=Decimal("3000"),
                cost_basis_quote=Decimal("90.09"),
                stop_loss_price=Decimal("2850"),
                take_profit_price=Decimal("3300"),
                opened_at=now - timedelta(minutes=10),
            )
        )
        session.commit()

    # Portfolio and Calendar queried with the same tz_offset_minutes=0 must match EXACTLY.
    port_resp = client.get("/api/v1/portfolio?tz_offset_minutes=0", headers=headers)
    cal_resp = client.get(
        f"/api/v1/portfolio/pnl-calendar?year={now.year}&month={now.month}&tz_offset_minutes=0",
        headers=headers,
    )
    assert port_resp.status_code == 200
    assert cal_resp.status_code == 200

    balance = port_resp.json()["balance"]
    today_str = now.strftime("%Y-%m-%d")
    cal_day = next(d for d in cal_resp.json()["days"] if d["date"] == today_str)

    assert Decimal(balance["daily_pnl_quote"]) == Decimal(cal_day["realized_pnl_quote"])
    assert Decimal(balance["daily_realized_pnl_quote"]) == Decimal("-4.53000000")
    # Equity drawdown protection remains active (equity < daily_start_equity).
    assert Decimal(balance["daily_drawdown_pct"]) > Decimal("0")

    # Orders endpoint exposes realized_pnl_quote on SELL and null on BUY.
    orders_resp = client.get("/api/v1/orders", headers=headers)
    assert orders_resp.status_code == 200
    orders = orders_resp.json()["items"]
    sell_item = next(o for o in orders if o["side"] == "SELL")
    buy_item = next(o for o in orders if o["side"] == "BUY")
    assert Decimal(sell_item["realized_pnl_quote"]) == Decimal("-4.53000000")
    assert sell_item["realized_pnl_pct"] is not None
    assert buy_item["realized_pnl_quote"] is None
    assert buy_item["realized_pnl_pct"] is None
