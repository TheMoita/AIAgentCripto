"""Offline tests for hybrid anomaly trigger detection and scheduler integration."""

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from app.agent.providers import LLMProvider, LLMResponse
from app.agent.runner import TradingAgentRunner
from app.config import Settings, load_settings
from app.db.models import AgentRunRow, BotConfigRow, PaperPositionRow
from app.db.session import create_db_engine, create_session_factory, ensure_bot_config
from app.execution.paper_broker import PaperBroker
from app.market.scanner import DynamicMarketScanner
from app.market_data import MarketDataProvider, TickerQuote
from app.scheduler import TradingScheduler
from app.services.hybrid_trigger import HybridTriggerDetector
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
        "api_auth_token": "hybrid-test-token",
        "llm_provider": "mock",
        "llm_symbol_delay_seconds": 0.0,
        "scheduler_enabled": False,
        "telegram_enabled": True,
        "telegram_bot_token": "tg-token",
        "telegram_chat_id": "123456",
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


class _BatchFakeExchange:
    def __init__(self, fail_missing: bool = False) -> None:
        self.batch_calls: int = 0
        self.single_calls: List[str] = []
        self.fail_missing = fail_missing

    def fetch_tickers(self, symbols: Optional[List[str]] = None) -> Dict[str, Any]:
        self.batch_calls += 1
        data = {
            "BTC/USDT": {"bid": 50000.0, "ask": 50010.0, "last": 50005.0, "timestamp": 1700000000000},
            "ETH/USDT": {"bid": 3000.0, "ask": 3001.0, "last": 3000.5, "timestamp": 1700000000000},
        }
        if not self.fail_missing:
            data["SOL/USDT"] = {"bid": 150.0, "ask": 150.1, "last": 150.05, "timestamp": 1700000000000}
        return data

    def fetch_ticker(self, symbol: str) -> Dict[str, Any]:
        self.single_calls.append(symbol)
        return {"bid": 150.0, "ask": 150.1, "last": 150.05, "timestamp": 1700000000000}

    def fetch_ohlcv(self, symbol: str, timeframe: str = "4h", limit: int = 100) -> List[List[Any]]:
        candles = []
        base_ts = 1700000000000
        for idx in range(limit):
            close = 50000.0 + idx * 10.0 if symbol == "BTC/USDT" else 150.0 + idx * 0.2
            candles.append([base_ts + idx * 14400000, close - 1.0, close + 2.0, close - 2.0, close, 1000.0])
        return candles


class _StaticActionProvider(LLMProvider):
    provider_name = "mock-hybrid"
    model_name = "mock-model"

    def __init__(
        self,
        action: str = "HOLD",
        delay_event: Optional[threading.Event] = None,
    ) -> None:
        self.action = action
        self.delay_event = delay_event
        self.called_symbols: List[str] = []

    def generate_signal(
        self, system_prompt: str, context_payload: Dict[str, Any]
    ) -> LLMResponse:
        symbol = str(context_payload["symbol"])
        timeframe = str(context_payload["timeframe"])
        self.called_symbols.append(symbol)
        if self.delay_event is not None:
            self.delay_event.wait(timeout=2.0)
        if self.action == "BUY":
            payload = {
                "action": "BUY",
                "symbol": symbol,
                "timeframe": timeframe,
                "confidence": 0.85,
                "stop_loss_pct": 0.03,
                "take_profit_pct": 0.06,
                "position_size_pct": 0.08,
                "reasoning": "Rutura forte após anomalia súbita de preço.",
            }
        else:
            payload = {
                "action": "HOLD",
                "symbol": symbol,
                "timeframe": timeframe,
                "confidence": 0.72,
                "stop_loss_pct": None,
                "take_profit_pct": None,
                "position_size_pct": None,
                "reasoning": "Movimento rápido sem confirmação suficiente.",
            }
        return LLMResponse(
            raw_text=json.dumps(payload),
            provider=self.provider_name,
            model_name=self.model_name,
            latency_ms=12,
            total_tokens=120,
        )


