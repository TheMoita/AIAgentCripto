"""Strict Pydantic models, signal state enum, and JSON parsing for AI decisions."""

import json
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, FrozenSet, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class SignalStatus(str, Enum):
    """Signal lifecycle states defined in SPEC.md Section 2."""

    PENDING_RISK = "PENDING_RISK"
    BLOCKED_BY_RISK = "BLOCKED_BY_RISK"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    EXPIRED = "EXPIRED"
    REJECTED_BY_USER = "REJECTED_BY_USER"
    APPROVED = "APPROVED"
    EXECUTED = "EXECUTED"
    EXECUTION_FAILED = "EXECUTION_FAILED"


class RiskViolationCode(str, Enum):
    """Deterministic violation codes produced by RiskEngine."""

    KILL_SWITCH_ACTIVE = "KILL_SWITCH_ACTIVE"
    NON_SPOT_MARKET_FORBIDDEN = "NON_SPOT_MARKET_FORBIDDEN"
    LEVERAGE_FORBIDDEN = "LEVERAGE_FORBIDDEN"
    PAIR_NOT_WHITELISTED = "PAIR_NOT_WHITELISTED"
    MAX_DAILY_DRAWDOWN_EXCEEDED = "MAX_DAILY_DRAWDOWN_EXCEEDED"
    CONFIDENCE_TOO_LOW = "CONFIDENCE_TOO_LOW"
    MAX_OPEN_POSITIONS_EXCEEDED = "MAX_OPEN_POSITIONS_EXCEEDED"
    SYMBOL_COOLDOWN_ACTIVE = "SYMBOL_COOLDOWN_ACTIVE"
    STOP_LOSS_COOLDOWN_ACTIVE = "STOP_LOSS_COOLDOWN_ACTIVE"
    INSUFFICIENT_EQUITY = "INSUFFICIENT_EQUITY"
    MISSING_POSITION_SIZE = "MISSING_POSITION_SIZE"
    INVALID_POSITION_SIZE = "INVALID_POSITION_SIZE"
    MAX_POSITION_SIZE_EXCEEDED = "MAX_POSITION_SIZE_EXCEEDED"
    INSUFFICIENT_QUOTE_BALANCE = "INSUFFICIENT_QUOTE_BALANCE"
    MISSING_OR_INVALID_ENTRY_PRICE = "MISSING_OR_INVALID_ENTRY_PRICE"
    STOP_LOSS_REQUIRED = "STOP_LOSS_REQUIRED"
    STOP_LOSS_INVALID_DIRECTION = "STOP_LOSS_INVALID_DIRECTION"
    STOP_LOSS_TOO_TIGHT = "STOP_LOSS_TOO_TIGHT"
    STOP_LOSS_TOO_WIDE = "STOP_LOSS_TOO_WIDE"
    TAKE_PROFIT_REQUIRED = "TAKE_PROFIT_REQUIRED"
    TAKE_PROFIT_INVALID_DIRECTION = "TAKE_PROFIT_INVALID_DIRECTION"
    RISK_REWARD_TOO_LOW = "RISK_REWARD_TOO_LOW"
    NO_SPOT_POSITION_TO_SELL = "NO_SPOT_POSITION_TO_SELL"
    SELL_EXCEEDS_SPOT_POSITION = "SELL_EXCEEDS_SPOT_POSITION"


def _normalize_symbol(value: str) -> str:
    normalized = value.strip().upper()
    parts = normalized.split("/")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError(
            f"Invalid trading pair symbol '{value}'. Expected format 'BASE/QUOTE'."
        )
    return normalized


