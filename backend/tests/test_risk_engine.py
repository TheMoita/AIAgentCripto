"""Unit tests for deterministic risk_engine, strict JSON parsing, config guards, and FastAPI auth."""

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings, load_settings
from app.main import create_app
from app.models import (
    PortfolioState,
    RiskConfig,
    RiskViolationCode,
    TradeSignal,
    parse_ai_signal_json,
)
from app.risk_engine import RiskEngine

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _make_config(**overrides: Any) -> RiskConfig:
    params: Dict[str, Any] = {
        "pair_whitelist": frozenset({"BTC/USDT", "ETH/USDT", "SOL/USDT"}),
        "max_position_size_pct": Decimal("0.10"),
        "max_position_size_quote": None,
        "max_open_positions": 3,
        "require_stop_loss": True,
        "min_stop_loss_pct": Decimal("0.01"),
        "max_stop_loss_pct": Decimal("0.08"),
        "min_risk_reward_ratio": Decimal("1.5"),
        "max_daily_drawdown_pct": Decimal("0.03"),
        "symbol_cooldown_minutes": 240,
        "min_confidence": Decimal("0.65"),
        "execution_mode": "COPILOT",
        "signal_ttl_minutes": 30,
        "kill_switch": False,
    }
    params.update(overrides)
    return RiskConfig(**params)


def _make_portfolio(**overrides: Any) -> PortfolioState:
    params: Dict[str, Any] = {
        "total_equity_quote": Decimal("10000"),
        "available_quote_balance": Decimal("5000"),
        "daily_start_equity_quote": Decimal("10000"),
        "open_positions_quote": {},
    }
    params.update(overrides)
    return PortfolioState(**params)


def _make_buy_signal(**overrides: Any) -> TradeSignal:
    params: Dict[str, Any] = {
        "symbol": "BTC/USDT",
        "action": "BUY",
        "timeframe": "4h",
        "market_type": "SPOT",
        "leverage": 1,
        "entry_price": Decimal("50000"),
        "stop_loss_price": Decimal("48000"),  # 4% stop-loss
        "take_profit_price": Decimal("55000"),  # 10% take-profit -> R:R = 2.5
        "position_size_quote": Decimal("500"),  # 5% of 10,000
        "confidence": Decimal("0.82"),
        "rationale": "Breakout above resistance with volume confirmation.",
    }
    params.update(overrides)
    return TradeSignal(**params)


# ---------------------------------------------------------------------------
# 1. Strict JSON parsing & Spot/leverage schema enforcement
# ---------------------------------------------------------------------------


def test_parse_ai_signal_json_valid_spec_contract() -> None:
    raw = json.dumps(
        {
            "action": "BUY",
            "symbol": " btc/usdt ",
            "timeframe": "4h",
            "confidence": 0.75,
            "stop_loss_pct": 0.03,
            "take_profit_pct": 0.07,
            "position_size_pct": 0.05,
            "reasoning": "Justificação concisa baseada nos dados quantitativos.",
        }
    )
    signal = parse_ai_signal_json(raw)
    assert signal.symbol == "BTC/USDT"
    assert signal.action == "BUY"
    assert signal.timeframe == "4h"
    assert signal.market_type == "SPOT"
    assert signal.leverage == 1
    assert signal.stop_loss_pct == Decimal("0.03")
    assert signal.take_profit_pct == Decimal("0.07")
    assert signal.rationale == "Justificação concisa baseada nos dados quantitativos."


def test_parse_ai_signal_json_rejects_invalid_syntax_and_non_object() -> None:
    with pytest.raises(json.JSONDecodeError):
        parse_ai_signal_json("{invalid json")

    with pytest.raises(ValueError, match="object"):
        parse_ai_signal_json('["BUY", "BTC/USDT"]')

    with pytest.raises(ValueError, match="non-empty"):
        parse_ai_signal_json("   ")