class _RecordingNotifier(TelegramNotifier):
    def __init__(self) -> None:
        super().__init__(enabled=True, bot_token="tg-token", chat_id="123456")
        self.messages: List[str] = []

    def send(self, text: str) -> bool:
        self.messages.append(text)
        return True


def test_hybrid_config_defaults_and_env_parsing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty_env = tmp_path / "missing.env"
    settings = load_settings(env_file=empty_env, env={})
    assert settings.hybrid_trigger_enabled is True
    assert settings.hybrid_price_change_pct == 3.0
    assert settings.hybrid_window_minutes == 60
    assert settings.hybrid_cooldown_minutes == 120
    assert settings.hybrid_skip_near_cycle_minutes == 15
    assert settings.hybrid_max_triggers_per_day == 8

    custom = load_settings(
        env_file=empty_env,
        env={
            "HYBRID_TRIGGER_ENABLED": "false",
            "HYBRID_PRICE_CHANGE_PCT": "4.5",
            "HYBRID_WINDOW_MINUTES": "45",
            "HYBRID_COOLDOWN_MINUTES": "90",
            "HYBRID_SKIP_NEAR_CYCLE_MINUTES": "10",
            "HYBRID_MAX_TRIGGERS_PER_DAY": "5",
        },
    )
    assert custom.hybrid_trigger_enabled is False
    assert custom.hybrid_price_change_pct == 4.5
    assert custom.hybrid_window_minutes == 45
    assert custom.hybrid_cooldown_minutes == 90
    assert custom.hybrid_skip_near_cycle_minutes == 10
    assert custom.hybrid_max_triggers_per_day == 5


def test_detector_triggers_on_positive_and_negative_threshold() -> None:
    detector = HybridTriggerDetector(price_change_pct=3.0, window_minutes=60)
    t0 = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)

    assert detector.evaluate_tickers(
        {"BTC/USDT": _quote("BTC/USDT", "100"), "ETH/USDT": _quote("ETH/USDT", "200")},
        now=t0,
    ) == []

    # +3.0% on BTC/USDT -> triggers UP
    events = detector.evaluate_tickers(
        {"BTC/USDT": _quote("BTC/USDT", "103"), "ETH/USDT": _quote("ETH/USDT", "201")},
        now=t0 + timedelta(minutes=10),
    )
    assert len(events) == 1
    assert events[0].symbol == "BTC/USDT"
    assert events[0].direction == "UP"
    assert events[0].pct_change == Decimal("3.00")
    assert "+3.00% in 60m" in events[0].reason

    # -3.0% on ETH/USDT -> triggers DOWN cleanly
    events_down = detector.evaluate_tickers(
        {"BTC/USDT": _quote("BTC/USDT", "103"), "ETH/USDT": _quote("ETH/USDT", "194.97")},
        now=t0 + timedelta(minutes=15),
    )
    assert len(events_down) == 1
    assert events_down[0].symbol == "ETH/USDT"
    assert events_down[0].direction == "DOWN"
    assert events_down[0].pct_change == Decimal("-3.00")


def test_detector_ignores_below_threshold_and_expired_window() -> None:
    detector = HybridTriggerDetector(price_change_pct=3.0, window_minutes=60)
    t0 = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)

    detector.evaluate_tickers({"BTC/USDT": _quote("BTC/USDT", "100")}, now=t0)
    # +2.9% is below 3.0%
    assert (
        detector.evaluate_tickers(
            {"BTC/USDT": _quote("BTC/USDT", "102.9")},
            now=t0 + timedelta(minutes=30),
        )
        == []
    )
    # t0=100 falls outside the 60m window at +61m; only 102.9 -> 104.0 (+1.07%) stays
    assert (
        detector.evaluate_tickers(
            {"BTC/USDT": _quote("BTC/USDT", "104.0")},
            now=t0 + timedelta(minutes=61),
        )
        == []
    )


