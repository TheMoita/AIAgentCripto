"""Offline unit and integration tests for TelegramNotifier and Telegram alerts."""

import json
import logging
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.agent.providers import LLMProvider, LLMProviderError, LLMResponse
from app.config import Settings, load_settings
from app.main import create_app
from app.market_data import MarketDataProvider
from app.services.telegram_notifier import TelegramNotifier

BACKEND_DIR = Path(__file__).resolve().parents[1]
AUTH_TOKEN = "telegram-test-auth-token"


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
        "llm_provider": "mock",
        "llm_symbol_delay_seconds": 0.0,
        "scheduler_enabled": False,
    }
    params.update(overrides)
    return Settings(**params)


class _StubExchange:
    def __init__(self, prices: Dict[str, Decimal]) -> None:
        self._prices = prices

    def fetch_ticker(self, symbol: str) -> Dict[str, Any]:
        price = self._prices[symbol]
        return {"bid": float(price), "ask": float(price), "last": float(price)}

    def fetch_ohlcv(
        self, symbol: str, timeframe: str = "4h", limit: int = 100
    ) -> List[List[float]]:
        base = float(self._prices[symbol])
        return [
            [1700000000000 + i * 3600000, base, base * 1.01, base * 0.99, base, 1000.0]
            for i in range(limit)
        ]


class _AlwaysFailLLM(LLMProvider):
    provider_name = "mock"
    model_name = "failing-llm"

    def generate_signal(
        self, system_prompt: str, user_context: Dict[str, Any]
    ) -> LLMResponse:
        raise LLMProviderError(
            "All LLM fallback models failed (503).",
            model_name=self.model_name,
        )


def test_telegram_config_defaults_and_env_loading() -> None:
    defaults = load_settings(env={})
    assert defaults.telegram_enabled is False
    assert defaults.telegram_bot_token == ""
    assert defaults.telegram_chat_id == ""

    loaded = load_settings(
        env={
            "TELEGRAM_ENABLED": "true",
            "TELEGRAM_BOT_TOKEN": " 12345:ABC-token ",
            "TELEGRAM_CHAT_ID": " 99887766 ",
        }
    )
    assert loaded.telegram_enabled is True
    assert loaded.telegram_bot_token == "12345:ABC-token"
    assert loaded.telegram_chat_id == "99887766"


def test_telegram_notifier_disabled_or_incomplete_is_silent_noop() -> None:
    calls: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler))

    disabled = TelegramNotifier(
        enabled=False,
        bot_token="12345:SECRET",
        chat_id="999",
        http_client=client,
    )
    assert disabled.send("hello") is False
    assert disabled.notify_startup("PAPER", "COPILOT") is False
    assert len(calls) == 0

    missing_chat = TelegramNotifier(
        enabled=True,
        bot_token="12345:SECRET",
        chat_id="",
        http_client=client,
    )
    assert missing_chat.send("hello") is False
    assert len(calls) == 0