def test_parse_ai_signal_json_rejects_extra_fields() -> None:
    raw = json.dumps(
        {
            "symbol": "BTC/USDT",
            "action": "HOLD",
            "confidence": 0.5,
            "rationale": "Waiting.",
            "unexpected_field": "malicious",
        }
    )
    with pytest.raises(ValidationError):
        parse_ai_signal_json(raw)


def test_parse_ai_signal_json_rejects_nan_and_infinity() -> None:
    raw_nan = (
        '{"symbol":"BTC/USDT","action":"HOLD","confidence":NaN,"rationale":"Test"}'
    )
    with pytest.raises(ValueError, match="Non-standard JSON constant"):
        parse_ai_signal_json(raw_nan)

    raw_inf = (
        '{"symbol":"BTC/USDT","action":"HOLD","confidence":Infinity,"rationale":"Test"}'
    )
    with pytest.raises(ValueError, match="Non-standard JSON constant"):
        parse_ai_signal_json(raw_inf)


def test_parse_ai_signal_json_rejects_non_spot_and_leverage() -> None:
    raw_futures = json.dumps(
        {
            "symbol": "BTC/USDT",
            "action": "BUY",
            "market_type": "FUTURES",
            "confidence": 0.8,
            "rationale": "Attempted futures.",
        }
    )
    with pytest.raises(ValidationError):
        parse_ai_signal_json(raw_futures)

    raw_lev = json.dumps(
        {
            "symbol": "BTC/USDT",
            "action": "BUY",
            "leverage": 5,
            "confidence": 0.8,
            "rationale": "Attempted 5x leverage.",
        }
    )
    with pytest.raises(ValidationError):
        parse_ai_signal_json(raw_lev)


def test_risk_engine_defense_in_depth_rejects_constructed_non_spot_or_leverage() -> None:
    engine = RiskEngine(_make_config())
    portfolio = _make_portfolio()
    bypassed = TradeSignal.model_construct(
        symbol="BTC/USDT",
        action="BUY",
        market_type="FUTURES",
        leverage=3,
        entry_price=Decimal("50000"),
        stop_loss_price=Decimal("48000"),
        take_profit_price=Decimal("55000"),
        position_size_quote=Decimal("500"),
        confidence=Decimal("0.8"),
        rationale="Bypass test.",
    )
    decision = engine.evaluate(bypassed, portfolio)
    assert not decision.approved
    assert not decision.executable
    assert RiskViolationCode.NON_SPOT_MARKET_FORBIDDEN in decision.rejection_codes
    assert RiskViolationCode.LEVERAGE_FORBIDDEN in decision.rejection_codes


# ---------------------------------------------------------------------------
# 2. Kill switch (SPEC Section 4: blocks BUY; allows manual SELL & HOLD)
# ---------------------------------------------------------------------------


def test_kill_switch_blocks_buy_allows_manual_sell_and_hold() -> None:
    engine = RiskEngine(_make_config(kill_switch=True))
    portfolio = _make_portfolio(open_positions_quote={"BTC/USDT": Decimal("500")})

    buy_decision = engine.evaluate(_make_buy_signal(), portfolio)
    assert not buy_decision.approved
    assert not buy_decision.executable
    assert buy_decision.approved_notional_quote == Decimal("0")
    assert RiskViolationCode.KILL_SWITCH_ACTIVE in buy_decision.rejection_codes

    sell_decision = engine.evaluate(
        TradeSignal(
            symbol="BTC/USDT",
            action="SELL",
            position_size_quote=Decimal("250"),
            confidence=Decimal("0.7"),
            rationale="Manual protective close while kill_switch active.",
        ),
        portfolio,
    )
    assert sell_decision.approved
    assert sell_decision.executable
    assert sell_decision.approved_notional_quote == Decimal("250")

    hold_decision = engine.evaluate(
        TradeSignal(
            symbol="BTC/USDT",
            action="HOLD",
            confidence=Decimal("0.5"),
            rationale="Neutral.",
        ),
        portfolio,
    )
    assert hold_decision.approved
    assert not hold_decision.executable


