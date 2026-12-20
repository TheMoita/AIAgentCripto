"""Offline unit and integration tests for LLM retry, exponential backoff + jitter, failover, pacing, and Telegram alerts."""

import json
import logging
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

import httpx
import pytest
from alembic import command
from alembic.config import Config

from app.agent.context import ExternalContextProvider, SafeContextCollector
from app.agent.providers import (
    AGENT_SIGNAL_GEMINI_RESPONSE_SCHEMA,
    GeminiLLMProvider,
    SYSTEM_PROMPT,
    _build_http_timeout,
    build_llm_provider,
)
from app.agent.runner import TradingAgentRunner
from app.agent.schemas import parse_agent_output_json
from app.config import Settings, load_settings
from app.db.models import AgentRunRow, SignalRow
from app.db.session import create_db_engine, create_session_factory, ensure_bot_config
from app.execution.paper_broker import PaperBroker
from app.market.scanner import DynamicMarketScanner, is_eligible_spot_usdt_symbol
from app.market_data import MarketDataProvider, TickerQuote
from app.models import TradeSignal
from app.scheduler import TradingScheduler, compute_next_analysis_wait_seconds
from app.services.telegram_notifier import TelegramNotifier
from app.services.trading_service import (
    SignalPersistenceValidationError,
    submit_paper_signal,
)
from pydantic import ValidationError
from sqlalchemy import select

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
        "api_auth_token": "resilience-test-token",
        "llm_provider": "gemini",
        "llm_model": "gemini-2.5-pro",
        "llm_fallback_models": ("gemini-2.5-flash",),
        "llm_api_key": "secret-gemini-key",
        "llm_symbol_delay_seconds": 2.5,
        "scheduler_enabled": False,
        "telegram_enabled": True,
        "telegram_bot_token": "12345:TG-SECRET",
        "telegram_chat_id": "999",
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


class _NullContextProvider(ExternalContextProvider):
    def fetch_raw_news(self, symbol: str) -> List[str]:
        return []


def _ok_gemini_json(request: httpx.Request, symbol: str) -> httpx.Response:
    payload = json.dumps(
        {
            "action": "HOLD",
            "symbol": symbol,
            "timeframe": "4h",
            "confidence": 0.55,
            "stop_loss_pct": None,
            "take_profit_pct": None,
            "position_size_pct": None,
            "reasoning": "Consolidação sem sinal claro entre EMA20 e EMA50.",
        }
    )
    return httpx.Response(
        200,
        request=request,
        json={"candidates": [{"content": {"parts": [{"text": payload}]}}]},
    )


def test_resilience_settings_defaults_and_env_parsing() -> None:
    defaults = load_settings(env={})
    assert defaults.llm_max_retries == 3
    assert defaults.llm_retry_jitter_max_seconds == 1.5
    assert defaults.llm_retry_max_delay_seconds == 30.0
    assert defaults.analysis_start_offset_seconds == 90

    custom = load_settings(
        env={
            "LLM_PROVIDER": "gemini",
            "LLM_MODEL": "gemini-2.5-pro",
            "LLM_FALLBACK_MODELS": "gemini-2.5-flash",
            "LLM_API_KEY": "secret",
            "LLM_MAX_RETRIES": "4",
            "LLM_RETRY_JITTER_MAX_SECONDS": "1.0",
            "LLM_RETRY_MAX_DELAY_SECONDS": "25",
            "ANALYSIS_START_OFFSET_SECONDS": "120",
        }
    )
    assert custom.llm_max_retries == 4
    assert custom.llm_retry_jitter_max_seconds == 1.0
    assert custom.llm_retry_max_delay_seconds == 25.0
    assert custom.analysis_start_offset_seconds == 120
    built = build_llm_provider(custom)
    assert isinstance(built, GeminiLLMProvider)
    assert len(built._retry_delays) == 4