def test_detector_per_symbol_cooldown_allows_other_symbol() -> None:
    detector = HybridTriggerDetector(
        price_change_pct=3.0, window_minutes=60, cooldown_minutes=120
    )
    t0 = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)

    detector.evaluate_tickers(
        {"BTC/USDT": _quote("BTC/USDT", "100"), "ETH/USDT": _quote("ETH/USDT", "100")},
        now=t0,
    )
    ev1 = detector.evaluate_tickers(
        {"BTC/USDT": _quote("BTC/USDT", "104"), "ETH/USDT": _quote("ETH/USDT", "100")},
        now=t0 + timedelta(minutes=5),
    )
    assert [e.symbol for e in ev1] == ["BTC/USDT"]

    # BTC moves again 20m later -> blocked by cooldown; ETH drops -4% -> still allowed!
    ev2 = detector.evaluate_tickers(
        {"BTC/USDT": _quote("BTC/USDT", "109"), "ETH/USDT": _quote("ETH/USDT", "96")},
        now=t0 + timedelta(minutes=25),
    )
    assert [e.symbol for e in ev2] == ["ETH/USDT"]

    # BTC after cooldown elapses (120m from t0+5m) -> allowed again
    detector.evaluate_tickers(
        {"BTC/USDT": _quote("BTC/USDT", "109")},
        now=t0 + timedelta(minutes=110),
    )
    ev3 = detector.evaluate_tickers(
        {"BTC/USDT": _quote("BTC/USDT", "114")},
        now=t0 + timedelta(minutes=126),
    )
    assert [e.symbol for e in ev3] == ["BTC/USDT"]


def test_detector_suppresses_near_regular_4h_cycle(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    detector = HybridTriggerDetector(
        price_change_pct=3.0, window_minutes=60, skip_near_cycle_minutes=15
    )
    t0 = datetime(2026, 6, 1, 11, 40, tzinfo=timezone.utc)
    detector.evaluate_tickers({"BTC/USDT": _quote("BTC/USDT", "100")}, now=t0)

    # 10m BEFORE scheduled 12:00 UTC 4h cycle -> suppressed
    assert (
        detector.evaluate_tickers(
            {"BTC/USDT": _quote("BTC/USDT", "105")},
            now=datetime(2026, 6, 1, 11, 50, tzinfo=timezone.utc),
            next_cycle_at=datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc),
        )
        == []
    )
    assert "regular 4h cycle starts in" in caplog.text

    # 10m AFTER scheduled 12:00 UTC 4h cycle -> suppressed
    assert (
        detector.evaluate_tickers(
            {"BTC/USDT": _quote("BTC/USDT", "106")},
            now=datetime(2026, 6, 1, 12, 10, tzinfo=timezone.utc),
            last_cycle_at=datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc),
        )
        == []
    )
    assert "regular 4h cycle ran" in caplog.text

    # 20m AFTER 12:00 cycle -> outside 15m suppression margin -> authorized
    events = detector.evaluate_tickers(
        {"BTC/USDT": _quote("BTC/USDT", "110")},
        now=datetime(2026, 6, 1, 12, 20, tzinfo=timezone.utc),
        last_cycle_at=datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc),
    )
    assert [e.symbol for e in events] == ["BTC/USDT"]


def test_detector_enforces_daily_cap_and_resets_on_new_utc_day() -> None:
    detector = HybridTriggerDetector(
        price_change_pct=3.0,
        window_minutes=60,
        cooldown_minutes=5,
        max_triggers_per_day=2,
    )
    day1 = datetime(2026, 6, 1, 22, 0, tzinfo=timezone.utc)
    detector.evaluate_tickers(
        {
            "BTC/USDT": _quote("BTC/USDT", "100"),
            "ETH/USDT": _quote("ETH/USDT", "100"),
            "SOL/USDT": _quote("SOL/USDT", "100"),
        },
        now=day1,
    )
    assert (
        len(
            detector.evaluate_tickers(
                {"BTC/USDT": _quote("BTC/USDT", "104")}, now=day1 + timedelta(minutes=2)
            )
        )
        == 1
    )
    assert (
        len(
            detector.evaluate_tickers(
                {"ETH/USDT": _quote("ETH/USDT", "104")}, now=day1 + timedelta(minutes=4)
            )
        )
        == 1
    )
    # 3rd trigger same UTC day -> blocked by cap=2
    assert (
        detector.evaluate_tickers(
            {"SOL/USDT": _quote("SOL/USDT", "104")}, now=day1 + timedelta(minutes=6)
        )
        == []
    )
    assert detector.get_daily_count(day1 + timedelta(minutes=6)) == 2

    # Next UTC day -> counter resets to 0 and SOL/USDT triggers
    day2 = datetime(2026, 6, 2, 0, 5, tzinfo=timezone.utc)
    detector.evaluate_tickers({"SOL/USDT": _quote("SOL/USDT", "100")}, now=day2)
    ev_day2 = detector.evaluate_tickers(
        {"SOL/USDT": _quote("SOL/USDT", "104")}, now=day2 + timedelta(minutes=1)
    )
    assert len(ev_day2) == 1
    assert detector.get_daily_count(day2 + timedelta(minutes=1)) == 1