# ---------------------------------------------------------------------------
# 3. Pair whitelist
# ---------------------------------------------------------------------------


def test_pair_whitelist_allows_normalized_and_rejects_unlisted() -> None:
    engine = RiskEngine(
        _make_config(pair_whitelist=frozenset({"btc/usdt", "eth/usdt"}))
    )
    portfolio = _make_portfolio()

    allowed = engine.evaluate(_make_buy_signal(symbol="eth/usdt"), portfolio)
    assert allowed.approved
    assert allowed.executable
    assert allowed.symbol == "ETH/USDT"

    rejected = engine.evaluate(_make_buy_signal(symbol="DOGE/USDT"), portfolio)
    assert not rejected.approved
    assert not rejected.executable
    assert RiskViolationCode.PAIR_NOT_WHITELISTED in rejected.rejection_codes


# ---------------------------------------------------------------------------
# 4. Max position size, max_open_positions, confidence & cooldown
# ---------------------------------------------------------------------------


def test_position_size_at_exact_limit_and_via_pct() -> None:
    engine = RiskEngine(_make_config(max_position_size_pct=Decimal("0.10")))
    portfolio = _make_portfolio(total_equity_quote=Decimal("10000"))

    at_limit = engine.evaluate(
        _make_buy_signal(position_size_quote=Decimal("1000")), portfolio
    )
    assert at_limit.approved
    assert at_limit.executable
    assert at_limit.approved_notional_quote == Decimal("1000")

    via_pct = engine.evaluate(
        _make_buy_signal(position_size_quote=None, position_size_pct=Decimal("0.05")),
        portfolio,
    )
    assert via_pct.approved
    assert via_pct.approved_notional_quote == Decimal("500.00")


def test_position_size_exceeding_pct_or_quote_cap_or_balance_rejected() -> None:
    engine = RiskEngine(_make_config(max_position_size_pct=Decimal("0.10")))
    portfolio = _make_portfolio(
        total_equity_quote=Decimal("10000"),
        open_positions_quote={"BTC/USDT": Decimal("600")},
    )
    decision = engine.evaluate(
        _make_buy_signal(position_size_quote=Decimal("500")), portfolio
    )
    assert not decision.approved
    assert RiskViolationCode.MAX_POSITION_SIZE_EXCEEDED in decision.rejection_codes

    capped_engine = RiskEngine(
        _make_config(
            max_position_size_pct=Decimal("0.20"),
            max_position_size_quote=Decimal("300"),
        )
    )
    capped = capped_engine.evaluate(
        _make_buy_signal(position_size_quote=Decimal("400")),
        _make_portfolio(),
    )
    assert not capped.approved
    assert RiskViolationCode.MAX_POSITION_SIZE_EXCEEDED in capped.rejection_codes

    low_balance = engine.evaluate(
        _make_buy_signal(position_size_quote=Decimal("500")),
        _make_portfolio(available_quote_balance=Decimal("200")),
    )
    assert not low_balance.approved
    assert RiskViolationCode.INSUFFICIENT_QUOTE_BALANCE in low_balance.rejection_codes


def test_missing_or_invalid_position_size_rejected() -> None:
    engine = RiskEngine(_make_config())
    portfolio = _make_portfolio()

    missing = engine.evaluate(_make_buy_signal(position_size_quote=None), portfolio)
    assert not missing.approved
    assert RiskViolationCode.MISSING_POSITION_SIZE in missing.rejection_codes

    zero_size = engine.evaluate(
        _make_buy_signal(position_size_quote=Decimal("0")), portfolio
    )
    assert not zero_size.approved
    assert RiskViolationCode.INVALID_POSITION_SIZE in zero_size.rejection_codes