def test_gemini_recovers_after_503_503_200_with_backoff_jitter_and_no_telegram_alert(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "recover_503.db", monkeypatch)
    settings = _make_settings(db_url)
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)
    broker = PaperBroker(session_factory=SessionFactory, settings=settings)
    market_data = MarketDataProvider(
        exchange_id="binance",
        whitelist_symbols=settings.pair_whitelist,
        exchange_client=_StubExchange({"BTC/USDT": Decimal("50000")}),
    )

    attempts = 0
    sleeps: List[float] = []
    telegram_messages: List[str] = []

    def tg_handler(request: httpx.Request) -> httpx.Response:
        telegram_messages.append(json.loads(request.content.decode("utf-8"))["text"])
        return httpx.Response(200, json={"ok": True})

    notifier = TelegramNotifier(
        enabled=True,
        bot_token="12345:TG-SECRET",
        chat_id="999",
        http_client=httpx.Client(transport=httpx.MockTransport(tg_handler)),
    )

    def gemini_handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts <= 2:
            return httpx.Response(503, request=request, text="Model overloaded")
        return _ok_gemini_json(request, "BTC/USDT")

    provider = GeminiLLMProvider(
        api_key="secret-gemini-key",
        model_name="gemini-2.5-pro",
        fallback_models=("gemini-2.5-flash",),
        max_retries=3,
        retry_jitter_max_seconds=1.5,
        sleep_fn=sleeps.append,
        jitter_fn=lambda: 0.5,  # adds +0.75s jitter to (2.0, 5.0, 12.0)
        transport=httpx.MockTransport(gemini_handler),
    )
    runner = TradingAgentRunner(
        settings=settings,
        broker=broker,
        llm_provider=provider,
        context_collector=SafeContextCollector(provider=_NullContextProvider()),
        sleep_fn=lambda _: None,
    )
    scheduler = TradingScheduler(
        settings=settings,
        session_factory=SessionFactory,
        broker=broker,
        market_data=market_data,
        agent_runner=runner,
        notifier=notifier,
    )

    recorded_warnings: List[str] = []

    class _WarnHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            if record.levelno >= logging.WARNING:
                recorded_warnings.append(record.getMessage())

    uv_logger = logging.getLogger("uvicorn.error")
    warn_handler = _WarnHandler()
    uv_logger.addHandler(warn_handler)
    try:
        result = scheduler.run_analysis_cycle(symbol="BTC/USDT")

        assert attempts == 3
        assert sleeps == [2.75, 5.75]
        assert len(result.items) == 1
        assert result.items[0].status == "SUCCESS"
        assert result.items[0].model_name == "gemini-2.5-pro"
        assert telegram_messages == []

        assert len(recorded_warnings) == 2
        assert "symbol=BTC/USDT" in recorded_warnings[0]
        assert "model=gemini-2.5-pro" in recorded_warnings[0]
        assert "status=HTTP 503" in recorded_warnings[0]
        assert "retry_in=2.75s" in recorded_warnings[0]
    finally:
        uv_logger.removeHandler(warn_handler)
        engine.dispose()


def test_gemini_respects_retry_after_and_retries_500_502_504_and_connect_error() -> None:
    calls = 0
    sleeps: List[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(
                503, request=request, headers={"Retry-After": "9"}, text="Busy"
            )
        if calls == 2:
            return httpx.Response(
                429, request=request, headers={"Retry-After": "120"}, text="Rate limited"
            )
        if calls == 3:
            raise httpx.ConnectError("Temporary DNS glitch", request=request)
        if calls == 4:
            return httpx.Response(502, request=request, text="Bad Gateway")
        return _ok_gemini_json(request, "BTC/USDT")

    provider = GeminiLLMProvider(
        api_key="secret",
        model_name="gemini-2.5-flash",
        max_retries=4,
        retry_jitter_max_seconds=0.0,
        retry_max_delay_seconds=30.0,
        sleep_fn=sleeps.append,
        jitter_fn=lambda: 0.0,
        transport=httpx.MockTransport(handler),
    )

    resp = provider.generate_signal(SYSTEM_PROMPT, {"symbol": "BTC/USDT", "timeframe": "4h"})
    assert resp.model_name == "gemini-2.5-flash"
    assert calls == 5
    # 1st respected Retry-After=9, 2nd capped Retry-After=120 -> 30.0, 3rd default 12.0, 4th default 24.0
    assert sleeps == [9.0, 30.0, 12.0, 24.0]


def test_persistent_503_fails_over_to_fallback_without_telegram_alert(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "failover_503.db", monkeypatch)
    settings = _make_settings(db_url)
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)
    broker = PaperBroker(session_factory=SessionFactory, settings=settings)
    market_data = MarketDataProvider(
        exchange_id="binance",
        whitelist_symbols=settings.pair_whitelist,
        exchange_client=_StubExchange({"ETH/USDT": Decimal("3000")}),
    )

    pro_attempts = 0
    flash_attempts = 0
    sleeps: List[float] = []
    telegram_messages: List[str] = []

    notifier = TelegramNotifier(
        enabled=True,
        bot_token="12345:TG-SECRET",
        chat_id="999",
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: (
                    telegram_messages.append(json.loads(req.content.decode("utf-8"))["text"])
                    or httpx.Response(200, json={"ok": True})
                )
            )
        ),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal pro_attempts, flash_attempts
        if "gemini-2.5-pro" in request.url.path:
            pro_attempts += 1
            return httpx.Response(503, request=request, text="Persistent 503")
        flash_attempts += 1
        return _ok_gemini_json(request, "ETH/USDT")

    provider = GeminiLLMProvider(
        api_key="secret",
        model_name="gemini-2.5-pro",
        fallback_models=("gemini-2.5-flash",),
        max_retries=3,
        retry_jitter_max_seconds=0.0,
        sleep_fn=sleeps.append,
        jitter_fn=lambda: 0.0,
        transport=httpx.MockTransport(handler),
    )
    runner = TradingAgentRunner(
        settings=settings,
        broker=broker,
        llm_provider=provider,
        context_collector=SafeContextCollector(provider=_NullContextProvider()),
        sleep_fn=lambda _: None,
    )
    scheduler = TradingScheduler(
        settings=settings,
        session_factory=SessionFactory,
        broker=broker,
        market_data=market_data,
        agent_runner=runner,
        notifier=notifier,
    )

    try:
        res = scheduler.run_analysis_cycle(symbol="ETH/USDT")
        assert pro_attempts == 4  # 1 initial + 3 retries
        assert sleeps == [2.0, 5.0, 12.0]
        assert flash_attempts == 1
        assert len(res.items) == 1
        assert res.items[0].status == "SUCCESS"
        assert res.items[0].model_name == "gemini-2.5-flash"
        assert telegram_messages == []
    finally:
        engine.dispose()