def test_market_data_batch_fetch_tickers_reuses_single_call_with_fallback() -> None:
    ex_full = _BatchFakeExchange(fail_missing=False)
    provider_full = MarketDataProvider(
        whitelist_symbols=["BTC/USDT", "ETH/USDT", "SOL/USDT"],
        exchange_client=ex_full,
    )
    quotes = provider_full.fetch_tickers_for_symbols(["BTC/USDT", "ETH/USDT", "SOL/USDT"])
    assert set(quotes.keys()) == {"BTC/USDT", "ETH/USDT", "SOL/USDT"}
    assert ex_full.batch_calls == 1
    assert ex_full.single_calls == []

    # Missing symbol from batch falls back to single fetch_ticker only for that symbol
    ex_partial = _BatchFakeExchange(fail_missing=True)
    provider_partial = MarketDataProvider(
        whitelist_symbols=["BTC/USDT", "ETH/USDT", "SOL/USDT"],
        exchange_client=ex_partial,
    )
    quotes_partial = provider_partial.fetch_tickers_for_symbols(
        ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
    )
    assert set(quotes_partial.keys()) == {"BTC/USDT", "ETH/USDT", "SOL/USDT"}
    assert ex_partial.batch_calls == 1
    assert ex_partial.single_calls == ["SOL/USDT"]


def test_scheduler_hybrid_hold_single_symbol_no_telegram_and_non_blocking_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "hybrid_hold.db", monkeypatch)
    settings = _make_settings(db_url)
    engine = create_db_engine(db_url)
    session_factory = create_session_factory(engine)

    with session_factory() as session:
        cfg = ensure_bot_config(session, settings)
        cfg.execution_mode = "AUTONOMOUS"
        session.commit()

    exchange = _BatchFakeExchange()
    market_data = MarketDataProvider(
        whitelist_symbols=["BTC/USDT", "ETH/USDT", "SOL/USDT"],
        exchange_client=exchange,
    )
    gate = threading.Event()
    provider = _StaticActionProvider(action="HOLD", delay_event=gate)
    notifier = _RecordingNotifier()
    broker = PaperBroker(session_factory, settings)
    scheduler = TradingScheduler(
        settings=settings,
        session_factory=session_factory,
        broker=broker,
        market_data=market_data,
        agent_runner=TradingAgentRunner(
            settings=settings, broker=broker, llm_provider=provider
        ),
        notifier=notifier,
    )

    t0 = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)
    # Warm up sliding window
    scheduler.run_monitor_cycle(
        tickers_override={
            "BTC/USDT": _quote("BTC/USDT", "50000"),
            "ETH/USDT": _quote("ETH/USDT", "3000"),
            "SOL/USDT": _quote("SOL/USDT", "150"),
        },
        now=t0,
    )

    # Spike only SOL/USDT by +4% while LLM is paused on `gate`
    start_ts = time.monotonic()
    res = scheduler.run_monitor_cycle(
        tickers_override={
            "BTC/USDT": _quote("BTC/USDT", "50100"),
            "ETH/USDT": _quote("ETH/USDT", "3010"),
            "SOL/USDT": _quote("SOL/USDT", "156"),
        },
        now=t0 + timedelta(minutes=10),
    )
    elapsed = time.monotonic() - start_ts

    # Monitor tick returned immediately (< 0.5s) even though LLM is blocked on `gate`
    assert res.skipped_locked is False
    assert elapsed < 0.5
    # Lock is held by the async hybrid thread -> another move is suppressed while running
    assert scheduler.is_analysis_running is True
    assert (
        scheduler.run_monitor_cycle(
            tickers_override={
                "BTC/USDT": _quote("BTC/USDT", "53000"),
                "ETH/USDT": _quote("ETH/USDT", "3010"),
                "SOL/USDT": _quote("SOL/USDT", "156"),
            },
            now=t0 + timedelta(minutes=11),
        ).skipped_locked
        is False
    )

    # Unblock LLM and wait briefly for background daemon thread to finish
    gate.set()
    deadline = time.monotonic() + 3.0
    while scheduler.is_analysis_running and time.monotonic() < deadline:
        time.sleep(0.02)

    assert scheduler.is_analysis_running is False
    # Only SOL/USDT was sent to the LLM (not BTC/USDT or ETH/USDT)
    assert provider.called_symbols == ["SOL/USDT"]
    # HOLD must NOT send any Telegram spam
    assert notifier.messages == []

    with session_factory() as session:
        runs = session.scalars(select(AgentRunRow)).all()
        assert len(runs) == 1
        assert runs[0].symbol == "SOL/USDT"
        assert runs[0].input_context_json["trigger"]["source"] == "hybrid_event"
        assert "+4.00% in 60m" in runs[0].input_context_json["trigger"]["reason"]

    engine.dispose()