def test_max_open_positions_enforced() -> None:
    engine = RiskEngine(
        _make_config(
            pair_whitelist=frozenset(
                {"BTC/USDT", "ETH/USDT", "SOL/USDT", "ADA/USDT"}
            ),
            max_open_positions=3,
        )
    )
    portfolio = _make_portfolio(
        open_positions_quote={
            "BTC/USDT": Decimal("200"),
            "ETH/USDT": Decimal("200"),
            "SOL/USDT": Decimal("200"),
        }
    )

    fourth_symbol = engine.evaluate(_make_buy_signal(symbol="ADA/USDT"), portfolio)
    assert not fourth_symbol.approved
    assert RiskViolationCode.MAX_OPEN_POSITIONS_EXCEEDED in fourth_symbol.rejection_codes

    # Adding to an already-open symbol within position limit is allowed
    existing_symbol = engine.evaluate(_make_buy_signal(symbol="BTC/USDT"), portfolio)
    assert existing_symbol.approved


def test_min_confidence_and_symbol_cooldown_enforced() -> None:
    engine = RiskEngine(
        _make_config(min_confidence=Decimal("0.65"), symbol_cooldown_minutes=240)
    )
    now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)

    low_conf = engine.evaluate(
        _make_buy_signal(confidence=Decimal("0.64")), _make_portfolio(), now=now
    )
    assert not low_conf.approved
    assert RiskViolationCode.CONFIDENCE_TOO_LOW in low_conf.rejection_codes

    recent_order_portfolio = _make_portfolio(
        last_order_timestamps={"BTC/USDT": now - timedelta(minutes=239)}
    )
    cooldown_hit = engine.evaluate(
        _make_buy_signal(), recent_order_portfolio, now=now
    )
    assert not cooldown_hit.approved
    assert RiskViolationCode.SYMBOL_COOLDOWN_ACTIVE in cooldown_hit.rejection_codes

    expired_cooldown_portfolio = _make_portfolio(
        last_order_timestamps={"BTC/USDT": now - timedelta(minutes=240)}
    )
    cooldown_ok = engine.evaluate(
        _make_buy_signal(), expired_cooldown_portfolio, now=now
    )
    assert cooldown_ok.approved


# ---------------------------------------------------------------------------
# 5. Mandatory stop-loss, take-profit & min_risk_reward_ratio (SPEC Section 4)
# ---------------------------------------------------------------------------