def test_cycle_continues_for_remaining_symbols_and_alerts_telegram_on_definitive_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "partial_failure.db", monkeypatch)
    settings = _make_settings(
        db_url,
        pair_whitelist=frozenset({"BTC/USDT", "ETH/USDT", "SOL/USDT"}),
        llm_symbol_delay_seconds=2.5,
    )
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)
    broker = PaperBroker(session_factory=SessionFactory, settings=settings)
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

    telegram_messages: List[str] = []
    pacing_sleeps: List[float] = []

    notifier = TelegramNotifier(
        enabled=True,
        bot_token="12345:TG-SECRET",
        chat_id="999",
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: (
                    telegram_messages.append(json.loads(req.content.decode("utf-8"))["text"])
                    or httpx.Response(200, json={"ok": True})
                )
            )
        ),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        user_ctx = json.loads(body["contents"][0]["parts"][0]["text"])
        sym = user_ctx["symbol"]
        if sym == "BTC/USDT":
            return httpx.Response(503, request=request, text="Overloaded for BTC")
        if sym == "ETH/USDT" and "gemini-2.5-pro" in request.url.path:
            return httpx.Response(503, request=request, text="Pro degraded")
        return _ok_gemini_json(request, sym)

    provider = GeminiLLMProvider(
        api_key="secret",
        model_name="gemini-2.5-pro",
        fallback_models=("gemini-2.5-flash",),
        max_retries=2,
        retry_jitter_max_seconds=0.0,
        sleep_fn=lambda _: None,
        jitter_fn=lambda: 0.0,
        transport=httpx.MockTransport(handler),
    )
    runner = TradingAgentRunner(
        settings=settings,
        broker=broker,
        llm_provider=provider,
        context_collector=SafeContextCollector(provider=_NullContextProvider()),
        sleep_fn=pacing_sleeps.append,
    )
    scheduler = TradingScheduler(
        settings=settings,
        session_factory=SessionFactory,
        broker=broker,
        market_data=market_data,
        agent_runner=runner,
        notifier=notifier,
    )

    try:
        res = scheduler.run_analysis_cycle()
        by_symbol = {item.symbol: item for item in res.items}

        # BTC/USDT exhausted primary + fallback (503); ETH/USDT and SOL/USDT still succeeded via fallback!
        assert by_symbol["BTC/USDT"].status == "PROVIDER_ERROR"
        assert by_symbol["BTC/USDT"].model_name == "gemini-2.5-flash"
        assert by_symbol["ETH/USDT"].status == "SUCCESS"
        assert by_symbol["SOL/USDT"].status == "SUCCESS"
        assert pacing_sleeps == [2.5, 2.5]

        # Single consolidated Telegram error alert mentioning failed symbol, model, and HTTP 503
        assert len(telegram_messages) == 1
        alert = telegram_messages[0]
        assert "Falha LLM (1/3 ativos)" in alert
        assert "BTC/USDT" in alert
        assert "gemini-2.5-flash" in alert
        assert "HTTP 503" in alert
        assert "ETH/USDT" not in alert
    finally:
        engine.dispose()


def test_analysis_schedule_staggers_past_4h_candle_boundary() -> None:
    # At 07:59:30 UTC, next 4h boundary is 08:00:00 (30s away) -> staggered +90s => 120s
    now_before = datetime(2026, 12, 17, 7, 59, 30, tzinfo=timezone.utc)
    assert (
        compute_next_analysis_wait_seconds(
            now_before, interval_seconds=14400, offset_seconds=90, jitter_seconds=12.0
        )
        == 132.0
    )

    # At 08:00:00 UTC exact boundary, next scheduled run targets 12:01:30 UTC
    at_boundary = datetime(2026, 12, 17, 8, 0, 0, tzinfo=timezone.utc)
    assert (
        compute_next_analysis_wait_seconds(
            at_boundary, interval_seconds=14400, offset_seconds=90, jitter_seconds=0.0
        )
        == 14490.0
    )