def test_scheduler_hybrid_buy_includes_discreet_telegram_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "hybrid_buy.db", monkeypatch)
    settings = _make_settings(db_url)
    engine = create_db_engine(db_url)
    session_factory = create_session_factory(engine)

    with session_factory() as session:
        cfg = ensure_bot_config(session, settings)
        cfg.execution_mode = "AUTONOMOUS"
        session.commit()

    exchange = _BatchFakeExchange()
    market_data = MarketDataProvider(
        whitelist_symbols=["BTC/USDT", "ETH/USDT", "SOL/USDT"],
        exchange_client=exchange,
    )
    provider = _StaticActionProvider(action="BUY")
    notifier = _RecordingNotifier()
    broker = PaperBroker(session_factory, settings)
    scheduler = TradingScheduler(
        settings=settings,
        session_factory=session_factory,
        broker=broker,
        market_data=market_data,
        agent_runner=TradingAgentRunner(
            settings=settings, broker=broker, llm_provider=provider
        ),
        notifier=notifier,
    )

    t0 = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)
    scheduler.run_monitor_cycle(
        tickers_override={"SOL/USDT": _quote("SOL/USDT", "150")},
        now=t0,
    )
    scheduler.run_monitor_cycle(
        tickers_override={"SOL/USDT": _quote("SOL/USDT", "156")},
        now=t0 + timedelta(minutes=5),
    )

    deadline = time.monotonic() + 3.0
    while (scheduler.is_analysis_running or not notifier.messages) and time.monotonic() < deadline:
        time.sleep(0.02)

    assert len(notifier.messages) == 1
    assert "BUY SOL/USDT" in notifier.messages[0]
    assert "Evento híbrido: +4.00% em 60m" in notifier.messages[0]
    assert provider.called_symbols == ["SOL/USDT"]

    with session_factory() as session:
        positions = session.scalars(
            select(PaperPositionRow).where(PaperPositionRow.status == "OPEN")
        ).all()
        assert len(positions) == 1
        assert positions[0].symbol == "SOL/USDT"

    engine.dispose()