def test_stop_loss_bounds_and_risk_reward_ratio_enforced() -> None:
    engine = RiskEngine(
        _make_config(
            min_stop_loss_pct=Decimal("0.01"),
            max_stop_loss_pct=Decimal("0.08"),
            min_risk_reward_ratio=Decimal("1.5"),
        )
    )
    portfolio = _make_portfolio()

    missing_sl = engine.evaluate(_make_buy_signal(stop_loss_price=None), portfolio)
    assert not missing_sl.approved
    assert RiskViolationCode.STOP_LOSS_REQUIRED in missing_sl.rejection_codes

    above_entry = engine.evaluate(
        _make_buy_signal(entry_price=Decimal("50000"), stop_loss_price=Decimal("51000")),
        portfolio,
    )
    assert not above_entry.approved
    assert RiskViolationCode.STOP_LOSS_INVALID_DIRECTION in above_entry.rejection_codes

    too_tight = engine.evaluate(
        _make_buy_signal(
            entry_price=Decimal("50000"), stop_loss_price=Decimal("49750")
        ),  # 0.5% < 1%
        portfolio,
    )
    assert not too_tight.approved
    assert RiskViolationCode.STOP_LOSS_TOO_TIGHT in too_tight.rejection_codes

    too_wide = engine.evaluate(
        _make_buy_signal(
            entry_price=Decimal("50000"), stop_loss_price=Decimal("45000")
        ),  # 10% > 8%
        portfolio,
    )
    assert not too_wide.approved
    assert RiskViolationCode.STOP_LOSS_TOO_WIDE in too_wide.rejection_codes

    missing_tp = engine.evaluate(_make_buy_signal(take_profit_price=None), portfolio)
    assert not missing_tp.approved
    assert RiskViolationCode.TAKE_PROFIT_REQUIRED in missing_tp.rejection_codes

    bad_tp = engine.evaluate(
        _make_buy_signal(
            entry_price=Decimal("50000"), take_profit_price=Decimal("49500")
        ),
        portfolio,
    )
    assert not bad_tp.approved
    assert RiskViolationCode.TAKE_PROFIT_INVALID_DIRECTION in bad_tp.rejection_codes

    # 4% SL, 5% TP -> R:R = 1.25 < 1.5
    low_rr = engine.evaluate(
        _make_buy_signal(
            entry_price=Decimal("50000"),
            stop_loss_price=Decimal("48000"),
            take_profit_price=Decimal("52500"),
        ),
        portfolio,
    )
    assert not low_rr.approved
    assert RiskViolationCode.RISK_REWARD_TOO_LOW in low_rr.rejection_codes

    # Valid pct-based signal from SPEC Section 3 (SL=3%, TP=7% -> R:R=2.33)
    pct_signal = TradeSignal(
        symbol="BTC/USDT",
        action="BUY",
        timeframe="4h",
        stop_loss_pct=Decimal("0.03"),
        take_profit_pct=Decimal("0.07"),
        position_size_pct=Decimal("0.05"),
        confidence=Decimal("0.75"),
        rationale="Pct-based SPEC signal.",
    )
    pct_ok = engine.evaluate(pct_signal, portfolio)
    assert pct_ok.approved
    assert pct_ok.stop_loss_distance_pct == Decimal("0.03")
    assert pct_ok.take_profit_distance_pct == Decimal("0.07")
    assert pct_ok.risk_reward_ratio == Decimal("0.07") / Decimal("0.03")


# ---------------------------------------------------------------------------
# 6. Max daily drawdown
# ---------------------------------------------------------------------------


def test_daily_drawdown_limits_and_kill_switch_trigger() -> None:
    engine = RiskEngine(_make_config(max_daily_drawdown_pct=Decimal("0.03")))

    profit_portfolio = _make_portfolio(
        daily_start_equity_quote=Decimal("10000"),
        total_equity_quote=Decimal("10500"),
    )
    ok_profit = engine.evaluate(_make_buy_signal(), profit_portfolio)
    assert ok_profit.approved
    assert ok_profit.daily_drawdown_pct == Decimal("0")
    assert not ok_profit.should_trigger_kill_switch

    below_limit = _make_portfolio(
        daily_start_equity_quote=Decimal("10000"),
        total_equity_quote=Decimal("9800"),
    )
    ok_below = engine.evaluate(_make_buy_signal(), below_limit)
    assert ok_below.approved
    assert ok_below.daily_drawdown_pct == Decimal("0.02")
    assert not ok_below.should_trigger_kill_switch

    at_limit = _make_portfolio(
        daily_start_equity_quote=Decimal("10000"),
        total_equity_quote=Decimal("9700"),
    )
    blocked = engine.evaluate(_make_buy_signal(), at_limit)
    assert not blocked.approved
    assert blocked.daily_drawdown_pct == Decimal("0.03")
    assert blocked.should_trigger_kill_switch
    assert RiskViolationCode.MAX_DAILY_DRAWDOWN_EXCEEDED in blocked.rejection_codes


# ---------------------------------------------------------------------------
# 7. Spot-only SELL and HOLD behavior
# ---------------------------------------------------------------------------