def test_telegram_notifier_formats_and_escapes_html_cleanly() -> None:
    recorded: List[Dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        recorded.append(
            {
                "method": request.method,
                "url": str(request.url),
                "body": json.loads(request.content.decode("utf-8")),
            }
        )
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    notifier = TelegramNotifier(
        enabled=True,
        bot_token="12345:SECRET-TOKEN",
        chat_id="-100123456",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    assert notifier.notify_open(
        symbol="BTC/USDT",
        entry_price=Decimal("50025.00000000"),
        usdt_amount=Decimal("50.00"),
        stop_loss=Decimal("48500.00000000"),
        take_profit=Decimal("53500.00000000"),
        trading_mode="PAPER",
        reason="EMA20 > EMA50 & <script>alert(1)</script>",
    )
    assert notifier.notify_close(
        symbol="ETH/USDT",
        trigger="STOP_LOSS",
        exit_price=Decimal("2898.55000000"),
        pnl_usdt=Decimal("-3.1200"),
        pnl_pct=Decimal("-6.2400"),
        trading_mode="PAPER",
    )
    assert notifier.notify_error(
        context="Ciclo <AI>",
        detail="HTTP 503 <error> & retry failed",
    )

    assert len(recorded) == 3
    for call in recorded:
        assert call["method"] == "POST"
        assert (
            call["url"]
            == "https://api.telegram.org/bot12345:SECRET-TOKEN/sendMessage"
        )
        body = call["body"]
        assert body["chat_id"] == "-100123456"
        assert body["parse_mode"] == "HTML"
        assert body["disable_web_page_preview"] is True

    open_text = recorded[0]["body"]["text"]
    assert "BUY BTC/USDT" in open_text
    assert "50.00 USDT" in open_text
    assert "EMA20 &gt; EMA50 &amp; &lt;script&gt;alert(1)&lt;/script&gt;" in open_text
    assert "<script>" not in open_text

    close_text = recorded[1]["body"]["text"]
    assert "FECHO ETH/USDT" in close_text
    assert "STOP_LOSS" in close_text
    assert "-3.12 USDT" in close_text
    assert "-6.24%" in close_text

    error_text = recorded[2]["body"]["text"]
    assert "Ciclo &lt;AI&gt;" in error_text
    assert "HTTP 503 &lt;error&gt; &amp; retry failed" in error_text


def test_telegram_notifier_absorbs_http_errors_and_timeouts_without_leaking_token(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_token = "99999:SUPER-SECRET-BOT-TOKEN"

    def error_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            text=f"Internal error for {request.url}",
        )

    notifier_500 = TelegramNotifier(
        enabled=True,
        bot_token=secret_token,
        chat_id="111",
        http_client=httpx.Client(transport=httpx.MockTransport(error_handler)),
    )

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(f"Timed out calling {request.url}", request=request)

    notifier_timeout = TelegramNotifier(
        enabled=True,
        bot_token=secret_token,
        chat_id="111",
        http_client=httpx.Client(transport=httpx.MockTransport(timeout_handler)),
    )

    def api_rejected_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": False, "description": "Bad Request"})

    notifier_rejected = TelegramNotifier(
        enabled=True,
        bot_token=secret_token,
        chat_id="111",
        http_client=httpx.Client(transport=httpx.MockTransport(api_rejected_handler)),
    )

    with caplog.at_level(logging.WARNING):
        assert notifier_500.send("msg 1") is False
        assert notifier_timeout.send("msg 2") is False
        assert notifier_rejected.send("msg 3") is False

    assert secret_token not in caplog.text
    assert "[REDACTED]" in caplog.text


def test_telegram_integration_open_close_startup_error_and_no_hold_spam(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "telegram_integration.db", monkeypatch)
    sent_messages: List[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        sent_messages.append(body["text"])
        return httpx.Response(200, json={"ok": True})

    notifier = TelegramNotifier(
        enabled=True,
        bot_token="12345:TEST-TOKEN",
        chat_id="4242",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    settings = _make_settings(
        db_url,
        telegram_enabled=True,
        telegram_bot_token="12345:TEST-TOKEN",
        telegram_chat_id="4242",
    )
    market_data = MarketDataProvider(
        exchange_id="binance",
        whitelist_symbols=settings.pair_whitelist,
        exchange_client=_StubExchange(
            {
                "BTC/USDT": Decimal("50000"),
                "ETH/USDT": Decimal("3000"),
                "SOL/USDT": Decimal("100"),
            }
        ),
    )

    app = create_app(
        settings=settings,
        market_data_provider=market_data,
        telegram_notifier=notifier,
    )
    headers = {"Authorization": f"Bearer {AUTH_TOKEN}"}

    with TestClient(app) as client:
        # 1. Startup notification sent on lifespan start
        assert len(sent_messages) == 1
        assert "CAIA Online" in sent_messages[0]
        assert "PAPER" in sent_messages[0]

        # 2. HOLD signal never triggers Telegram alert
        hold_resp = client.post(
            "/api/v1/paper/execute-signal",
            headers=headers,
            json={
                "signal": {
                    "action": "HOLD",
                    "symbol": "BTC/USDT",
                    "timeframe": "4h",
                    "confidence": "0.70",
                    "reasoning": "Consolidation phase.",
                }
            },
        )
        assert hold_resp.status_code == 200
        assert len(sent_messages) == 1

        # 3. BUY signal in COPILOT goes to PENDING_APPROVAL (no alert yet), then approve -> notify_open
        buy_resp = client.post(
            "/api/v1/paper/execute-signal",
            headers=headers,
            json={
                "signal": {
                    "action": "BUY",
                    "symbol": "BTC/USDT",
                    "timeframe": "4h",
                    "confidence": "0.80",
                    "stop_loss_pct": "0.03",
                    "take_profit_pct": "0.07",
                    "position_size_pct": "0.05",
                    "reasoning": "Breakout EMA20 > EMA50.",
                }
            },
        )
        assert buy_resp.status_code == 200
        signal_id = buy_resp.json()["signal"]["id"]
        assert len(sent_messages) == 1

        approve_resp = client.post(
            f"/api/v1/signals/{signal_id}/approve",
            headers=headers,
        )
        assert approve_resp.status_code == 200
        assert len(sent_messages) == 2
        assert "BUY BTC/USDT" in sent_messages[1]
        assert "Breakout EMA20 &gt; EMA50." in sent_messages[1]

        # 4. Normal monitor tick with no SL/TP hit triggers 0 alerts
        tick_resp = client.post("/api/v1/monitor/run", headers=headers)
        assert tick_resp.status_code == 200
        assert len(sent_messages) == 2

        # 5. Monitor tick hitting STOP_LOSS triggers notify_close
        sl_resp = client.post(
            "/api/v1/monitor/run",
            headers=headers,
            json={
                "tickers": {
                    "BTC/USDT": {
                        "symbol": "BTC/USDT",
                        "bid": "48000",
                        "ask": "48000",
                        "last": "48000",
                    }
                }
            },
        )
        assert sl_resp.status_code == 200
        assert sl_resp.json()["mark_to_market"]["stop_loss_triggered"] == 1
        assert len(sent_messages) == 3
        assert "FECHO BTC/USDT" in sent_messages[2]
        assert "STOP_LOSS" in sent_messages[2]

    # 6. Complete analysis cycle failure triggers notify_error once
    fail_app = create_app(
        settings=settings,
        market_data_provider=market_data,
        llm_provider=_AlwaysFailLLM(),
        telegram_notifier=notifier,
    )
    before_cycle = len(sent_messages)
    cycle_result = fail_app.state.scheduler.run_analysis_cycle()
    assert len(cycle_result.items) == 3
    assert len(sent_messages) == before_cycle + 1
    assert "Ciclo de Análise AI" in sent_messages[-1]


def test_telegram_test_endpoint_requires_auth_and_reports_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "telegram_endpoint.db", monkeypatch)
    headers = {"Authorization": f"Bearer {AUTH_TOKEN}"}

    # Unconfigured / disabled returns {enabled: false, sent: false} and requires auth
    disabled_app = create_app(settings=_make_settings(db_url))
    disabled_client = TestClient(disabled_app)
    unauth = disabled_client.post("/api/v1/notifications/telegram/test")
    assert unauth.status_code == 401

    disabled_res = disabled_client.post(
        "/api/v1/notifications/telegram/test", headers=headers
    )
    assert disabled_res.status_code == 200
    assert disabled_res.json()["enabled"] is False
    assert disabled_res.json()["sent"] is False

    # Configured & succeeding returns {enabled: true, sent: true}
    sent_bodies: List[str] = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        sent_bodies.append(json.loads(request.content.decode("utf-8"))["text"])
        return httpx.Response(200, json={"ok": True})

    ok_notifier = TelegramNotifier(
        enabled=True,
        bot_token="12345:TEST-TOKEN",
        chat_id="4242",
        http_client=httpx.Client(transport=httpx.MockTransport(ok_handler)),
    )
    ok_app = create_app(
        settings=_make_settings(
            db_url,
            telegram_enabled=True,
            telegram_bot_token="12345:TEST-TOKEN",
            telegram_chat_id="4242",
        ),
        telegram_notifier=ok_notifier,
    )
    ok_client = TestClient(ok_app)
    ok_res = ok_client.post("/api/v1/notifications/telegram/test", headers=headers)
    assert ok_res.status_code == 200
    assert ok_res.json() == {
        "enabled": True,
        "sent": True,
        "detail": "Test message sent successfully.",
    }
    assert any("PAPER" in text for text in sent_bodies)

    # Configured & failing returns {enabled: true, sent: false} gracefully (no 500)
    def fail_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="Bad Gateway")

    fail_notifier = TelegramNotifier(
        enabled=True,
        bot_token="12345:TEST-TOKEN",
        chat_id="4242",
        http_client=httpx.Client(transport=httpx.MockTransport(fail_handler)),
    )
    fail_app = create_app(
        settings=_make_settings(
            db_url,
            telegram_enabled=True,
            telegram_bot_token="12345:TEST-TOKEN",
            telegram_chat_id="4242",
        ),
        telegram_notifier=fail_notifier,
    )
    fail_client = TestClient(fail_app)
    fail_res = fail_client.post("/api/v1/notifications/telegram/test", headers=headers)
    assert fail_res.status_code == 200
    assert fail_res.json()["enabled"] is True
    assert fail_res.json()["sent"] is False