def test_hybrid_sl_cooldown_suppresses_entry_until_expiry_without_burning_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    db_url = _setup_db(tmp_path, "hybrid_sl_cooldown.db", monkeypatch)
    hybrid_logger = logging.getLogger("app.services.hybrid_trigger")
    hybrid_logger.disabled = False
    hybrid_logger.setLevel(logging.INFO)
    hybrid_logger.addHandler(caplog.handler)
    settings = _make_settings(db_url)
    engine = create_db_engine(db_url)
    session_factory = create_session_factory(engine)

    t0 = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)
    sl_closed_at = t0 - timedelta(hours=2)

    with session_factory() as session:
        cfg = ensure_bot_config(session, settings)
        cfg.execution_mode = "AUTONOMOUS"
        cfg.sl_cooldown_hours = 8
        session.add(
            PaperPositionRow(
                symbol="SOL/USDT",
                status="CLOSED",
                quantity=Decimal("1.0"),
                entry_price=Decimal("155.0"),
                cost_basis_quote=Decimal("155.0"),
                close_reason="STOP_LOSS",
                exit_price=Decimal("148.0"),
                realized_pnl_quote=Decimal("-7.0"),
                opened_at=sl_closed_at - timedelta(hours=3),
                closed_at=sl_closed_at,
            )
        )
        session.commit()

    exchange = _BatchFakeExchange()
    market_data = MarketDataProvider(
        whitelist_symbols=["BTC/USDT", "ETH/USDT", "SOL/USDT"],
        exchange_client=exchange,
    )
    provider = _StaticActionProvider(action="HOLD")
    detector = HybridTriggerDetector(
        price_change_pct=3.0,
        window_minutes=60,
        cooldown_minutes=120,
        skip_near_cycle_minutes=0,
        max_triggers_per_day=8,
    )
    broker = PaperBroker(session_factory, settings)
    scheduler = TradingScheduler(
        settings=settings,
        session_factory=session_factory,
        broker=broker,
        market_data=market_data,
        agent_runner=TradingAgentRunner(
            settings=settings, broker=broker, llm_provider=provider
        ),
        hybrid_trigger=detector,
    )

    # Warm sliding window, then +4% spike while SL cooldown still has ~6h left
    scheduler.run_monitor_cycle(
        tickers_override={"SOL/USDT": _quote("SOL/USDT", "150")},
        now=t0,
    )
    scheduler.run_monitor_cycle(
        tickers_override={"SOL/USDT": _quote("SOL/USDT", "156")},
        now=t0 + timedelta(minutes=10),
    )
    time.sleep(0.05)

    assert "suppressed: sl_cooldown" in caplog.text
    assert provider.called_symbols == []
    assert detector.get_daily_count(t0 + timedelta(minutes=10)) == 0

    # After 8h SL cooldown expires (sl_closed_at + 8h + 5m), even within 120m from the
    # suppressed spike, HYBRID_COOLDOWN_MINUTES was never started -> symbol triggers cleanly!
    after_expiry = sl_closed_at + timedelta(hours=8, minutes=5)
    scheduler.run_monitor_cycle(
        tickers_override={"SOL/USDT": _quote("SOL/USDT", "150")},
        now=after_expiry - timedelta(minutes=10),
    )
    scheduler.run_monitor_cycle(
        tickers_override={"SOL/USDT": _quote("SOL/USDT", "156")},
        now=after_expiry,
    )

    deadline = time.monotonic() + 3.0
    while (scheduler.is_analysis_running or not provider.called_symbols) and time.monotonic() < deadline:
        time.sleep(0.02)

    assert provider.called_symbols == ["SOL/USDT"]
    assert detector.get_daily_count(after_expiry) == 1
    hybrid_logger.removeHandler(caplog.handler)
    engine.dispose()