def test_sell_requires_existing_spot_position_and_cannot_exceed_it() -> None:
    engine = RiskEngine(_make_config())

    empty_portfolio = _make_portfolio(open_positions_quote={})
    no_pos = engine.evaluate(
        TradeSignal(
            symbol="BTC/USDT",
            action="SELL",
            position_size_quote=Decimal("200"),
            confidence=Decimal("0.8"),
            rationale="Exit.",
        ),
        empty_portfolio,
    )
    assert not no_pos.approved
    assert RiskViolationCode.NO_SPOT_POSITION_TO_SELL in no_pos.rejection_codes

    holding_portfolio = _make_portfolio(
        open_positions_quote={"BTC/USDT": Decimal("600")}
    )
    oversell = engine.evaluate(
        TradeSignal(
            symbol="BTC/USDT",
            action="SELL",
            position_size_quote=Decimal("800"),
            confidence=Decimal("0.8"),
            rationale="Oversell.",
        ),
        holding_portfolio,
    )
    assert not oversell.approved
    assert RiskViolationCode.SELL_EXCEEDS_SPOT_POSITION in oversell.rejection_codes

    partial_sell = engine.evaluate(
        TradeSignal(
            symbol="BTC/USDT",
            action="SELL",
            position_size_pct=Decimal("0.5"),
            confidence=Decimal("0.8"),
            rationale="Partial take profit.",
        ),
        holding_portfolio,
    )
    assert partial_sell.approved
    assert partial_sell.executable
    assert partial_sell.approved_notional_quote == Decimal("300.0")

    full_sell = engine.evaluate(
        TradeSignal(
            symbol="BTC/USDT",
            action="SELL",
            confidence=Decimal("0.9"),
            rationale="Close full Spot position.",
        ),
        holding_portfolio,
    )
    assert full_sell.approved
    assert full_sell.executable
    assert full_sell.approved_notional_quote == Decimal("600")


def test_hold_signal_is_approved_but_not_executable() -> None:
    engine = RiskEngine(_make_config())
    portfolio = _make_portfolio()
    hold_signal = TradeSignal(
        symbol="BTC/USDT",
        action="HOLD",
        confidence=Decimal("0.6"),
        rationale="Consolidation range.",
    )
    decision = engine.evaluate(hold_signal, portfolio)
    assert decision.approved
    assert not decision.executable
    assert decision.approved_notional_quote == Decimal("0")


def test_multiple_violations_collected_deterministically() -> None:
    engine = RiskEngine(_make_config(kill_switch=True))
    portfolio = _make_portfolio(
        daily_start_equity_quote=Decimal("10000"),
        total_equity_quote=Decimal("9500"),
        available_quote_balance=Decimal("100"),
    )
    signal = _make_buy_signal(
        symbol="XRP/USDT",
        position_size_quote=Decimal("2000"),
        stop_loss_price=None,
        take_profit_price=None,
    )
    decision = engine.evaluate(signal, portfolio)
    assert not decision.approved
    assert decision.rejection_codes == [
        RiskViolationCode.KILL_SWITCH_ACTIVE,
        RiskViolationCode.PAIR_NOT_WHITELISTED,
        RiskViolationCode.MAX_DAILY_DRAWDOWN_EXCEEDED,
        RiskViolationCode.MAX_POSITION_SIZE_EXCEEDED,
        RiskViolationCode.INSUFFICIENT_QUOTE_BALANCE,
        RiskViolationCode.STOP_LOSS_REQUIRED,
        RiskViolationCode.TAKE_PROFIT_REQUIRED,
    ]


# ---------------------------------------------------------------------------
# 8. Startup config guards (PAPER/TESTNET + SPOT only)
# ---------------------------------------------------------------------------