def test_truncated_json_max_tokens_retries_and_recovers_as_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "truncated_retry.db", monkeypatch)
    settings = _make_settings(
        db_url,
        llm_model="gemini-4-hydrogen",
        llm_fallback_models=("gemini-3.5-flash-lite",),
        llm_max_output_tokens=1024,  # even with 1024 in old .env, Gemini 4 clamps to >= 2048
    )
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)
    broker = PaperBroker(session_factory=SessionFactory, settings=settings)
    market_data = MarketDataProvider(
        exchange_id="binance",
        whitelist_symbols=settings.pair_whitelist,
        exchange_client=_StubExchange({"BTC/USDT": Decimal("50000")}),
    )

    sent_bodies: List[Dict[str, Any]] = []
    telegram_messages: List[str] = []
    notifier = TelegramNotifier(
        enabled=True,
        bot_token="12345:TG-SECRET",
        chat_id="999",
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: (
                    telegram_messages.append(json.loads(req.content.decode("utf-8"))["text"])
                    or httpx.Response(200, json={"ok": True})
                )
            )
        ),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        sent_bodies.append(json.loads(request.content.decode("utf-8")))
        if len(sent_bodies) == 1:
            return httpx.Response(
                200,
                request=request,
                json={
                    "candidates": [
                        {
                            "finishReason": "MAX_TOKENS",
                            "content": {
                                "parts": [
                                    {"text": '{"action":"HOLD","symbol":"BTC/USDT","reasoning":"Tendência indefinida e'}
                                ]
                            },
                        }
                    ]
                },
            )
        return _ok_gemini_json(request, "BTC/USDT")

    provider = GeminiLLMProvider(
        api_key="secret",
        model_name="gemini-4-hydrogen",
        fallback_models=("gemini-3.5-flash-lite",),
        max_output_tokens=1024,
        thinking_budget=None,
        thinking_level=None,
        retry_delays=(1.0,),
        retry_jitter_max_seconds=0.0,
        sleep_fn=lambda _: None,
        transport=httpx.MockTransport(handler),
    )
    runner = TradingAgentRunner(
        settings=settings,
        broker=broker,
        llm_provider=provider,
        context_collector=SafeContextCollector(provider=_NullContextProvider()),
        sleep_fn=lambda _: None,
    )
    scheduler = TradingScheduler(
        settings=settings,
        session_factory=SessionFactory,
        broker=broker,
        market_data=market_data,
        agent_runner=runner,
        notifier=notifier,
    )

    recorded_warnings: List[str] = []

    class _WarnHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            if record.levelno >= logging.WARNING:
                recorded_warnings.append(record.getMessage())

    uv_logger = logging.getLogger("uvicorn.error")
    warn_handler = _WarnHandler()
    uv_logger.addHandler(warn_handler)
    try:
        res = scheduler.run_analysis_cycle(symbol="BTC/USDT")
        assert len(sent_bodies) == 2
        gen_cfg = sent_bodies[0]["generationConfig"]
        assert gen_cfg["maxOutputTokens"] >= 2048
        assert gen_cfg["thinkingConfig"] == {"thinkingLevel": "low"}
        assert gen_cfg["responseMimeType"] == "application/json"
        assert gen_cfg["responseSchema"] == AGENT_SIGNAL_GEMINI_RESPONSE_SCHEMA
        assert "additionalProperties" not in json.dumps(gen_cfg)

        assert res.items[0].status == "SUCCESS"
        assert res.items[0].model_name == "gemini-4-hydrogen"
        assert telegram_messages == []

        warn_text = "\n".join(recorded_warnings)
        assert "finish_reason=MAX_TOKENS" in warn_text
        assert "Tendência indefinida" in warn_text

        with SessionFactory() as session:
            runs = session.scalars(select(AgentRunRow)).all()
            assert len(runs) == 1
            assert runs[0].status == "SUCCESS"
    finally:
        uv_logger.removeHandler(warn_handler)
        engine.dispose()