class TradeSignal(BaseModel):
    """Strict JSON schema for an AI/manual trading decision (Spot-only, no leverage)."""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    action: Literal["BUY", "SELL", "HOLD"]
    timeframe: Optional[str] = None
    market_type: Literal["SPOT"] = "SPOT"
    leverage: int = 1
    entry_price: Optional[Decimal] = None
    stop_loss_price: Optional[Decimal] = None
    take_profit_price: Optional[Decimal] = None
    stop_loss_pct: Optional[Decimal] = None
    take_profit_pct: Optional[Decimal] = None
    position_size_quote: Optional[Decimal] = None
    position_size_pct: Optional[Decimal] = None
    confidence: Decimal = Field(..., ge=Decimal("0"), le=Decimal("1"))
    rationale: str = Field(..., min_length=1)

    @model_validator(mode="before")
    @classmethod
    def map_reasoning_alias(cls, data: Any) -> Any:
        if isinstance(data, dict) and "reasoning" in data and "rationale" not in data:
            copied = dict(data)
            copied["rationale"] = copied.pop("reasoning")
            return copied
        return data

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, value: str) -> str:
        return _normalize_symbol(value)

    @field_validator("leverage")
    @classmethod
    def validate_leverage(cls, value: int) -> int:
        if value != 1:
            raise ValueError(
                "Leverage is forbidden: Spot-only system requires leverage == 1."
            )
        return value

    @field_validator("rationale")
    @classmethod
    def validate_rationale(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("rationale must not be empty.")
        return stripped

    @field_validator(
        "entry_price",
        "stop_loss_price",
        "take_profit_price",
        "stop_loss_pct",
        "take_profit_pct",
        "position_size_quote",
        "position_size_pct",
        "confidence",
    )
    @classmethod
    def validate_finite_decimal(cls, value: Optional[Decimal]) -> Optional[Decimal]:
        if value is not None and not value.is_finite():
            raise ValueError("Decimal fields must be finite.")
        return value


def _reject_non_finite_constant(constant: str) -> Any:
    raise ValueError(f"Non-standard JSON constant '{constant}' is forbidden.")


def parse_ai_signal_json(raw_json: str) -> TradeSignal:
    """Parse and strictly validate a raw AI JSON decision string into TradeSignal."""
    if not isinstance(raw_json, str) or not raw_json.strip():
        raise ValueError("AI signal payload must be a non-empty JSON string.")

    payload = json.loads(raw_json, parse_constant=_reject_non_finite_constant)
    if not isinstance(payload, dict):
        raise ValueError("AI signal JSON root must be an object.")

    return TradeSignal.model_validate(payload)


class RiskConfig(BaseModel):
    """Deterministic risk parameters enforced by RiskEngine (SPEC.md Section 4)."""

    model_config = ConfigDict(extra="forbid")

    pair_whitelist: FrozenSet[str] = Field(
        default_factory=lambda: frozenset({"BTC/USDT", "ETH/USDT", "SOL/USDT"}),
        min_length=1,
    )
    max_position_size_pct: Decimal = Field(
        default=Decimal("0.10"), gt=Decimal("0"), le=Decimal("1")
    )
    max_position_size_quote: Optional[Decimal] = Field(default=None, gt=Decimal("0"))
    max_open_positions: int = Field(default=3, ge=1)
    require_stop_loss: bool = True
    min_stop_loss_pct: Decimal = Field(
        default=Decimal("0.01"), gt=Decimal("0"), lt=Decimal("1")
    )
    max_stop_loss_pct: Decimal = Field(
        default=Decimal("0.08"), gt=Decimal("0"), lt=Decimal("1")
    )
    min_risk_reward_ratio: Decimal = Field(default=Decimal("1.5"), gt=Decimal("0"))
    max_daily_drawdown_pct: Decimal = Field(
        default=Decimal("0.03"), gt=Decimal("0"), lt=Decimal("1")
    )
    symbol_cooldown_minutes: int = Field(default=240, ge=0)
    min_confidence: Decimal = Field(
        default=Decimal("0.65"), ge=Decimal("0"), le=Decimal("1")
    )
    execution_mode: Literal["COPILOT", "AUTONOMOUS"] = "COPILOT"
    signal_ttl_minutes: int = Field(default=30, ge=1)
    sl_cooldown_hours: int = Field(default=8, ge=0)
    universe_mode: Literal["WHITELIST", "DYNAMIC_SCANNER"] = "WHITELIST"
    scanner_max_candidates: int = Field(default=4, ge=1, le=20)
    scanner_min_volume_usdt: Decimal = Field(
        default=Decimal("50000000"), gt=Decimal("0")
    )
    kill_switch: bool = False

    @model_validator(mode="before")
    @classmethod
    def map_whitelist_alias(cls, data: Any) -> Any:
        if (
            isinstance(data, dict)
            and "whitelist_symbols" in data
            and "pair_whitelist" not in data
        ):
            copied = dict(data)
            copied["pair_whitelist"] = copied.pop("whitelist_symbols")
            return copied
        return data

    @field_validator("pair_whitelist")
    @classmethod
    def normalize_whitelist(cls, value: FrozenSet[str]) -> FrozenSet[str]:
        normalized = frozenset(_normalize_symbol(item) for item in value)
        if not normalized:
            raise ValueError("pair_whitelist must contain at least one symbol.")
        return normalized

    @model_validator(mode="after")
    def validate_stop_loss_bounds(self) -> "RiskConfig":
        if self.max_stop_loss_pct < self.min_stop_loss_pct:
            raise ValueError("max_stop_loss_pct must be >= min_stop_loss_pct.")
        return self


class PortfolioState(BaseModel):
    """Current Spot portfolio state used during deterministic risk checks."""

    model_config = ConfigDict(extra="forbid")

    total_equity_quote: Decimal = Field(..., ge=Decimal("0"))
    available_quote_balance: Decimal = Field(..., ge=Decimal("0"))
    daily_start_equity_quote: Decimal = Field(..., gt=Decimal("0"))
    open_positions_quote: Dict[str, Decimal] = Field(default_factory=dict)
    open_positions_count: Optional[int] = Field(default=None, ge=0)
    last_order_timestamps: Dict[str, datetime] = Field(default_factory=dict)
    last_stop_loss_timestamps: Dict[str, datetime] = Field(default_factory=dict)

    @field_validator("open_positions_quote")
    @classmethod
    def validate_open_positions(cls, value: Dict[str, Decimal]) -> Dict[str, Decimal]:
        normalized: Dict[str, Decimal] = {}
        for symbol, exposure in value.items():
            norm_symbol = _normalize_symbol(symbol)
            if exposure < Decimal("0") or not exposure.is_finite():
                raise ValueError(
                    f"Open position quote value for '{norm_symbol}' must be finite and >= 0."
                )
            normalized[norm_symbol] = normalized.get(norm_symbol, Decimal("0")) + exposure
        return normalized

    @field_validator("last_order_timestamps", "last_stop_loss_timestamps")
    @classmethod
    def normalize_order_timestamps(
        cls, value: Dict[str, datetime]
    ) -> Dict[str, datetime]:
        normalized: Dict[str, datetime] = {}
        for symbol, ts in value.items():
            norm_symbol = _normalize_symbol(symbol)
            aware_ts = ts if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)
            normalized[norm_symbol] = aware_ts.astimezone(timezone.utc)
        return normalized


class RiskDecision(BaseModel):
    """Deterministic decision returned by RiskEngine.evaluate."""

    approved: bool
    executable: bool
    action: Literal["BUY", "SELL", "HOLD"]
    symbol: str
    approved_notional_quote: Decimal
    daily_drawdown_pct: Decimal
    stop_loss_distance_pct: Optional[Decimal] = None
    take_profit_distance_pct: Optional[Decimal] = None
    risk_reward_ratio: Optional[Decimal] = None
    should_trigger_kill_switch: bool = False
    rejection_codes: List[RiskViolationCode] = Field(default_factory=list)
    rejection_reasons: List[str] = Field(default_factory=list)