def test_hybrid_open_position_not_blocked_by_sl_cooldown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "hybrid_open_pos_sl.db", monkeypatch)
    settings = _make_settings(db_url)
    engine = create_db_engine(db_url)
    session_factory = create_session_factory(engine)

    t0 = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)
    with session_factory() as session:
        cfg = ensure_bot_config(session, settings)
        cfg.execution_mode = "AUTONOMOUS"
        cfg.sl_cooldown_hours = 8
        # Earlier SL close on SOL/USDT 1h ago
        session.add(
            PaperPositionRow(
                symbol="SOL/USDT",
                status="CLOSED",
                quantity=Decimal("1.0"),
                entry_price=Decimal("155.0"),
                cost_basis_quote=Decimal("155.0"),
                close_reason="STOP_LOSS",
                exit_price=Decimal("148.0"),
                realized_pnl_quote=Decimal("-7.0"),
                opened_at=t0 - timedelta(hours=4),
                closed_at=t0 - timedelta(hours=1),
            )
        )
        # Currently OPEN position on SOL/USDT (e.g., open position management needed)
        session.add(
            PaperPositionRow(
                symbol="SOL/USDT",
                status="OPEN",
                quantity=Decimal("1.0"),
                entry_price=Decimal("150.0"),
                cost_basis_quote=Decimal("150.0"),
                stop_loss_price=Decimal("140.0"),
                take_profit_price=Decimal("175.0"),
                opened_at=t0 - timedelta(minutes=30),
            )
        )
        session.commit()

    exchange = _BatchFakeExchange()
    market_data = MarketDataProvider(
        whitelist_symbols=["BTC/USDT", "ETH/USDT", "SOL/USDT"],
        exchange_client=exchange,
    )
    provider = _StaticActionProvider(action="HOLD")
    broker = PaperBroker(session_factory, settings)
    scheduler = TradingScheduler(
        settings=settings,
        session_factory=session_factory,
        broker=broker,
        market_data=market_data,
        agent_runner=TradingAgentRunner(
            settings=settings, broker=broker, llm_provider=provider
        ),
    )

    scheduler.run_monitor_cycle(
        tickers_override={"SOL/USDT": _quote("SOL/USDT", "150")},
        now=t0,
    )
    scheduler.run_monitor_cycle(
        tickers_override={"SOL/USDT": _quote("SOL/USDT", "156")},
        now=t0 + timedelta(minutes=5),
    )

    deadline = time.monotonic() + 3.0
    while (scheduler.is_analysis_running or not provider.called_symbols) and time.monotonic() < deadline:
        time.sleep(0.02)

    assert provider.called_symbols == ["SOL/USDT"]
    engine.dispose()


class _ScannerCacheFakeExchange:
    def __init__(self, prices: Dict[str, float]) -> None:
        self.prices = prices
        self.batch_calls: int = 0
        self.ohlcv_calls: List[str] = []

    def fetch_tickers(self, symbols: Optional[List[str]] = None) -> Dict[str, Any]:
        self.batch_calls += 1
        keys = symbols if symbols is not None else list(self.prices.keys())
        out: Dict[str, Any] = {}
        for sym in keys:
            price = self.prices[sym]
            out[sym] = {
                "bid": price,
                "ask": price,
                "last": price,
                "quoteVolume": 80_000_000.0,
                "timestamp": 1700000000000,
                "active": True,
            }
        return out

    def fetch_ticker(self, symbol: str) -> Dict[str, Any]:
        price = self.prices[symbol]
        return {"bid": price, "ask": price, "last": price, "timestamp": 1700000000000}

    def fetch_ohlcv(self, symbol: str, timeframe: str = "4h", limit: int = 100) -> List[List[Any]]:
        self.ohlcv_calls.append(symbol)
        base = self.prices.get(symbol, 100.0)
        candles = []
        base_ts = 1700000000000
        for idx in range(limit):
            close = base * (1.0 + idx * 0.001)
            candles.append(
                [
                    base_ts + idx * 14400000,
                    close * 0.995,
                    close * 1.01,
                    close * 0.99,
                    close,
                    1000.0,
                ]
            )
        return candles