def test_persistent_truncated_json_fails_over_to_fallback_as_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "truncated_failover.db", monkeypatch)
    settings = _make_settings(
        db_url,
        llm_model="gemini-4-hydrogen",
        llm_fallback_models=("gemini-3.5-flash-lite",),
    )
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)
    broker = PaperBroker(session_factory=SessionFactory, settings=settings)
    market_data = MarketDataProvider(
        exchange_id="binance",
        whitelist_symbols=settings.pair_whitelist,
        exchange_client=_StubExchange({"ETH/USDT": Decimal("3000")}),
    )

    calls_by_model: List[str] = []
    telegram_messages: List[str] = []
    notifier = TelegramNotifier(
        enabled=True,
        bot_token="12345:TG-SECRET",
        chat_id="999",
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: (
                    telegram_messages.append(json.loads(req.content.decode("utf-8"))["text"])
                    or httpx.Response(200, json={"ok": True})
                )
            )
        ),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if "gemini-4-hydrogen" in request.url.path:
            calls_by_model.append("gemini-4-hydrogen")
            return httpx.Response(
                200,
                request=request,
                json={
                    "candidates": [
                        {
                            "finishReason": "MAX_TOKENS",
                            "content": {"parts": [{"text": '{"action":"HOLD","symbol":"ETH/USDT"'}]},
                        }
                    ]
                },
            )
        calls_by_model.append("gemini-3.5-flash-lite")
        return _ok_gemini_json(request, "ETH/USDT")

    provider = GeminiLLMProvider(
        api_key="secret",
        model_name="gemini-4-hydrogen",
        fallback_models=("gemini-3.5-flash-lite",),
        retry_delays=(1.0,),
        retry_jitter_max_seconds=0.0,
        sleep_fn=lambda _: None,
        transport=httpx.MockTransport(handler),
    )
    runner = TradingAgentRunner(
        settings=settings,
        broker=broker,
        llm_provider=provider,
        context_collector=SafeContextCollector(provider=_NullContextProvider()),
        sleep_fn=lambda _: None,
    )
    scheduler = TradingScheduler(
        settings=settings,
        session_factory=SessionFactory,
        broker=broker,
        market_data=market_data,
        agent_runner=runner,
        notifier=notifier,
    )

    try:
        res = scheduler.run_analysis_cycle(symbol="ETH/USDT")
        assert calls_by_model == [
            "gemini-4-hydrogen",
            "gemini-4-hydrogen",
            "gemini-3.5-flash-lite",
        ]
        assert len(res.items) == 1
        assert res.items[0].status == "SUCCESS"
        assert res.items[0].model_name == "gemini-3.5-flash-lite"
        assert telegram_messages == []
    finally:
        engine.dispose()


def test_primary_35_flash_lite_503_fails_over_to_hydrogen_as_success_with_short_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    defaults = load_settings(env={})
    assert defaults.llm_timeout_seconds == 18.0
    assert defaults.llm_max_output_tokens == 2048
    assert "NVDAB/USDT" in defaults.scanner_pair_blacklist

    timeout_cfg = _build_http_timeout(defaults.llm_timeout_seconds)
    assert timeout_cfg.read == 18.0
    assert timeout_cfg.connect == 5.0

    db_url = _setup_db(tmp_path, "bnb_503_failover.db", monkeypatch)
    settings = _make_settings(
        db_url,
        llm_model="gemini-3.5-flash-lite",
        llm_fallback_models=("gemini-4-hydrogen",),
        universe_mode="DYNAMIC_SCANNER",
    )
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)
    broker = PaperBroker(session_factory=SessionFactory, settings=settings)

    with SessionFactory() as session:
        cfg = ensure_bot_config(session, settings)
        cfg.universe_mode = "DYNAMIC_SCANNER"
        session.commit()

    market_data = MarketDataProvider(
        exchange_id="binance",
        whitelist_symbols=settings.pair_whitelist,
        exchange_client=_StubExchange({"BNB/USDT": Decimal("620")}),
    )

    attempts: List[str] = []
    telegram_messages: List[str] = []
    notifier = TelegramNotifier(
        enabled=True,
        bot_token="12345:TG-SECRET",
        chat_id="999",
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: (
                    telegram_messages.append(json.loads(req.content.decode("utf-8"))["text"])
                    or httpx.Response(200, json={"ok": True})
                )
            )
        ),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if "gemini-3.5-flash-lite" in request.url.path:
            attempts.append("gemini-3.5-flash-lite")
            return httpx.Response(503, request=request, text="Model temporarily overloaded")
        attempts.append("gemini-4-hydrogen")
        return _ok_gemini_json(request, "BNB/USDT")

    provider = GeminiLLMProvider(
        api_key="secret",
        model_name="gemini-3.5-flash-lite",
        fallback_models=("gemini-4-hydrogen",),
        max_retries=1,
        retry_jitter_max_seconds=0.0,
        sleep_fn=lambda _: None,
        transport=httpx.MockTransport(handler),
    )
    runner = TradingAgentRunner(
        settings=settings,
        broker=broker,
        llm_provider=provider,
        context_collector=SafeContextCollector(provider=_NullContextProvider()),
        sleep_fn=lambda _: None,
    )
    scheduler = TradingScheduler(
        settings=settings,
        session_factory=SessionFactory,
        broker=broker,
        market_data=market_data,
        agent_runner=runner,
        notifier=notifier,
    )

    try:
        res = scheduler.run_analysis_cycle(symbol="BNB/USDT")
        assert attempts == [
            "gemini-3.5-flash-lite",
            "gemini-3.5-flash-lite",
            "gemini-4-hydrogen",
        ]
        assert len(res.items) == 1
        assert res.items[0].status == "SUCCESS"
        assert res.items[0].model_name == "gemini-4-hydrogen"
        assert telegram_messages == []

        with SessionFactory() as session:
            runs = session.scalars(select(AgentRunRow)).all()
            assert len(runs) == 1
            assert runs[0].status == "SUCCESS"
            assert runs[0].model_name == "gemini-4-hydrogen"
    finally:
        engine.dispose()