def test_startup_settings_defaults_and_mode_guards() -> None:
    default_settings = load_settings({})
    assert default_settings.trading_mode == "PAPER"
    assert default_settings.market_type == "SPOT"
    assert default_settings.pair_whitelist == frozenset(
        {"BTC/USDT", "ETH/USDT", "SOL/USDT"}
    )
    assert default_settings.paper_initial_balance_usdt == Decimal("1000.00000000")

    testnet_settings = load_settings(
        {"TRADING_MODE": "testnet", "MARKET_TYPE": "spot"}
    )
    assert testnet_settings.trading_mode == "TESTNET"
    assert testnet_settings.market_type == "SPOT"

    with pytest.raises(ValidationError, match="LIVE is forbidden"):
        load_settings({"TRADING_MODE": "LIVE"})

    with pytest.raises(ValidationError, match="Only SPOT is allowed"):
        load_settings({"TRADING_MODE": "PAPER", "MARKET_TYPE": "FUTURES"})


# ---------------------------------------------------------------------------
# 9. FastAPI endpoints & API Key / Bearer Token authentication tests
# ---------------------------------------------------------------------------


def _sample_evaluate_payload() -> Dict[str, Any]:
    return {
        "signal": {
            "symbol": "BTC/USDT",
            "action": "BUY",
            "market_type": "SPOT",
            "leverage": 1,
            "entry_price": "50000",
            "stop_loss_price": "48000",
            "take_profit_price": "55000",
            "position_size_quote": "500",
            "confidence": "0.85",
            "rationale": "Valid Spot signal.",
        },
        "portfolio": {
            "total_equity_quote": "10000",
            "available_quote_balance": "5000",
            "daily_start_equity_quote": "10000",
            "open_positions_quote": {},
        },
    }


def _migrate_api_db(tmp_path: Path, filename: str, monkeypatch: pytest.MonkeyPatch) -> str:
    db_url = f"sqlite:///{tmp_path / filename}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    return db_url


def test_fastapi_health_is_public_and_protected_endpoints_require_auth(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _migrate_api_db(tmp_path, "test_auth.db", monkeypatch)
    settings = Settings(
        trading_mode="PAPER",
        market_type="SPOT",
        database_url=db_url,
        api_auth_token="super-secret-flutter-token",
    )
    client = TestClient(create_app(settings))

    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["trading_mode"] == "PAPER"
    assert health_resp.json()["market_type"] == "SPOT"
    assert health_resp.json()["database_dialect"] == "sqlite"

    assert client.get("/api/v1/config").status_code == 401
    assert (
        client.post("/api/v1/risk/evaluate", json=_sample_evaluate_payload()).status_code
        == 401
    )

    assert (
        client.get(
            "/api/v1/config", headers={"Authorization": "Bearer wrong-token"}
        ).status_code
        == 401
    )
    assert (
        client.get("/api/v1/config", headers={"X-API-Key": "wrong-token"}).status_code
        == 401
    )

    config_resp = client.get(
        "/api/v1/config",
        headers={"Authorization": "Bearer super-secret-flutter-token"},
    )
    assert config_resp.status_code == 200
    config_body = config_resp.json()
    assert config_body["trading_mode"] == "PAPER"
    assert config_body["market_type"] == "SPOT"
    assert "api_auth_token" not in config_body
    assert "database_url" not in config_body

    eval_resp = client.post(
        "/api/v1/risk/evaluate",
        headers={"X-API-Key": "super-secret-flutter-token"},
        json=_sample_evaluate_payload(),
    )
    assert eval_resp.status_code == 200
    body = eval_resp.json()
    assert body["approved"] is True
    assert body["executable"] is True
    assert Decimal(body["approved_notional_quote"]) == Decimal("500")


def test_fastapi_fail_closed_when_api_auth_token_unconfigured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _migrate_api_db(tmp_path, "test_fail_closed.db", monkeypatch)
    settings = Settings(
        trading_mode="PAPER",
        market_type="SPOT",
        database_url=db_url,
        api_auth_token=None,
    )
    client = TestClient(create_app(settings))

    assert client.get("/health").status_code == 200
    resp = client.get(
        "/api/v1/config",
        headers={"Authorization": "Bearer anything"},
    )
    assert resp.status_code == 503