def test_dynamic_scanner_cache_no_full_rescan_in_monitor_and_one_trigger_per_tick_priority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _setup_db(tmp_path, "hybrid_scanner_cache.db", monkeypatch)
    settings = _make_settings(db_url)
    engine = create_db_engine(db_url)
    session_factory = create_session_factory(engine)

    t0 = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)
    with session_factory() as session:
        cfg = ensure_bot_config(session, settings)
        cfg.execution_mode = "AUTONOMOUS"
        cfg.universe_mode = "DYNAMIC_SCANNER"
        cfg.scanner_max_candidates = 3
        cfg.sl_cooldown_hours = 8
        # XRP/USDT is a dynamic pair with an OPEN position
        session.add(
            PaperPositionRow(
                symbol="XRP/USDT",
                status="OPEN",
                quantity=Decimal("100"),
                entry_price=Decimal("2.0"),
                cost_basis_quote=Decimal("200.0"),
                stop_loss_price=Decimal("1.5"),
                take_profit_price=Decimal("3.0"),
                opened_at=t0 - timedelta(hours=1),
            )
        )
        session.commit()

    prices = {
        "BTC/USDT": 50000.0,
        "DOGE/USDT": 0.20,
        "AVAX/USDT": 30.0,
        "XRP/USDT": 2.00,
    }
    exchange = _ScannerCacheFakeExchange(prices=prices)
    market_data = MarketDataProvider(
        whitelist_symbols=["BTC/USDT"],
        exchange_client=exchange,
    )
    scanner = DynamicMarketScanner(market_data=market_data)

    # Populate scanner cache once (simulating initial/4h scan)
    with session_factory() as session:
        cfg = ensure_bot_config(session, settings)
        selection = scanner.select_universe(
            bot_config=cfg, open_position_symbols=["XRP/USDT"], timeframe="4h"
        )
    assert set(selection.symbols) >= {"DOGE/USDT", "AVAX/USDT", "XRP/USDT"}
    ohlcv_calls_before_monitor = len(exchange.ohlcv_calls)
    batch_calls_before_monitor = exchange.batch_calls

    dispatched: List[str] = []
    detector = HybridTriggerDetector(
        price_change_pct=3.0,
        window_minutes=60,
        cooldown_minutes=120,
        skip_near_cycle_minutes=0,
        max_triggers_per_day=8,
    )
    broker = PaperBroker(session_factory, settings)
    scheduler = TradingScheduler(
        settings=settings,
        session_factory=session_factory,
        broker=broker,
        market_data=market_data,
        agent_runner=TradingAgentRunner(
            settings=settings,
            broker=broker,
            llm_provider=_StaticActionProvider(action="HOLD"),
        ),
        scanner=scanner,
        hybrid_trigger=detector,
        hybrid_dispatcher=lambda event: dispatched.append(f"{event.symbol}:{event.pct_change}"),
    )

    # Tick 1 (no tickers_override): fetches cached scanner + open positions in 1 batch call, ZERO OHLCV rescans
    scheduler.run_monitor_cycle(now=t0)
    assert exchange.batch_calls == batch_calls_before_monitor + 1
    assert len(exchange.ohlcv_calls) == ohlcv_calls_before_monitor

    # Tick 2: broad rally — DOGE +6.0%, AVAX +4.5%, XRP (open position) +3.5%
    prices["DOGE/USDT"] = 0.212
    prices["AVAX/USDT"] = 31.35
    prices["XRP/USDT"] = 2.07
    scheduler.run_monitor_cycle(now=t0 + timedelta(minutes=5))

    assert exchange.batch_calls == batch_calls_before_monitor + 2
    assert len(exchange.ohlcv_calls) == ohlcv_calls_before_monitor
    # Max 1 trigger per tick, prioritizing open-position symbol XRP/USDT over bigger % movers
    assert len(dispatched) == 1
    assert dispatched[0].startswith("XRP/USDT:")

    # Without an open position breaching, largest |pct_change| wins (skipping SL-cooled symbol)
    ev_next = detector.evaluate_tickers(
        {
            "DOGE/USDT": _quote("DOGE/USDT", "0.220"),  # +10% but in SL cooldown
            "AVAX/USDT": _quote("AVAX/USDT", "32.10"),  # +7% eligible
        },
        now=t0 + timedelta(minutes=10),
        open_position_symbols=(),
        last_stop_loss_timestamps={"DOGE/USDT": t0},
        sl_cooldown_hours=8,
    )
    assert len(ev_next) == 1
    assert ev_next[0].symbol == "AVAX/USDT"

    engine.dispose()