class _HygieneScannerExchange:
    def fetch_tickers(self) -> Dict[str, Any]:
        pairs = [
            "NVDAB/USDT",
            "USDC/USDT",
            "FDUSD/USDT",
            "TUSD/USDT",
            "USDE/USDT",
            "DAI/USDT",
            "BTCUP/USDT",
            "ETHDOWN/USDT",
            "BTCBULL/USDT",
            "ETHBEAR/USDT",
            "CUSTOMBAD/USDT",
            "BNB/USDT",
            "ETH/USDT",
            "SOL/USDT",
        ]
        return {
            sym: {"quoteVolume": 120_000_000.0, "active": True}
            for sym in pairs
        }

    def fetch_ohlcv(
        self, symbol: str, timeframe: str = "4h", limit: int = 100
    ) -> List[List[float]]:
        return [
            [1700000000000 + i * 14400000, 100.0, 105.0, 95.0, 101.0 + i * 0.1, 1000.0]
            for i in range(limit)
        ]


def test_dynamic_scanner_hygiene_excludes_nvda_stablecoins_and_leveraged_tokens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert is_eligible_spot_usdt_symbol("NVDAB/USDT") is False
    assert is_eligible_spot_usdt_symbol("USDC/USDT") is False
    assert is_eligible_spot_usdt_symbol("FDUSD/USDT") is False
    assert is_eligible_spot_usdt_symbol("TUSD/USDT") is False
    assert is_eligible_spot_usdt_symbol("USDE/USDT") is False
    assert is_eligible_spot_usdt_symbol("DAI/USDT") is False
    assert is_eligible_spot_usdt_symbol("BTCUP/USDT") is False
    assert is_eligible_spot_usdt_symbol("ETHDOWN/USDT") is False
    assert is_eligible_spot_usdt_symbol("BTCBULL/USDT") is False
    assert is_eligible_spot_usdt_symbol("ETHBEAR/USDT") is False
    assert is_eligible_spot_usdt_symbol("BNB/USDT") is True

    db_url = _setup_db(tmp_path, "scanner_hygiene.db", monkeypatch)
    custom_settings = load_settings(
        env={
            "DATABASE_URL": db_url,
            "SCANNER_PAIR_BLACKLIST": "NVDAB/USDT, CUSTOMBAD/USDT",
        }
    )
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)
    market_data = MarketDataProvider(
        whitelist_symbols=custom_settings.pair_whitelist,
        exchange_client=_HygieneScannerExchange(),
    )
    scanner = DynamicMarketScanner(
        market_data=market_data,
        pair_blacklist=custom_settings.scanner_pair_blacklist,
    )

    try:
        with SessionFactory() as session:
            cfg = ensure_bot_config(session, custom_settings)
            cfg.universe_mode = "DYNAMIC_SCANNER"
            cfg.scanner_max_candidates = 10
            cfg.scanner_min_volume_usdt = Decimal("50000000")
            session.commit()

            selection = scanner.select_universe(
                bot_config=cfg,
                open_position_symbols=[],
                timeframe="4h",
            )
            assert selection.fallback_used is False
            assert set(selection.symbols) == {"BNB/USDT", "ETH/USDT", "SOL/USDT"}
    finally:
        engine.dispose()


def test_signal_sanitization_and_check_constraints_never_raise_integrity_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "signals_constraints.db", monkeypatch)
    settings = _make_settings(db_url)
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)
    broker = PaperBroker(session_factory=SessionFactory, settings=settings)
    ticker = TickerQuote(
        symbol="BTC/USDT",
        bid=Decimal("50000"),
        ask=Decimal("50000"),
        last=Decimal("50000"),
    )

    try:
        # 1. HOLD with 0, negative, and >1 percentages -> sanitized cleanly to None and stored in SQLite
        hold_cases = [
            {"stop_loss_pct": 0, "take_profit_pct": 0, "position_size_pct": 0},
            {"stop_loss_pct": -0.03, "take_profit_pct": -0.05, "position_size_pct": -0.1},
            {"stop_loss_pct": 3.0, "take_profit_pct": 0.0, "position_size_pct": 1.5},
        ]
        with SessionFactory() as session:
            for extra in hold_cases:
                parsed = parse_agent_output_json(
                    json.dumps(
                        {
                            "action": "HOLD",
                            "symbol": "BTC/USDT",
                            "timeframe": "4h",
                            "confidence": 0.55,
                            "reasoning": "Consolidação neutra.",
                            **extra,
                        }
                    ),
                    expected_symbol="BTC/USDT",
                    expected_timeframe="4h",
                )
                assert parsed.stop_loss_pct is None
                assert parsed.take_profit_pct is None
                assert parsed.position_size_pct is None
                row, _, _, _ = submit_paper_signal(
                    session=session,
                    settings=settings,
                    broker=broker,
                    signal=parsed.to_trade_signal(),
                    ticker=ticker,
                )
                assert row.stop_loss_pct is None
            session.commit()

        # 2. SELL with invalid SL/TP and size=0 -> sanitized cleanly to None and stored in SQLite
        sell_parsed = parse_agent_output_json(
            json.dumps(
                {
                    "action": "SELL",
                    "symbol": "BTC/USDT",
                    "timeframe": "4h",
                    "confidence": 0.7,
                    "stop_loss_pct": 0,
                    "take_profit_pct": -0.02,
                    "position_size_pct": 0,
                    "reasoning": "Fechar posição Spot.",
                }
            ),
            expected_symbol="BTC/USDT",
            expected_timeframe="4h",
        )
        assert sell_parsed.stop_loss_pct is None
        assert sell_parsed.take_profit_pct is None
        assert sell_parsed.position_size_pct is None
        with SessionFactory() as session:
            sell_row, _, _, _ = submit_paper_signal(
                session=session,
                settings=settings,
                broker=broker,
                signal=sell_parsed.to_trade_signal(),
                ticker=ticker,
            )
            session.commit()
            assert sell_row.id is not None

        # 3. BUY with negative decimal -0.03 -> normalized to positive 0.03
        buy_neg = parse_agent_output_json(
            json.dumps(
                {
                    "action": "BUY",
                    "symbol": "BTC/USDT",
                    "timeframe": "4h",
                    "confidence": 0.8,
                    "stop_loss_pct": -0.03,
                    "take_profit_pct": 0.07,
                    "position_size_pct": 0.05,
                    "reasoning": "Sinal negativo normalizado.",
                }
            ),
            expected_symbol="BTC/USDT",
            expected_timeframe="4h",
        )
        assert buy_neg.stop_loss_pct == Decimal("0.03")

        # 4. BUY with invalid stop_loss_pct / take_profit_pct / position_size_pct / confidence -> rejected before INSERT
        invalid_buy_overrides = [
            {"stop_loss_pct": 0, "take_profit_pct": 0.07, "position_size_pct": 0.05},
            {"stop_loss_pct": 1.0, "take_profit_pct": 0.07, "position_size_pct": 0.05},
            {"stop_loss_pct": 3.0, "take_profit_pct": 0.07, "position_size_pct": 0.05},
            {"stop_loss_pct": None, "take_profit_pct": 0.07, "position_size_pct": 0.05},
            {"stop_loss_pct": 0.03, "take_profit_pct": 0, "position_size_pct": 0.05},
            {"stop_loss_pct": 0.03, "take_profit_pct": 0.07, "position_size_pct": 0},
            {"stop_loss_pct": 0.03, "take_profit_pct": 0.07, "position_size_pct": 1.5},
            {
                "stop_loss_pct": 0.03,
                "take_profit_pct": 0.07,
                "position_size_pct": 0.05,
                "confidence": 1.2,
            },
        ]
        for extra in invalid_buy_overrides:
            payload = {
                "action": "BUY",
                "symbol": "BTC/USDT",
                "timeframe": "4h",
                "confidence": 0.8,
                "reasoning": "Teste limite.",
                **extra,
            }
            with pytest.raises((ValidationError, ValueError)):
                parse_agent_output_json(
                    json.dumps(payload),
                    expected_symbol="BTC/USDT",
                    expected_timeframe="4h",
                )

        # 5. Pre-insert DB constraint guard catches illegal TradeSignal constructed directly
        illegal_signals = [
            TradeSignal(
                symbol="BTC/USDT",
                action="HOLD",
                timeframe="4h",
                confidence=Decimal("0.6"),
                stop_loss_pct=Decimal("0"),
                rationale="Direct zero SL",
            ),
            TradeSignal(
                symbol="BTC/USDT",
                action="HOLD",
                timeframe="4h",
                confidence=Decimal("0.6"),
                take_profit_pct=Decimal("-0.1"),
                rationale="Direct negative TP",
            ),
            TradeSignal(
                symbol="BTC/USDT",
                action="HOLD",
                timeframe="4h",
                confidence=Decimal("0.6"),
                position_size_pct=Decimal("1.5"),
                rationale="Direct oversized size_pct",
            ),
            TradeSignal(
                symbol="BTC/USDT",
                action="HOLD",
                timeframe="4h",
                confidence=Decimal("0.6"),
                position_size_quote=Decimal("-50"),
                rationale="Direct negative notional",
            ),
            TradeSignal(
                symbol="BTC/USDT",
                action="HOLD",
                timeframe="4h",
                confidence=Decimal("0.6"),
                entry_price=Decimal("-1"),
                rationale="Direct negative entry_price",
            ),
        ]
        with SessionFactory() as session:
            for bad_sig in illegal_signals:
                with pytest.raises(SignalPersistenceValidationError):
                    submit_paper_signal(
                        session=session,
                        settings=settings,
                        broker=broker,
                        signal=bad_sig,
                        ticker=ticker,
                    )
            # Session remains clean and usable after rejections!
            valid_row, _, _, _ = submit_paper_signal(
                session=session,
                settings=settings,
                broker=broker,
                signal=TradeSignal(
                    symbol="BTC/USDT",
                    action="HOLD",
                    timeframe="4h",
                    confidence=Decimal("0.6"),
                    rationale="Valid HOLD after rejections.",
                ),
                ticker=ticker,
            )
            session.commit()
            assert valid_row.id is not None
    finally:
        engine.dispose()


def test_invalid_stop_loss_pct_triggers_validation_retry_failover_not_provider_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "invalid_sl_failover.db", monkeypatch)
    settings = _make_settings(
        db_url,
        pair_whitelist=frozenset({"BTC/USDT", "ETH/USDT"}),
        llm_model="gemini-4-hydrogen",
        llm_fallback_models=("gemini-3.5-flash-lite",),
        llm_symbol_delay_seconds=0.0,
    )
    engine = create_db_engine(db_url)
    SessionFactory = create_session_factory(engine)
    with SessionFactory() as session:
        cfg = ensure_bot_config(session, settings)
        cfg.pair_whitelist = ["BTC/USDT", "ETH/USDT"]
        session.commit()
    broker = PaperBroker(session_factory=SessionFactory, settings=settings)
    market_data = MarketDataProvider(
        exchange_id="binance",
        whitelist_symbols=settings.pair_whitelist,
        exchange_client=_StubExchange(
            {"BTC/USDT": Decimal("50000"), "ETH/USDT": Decimal("3000")}
        ),
    )

    telegram_messages: List[str] = []
    notifier = TelegramNotifier(
        enabled=True,
        bot_token="12345:TG-SECRET",
        chat_id="999",
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: (
                    telegram_messages.append(json.loads(req.content.decode("utf-8"))["text"])
                    or httpx.Response(200, json={"ok": True})
                )
            )
        ),
    )

    # BTC/USDT: gemini-4-hydrogen returns invalid BUY stop_loss_pct=3.0 (percentage instead of decimal)
    # -> retries & fails over to gemini-3.5-flash-lite -> SUCCESS with zero Telegram alert.
    # ETH/USDT: BOTH models return invalid stop_loss_pct=0 -> VALIDATION_ERROR (never PROVIDER_ERROR).
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        sym = json.loads(body["contents"][0]["parts"][0]["text"])["symbol"]
        if sym == "BTC/USDT":
            if "gemini-4-hydrogen" in request.url.path:
                payload = {
                    "action": "BUY",
                    "symbol": "BTC/USDT",
                    "timeframe": "4h",
                    "confidence": 0.8,
                    "stop_loss_pct": 3.0,
                    "take_profit_pct": 7.0,
                    "position_size_pct": 0.05,
                    "reasoning": "Escala percentual errada.",
                }
                return httpx.Response(
                    200,
                    request=request,
                    json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
                )
            return _ok_gemini_json(request, "BTC/USDT")

        bad_eth = {
            "action": "BUY",
            "symbol": "ETH/USDT",
            "timeframe": "4h",
            "confidence": 0.8,
            "stop_loss_pct": 0,
            "take_profit_pct": 0.06,
            "position_size_pct": 0.05,
            "reasoning": "SL zero inválido.",
        }
        return httpx.Response(
            200,
            request=request,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(bad_eth)}]}}]},
        )

    provider = GeminiLLMProvider(
        api_key="secret",
        model_name="gemini-4-hydrogen",
        fallback_models=("gemini-3.5-flash-lite",),
        retry_delays=(1.0,),
        retry_jitter_max_seconds=0.0,
        sleep_fn=lambda _: None,
        transport=httpx.MockTransport(handler),
    )
    runner = TradingAgentRunner(
        settings=settings,
        broker=broker,
        llm_provider=provider,
        context_collector=SafeContextCollector(provider=_NullContextProvider()),
        sleep_fn=lambda _: None,
    )
    scheduler = TradingScheduler(
        settings=settings,
        session_factory=SessionFactory,
        broker=broker,
        market_data=market_data,
        agent_runner=runner,
        notifier=notifier,
    )

    try:
        res = scheduler.run_analysis_cycle()
        by_sym = {item.symbol: item for item in res.items}

        assert by_sym["BTC/USDT"].status == "SUCCESS"
        assert by_sym["BTC/USDT"].model_name == "gemini-3.5-flash-lite"

        assert by_sym["ETH/USDT"].status == "VALIDATION_ERROR"
        assert "PROVIDER_ERROR" not in by_sym["ETH/USDT"].status
        assert len(telegram_messages) == 1
        assert "Erro de Validação AI (1/2 ativos)" in telegram_messages[0]
        assert "ETH/USDT" in telegram_messages[0]

        with SessionFactory() as session:
            sigs = session.scalars(select(SignalRow)).all()
            assert len(sigs) == 1
            assert sigs[0].symbol == "BTC/USDT"
    finally:
        engine.dispose()
