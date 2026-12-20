"""Strict Pydantic contract for AI agent structured outputs (SPEC.md Section 3)."""

import json
import logging
from decimal import Decimal, InvalidOperation
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import TradeSignal, _normalize_symbol, _reject_non_finite_constant

logger = logging.getLogger("uvicorn.error")


def _try_decimal(value: Any) -> Optional[Decimal]:
    if value is None or isinstance(value, bool):
        return None
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return dec


def _is_valid_stop_loss_pct(val: Decimal) -> bool:
    return val.is_finite() and Decimal("0") < val < Decimal("1")


def _is_valid_take_profit_pct(val: Decimal) -> bool:
    return val.is_finite() and val > Decimal("0")


def _is_valid_position_size_pct(val: Decimal) -> bool:
    return val.is_finite() and Decimal("0") < val <= Decimal("1")


class AgentSignalOutput(BaseModel):
    """Exact JSON contract required from the AI trading agent."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["BUY", "SELL", "HOLD"]
    symbol: str
    timeframe: str = Field(..., min_length=1)
    confidence: Decimal = Field(..., ge=Decimal("0"), le=Decimal("1"))
    stop_loss_pct: Optional[Decimal] = None
    take_profit_pct: Optional[Decimal] = None
    position_size_pct: Optional[Decimal] = None
    reasoning: str = Field(..., min_length=1)

    @model_validator(mode="before")
    @classmethod
    def sanitize_agent_fields(cls, data: Any) -> Any:
        """Apply unambiguous deterministic sanitization before strict SQLite-aligned validation."""
        if not isinstance(data, dict):
            return data
        copied = dict(data)
        raw_action = copied.get("action")
        action = str(raw_action).strip().upper() if raw_action is not None else ""
        symbol_label = str(copied.get("symbol", "UNKNOWN"))

        if action == "HOLD":
            checks = (
                ("stop_loss_pct", _is_valid_stop_loss_pct),
                ("take_profit_pct", _is_valid_take_profit_pct),
                ("position_size_pct", _is_valid_position_size_pct),
            )
            for field_name, validator_fn in checks:
                raw_val = copied.get(field_name)
                if raw_val is None:
                    continue
                dec_val = _try_decimal(raw_val)
                if dec_val is None or not validator_fn(dec_val):
                    logger.warning(
                        "Sanitized HOLD field %s=%r -> None for symbol=%s",
                        field_name,
                        raw_val,
                        symbol_label,
                    )
                    copied[field_name] = None

        elif action == "SELL":
            for field_name, validator_fn in (
                ("stop_loss_pct", _is_valid_stop_loss_pct),
                ("take_profit_pct", _is_valid_take_profit_pct),
            ):
                raw_val = copied.get(field_name)
                if raw_val is None:
                    continue
                dec_val = _try_decimal(raw_val)
                if dec_val is None or not validator_fn(dec_val):
                    logger.warning(
                        "Sanitized SELL field %s=%r -> None for symbol=%s",
                        field_name,
                        raw_val,
                        symbol_label,
                    )
                    copied[field_name] = None

            raw_size = copied.get("position_size_pct")
            if raw_size is not None:
                dec_size = _try_decimal(raw_size)
                if dec_size is not None and dec_size.is_finite() and dec_size == Decimal("0"):
                    logger.warning(
                        "Sanitized SELL position_size_pct=%r -> None (full close) for symbol=%s",
                        raw_size,
                        symbol_label,
                    )
                    copied["position_size_pct"] = None

        elif action == "BUY":
            raw_sl = copied.get("stop_loss_pct")
            if raw_sl is not None:
                dec_sl = _try_decimal(raw_sl)
                if (
                    dec_sl is not None
                    and dec_sl.is_finite()
                    and Decimal("-1") < dec_sl < Decimal("0")
                ):
                    abs_sl = abs(dec_sl)
                    logger.warning(
                        "Sanitized negative BUY stop_loss_pct=%s -> %s for symbol=%s",
                        dec_sl,
                        abs_sl,
                        symbol_label,
                    )
                    copied["stop_loss_pct"] = abs_sl

        return copied

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, value: str) -> str:
        return _normalize_symbol(value)

    @field_validator("timeframe", "reasoning")
    @classmethod
    def validate_non_empty_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be empty.")
        return stripped

    @field_validator("confidence", "stop_loss_pct", "take_profit_pct", "position_size_pct")
    @classmethod
    def validate_finite_decimal(cls, value: Optional[Decimal]) -> Optional[Decimal]:
        if value is not None and not value.is_finite():
            raise ValueError("Decimal fields must be finite.")
        return value

    @model_validator(mode="after")
    def validate_action_fields(self) -> "AgentSignalOutput":
        # Mirror all signals table CHECK constraints for every action whenever non-null.
        if self.stop_loss_pct is not None and not _is_valid_stop_loss_pct(
            self.stop_loss_pct
        ):
            raise ValueError(
                f"stop_loss_pct={self.stop_loss_pct} violates 0 < stop_loss_pct < 1 (or null)."
            )
        if self.take_profit_pct is not None and not _is_valid_take_profit_pct(
            self.take_profit_pct
        ):
            raise ValueError(
                f"take_profit_pct={self.take_profit_pct} violates take_profit_pct > 0 (or null)."
            )
        if self.position_size_pct is not None and not _is_valid_position_size_pct(
            self.position_size_pct
        ):
            raise ValueError(
                f"position_size_pct={self.position_size_pct} violates 0 < position_size_pct <= 1 (or null)."
            )

        if self.action == "BUY":
            if self.stop_loss_pct is None:
                raise ValueError("BUY output requires 0 < stop_loss_pct < 1.")
            if self.take_profit_pct is None:
                raise ValueError("BUY output requires take_profit_pct > 0.")
            if self.position_size_pct is None:
                raise ValueError("BUY output requires 0 < position_size_pct <= 1.")
        return self

    def to_trade_signal(self) -> TradeSignal:
        """Convert validated AI output into a Spot-only TradeSignal."""
        return TradeSignal(
            symbol=self.symbol,
            action=self.action,
            timeframe=self.timeframe,
            market_type="SPOT",
            leverage=1,
            stop_loss_pct=self.stop_loss_pct,
            take_profit_pct=self.take_profit_pct,
            position_size_pct=self.position_size_pct,
            confidence=self.confidence,
            rationale=self.reasoning,
        )


def parse_agent_output_json(
    raw_text: str,
    expected_symbol: str,
    expected_timeframe: str,
) -> AgentSignalOutput:
    """Strictly parse LLM JSON text and verify symbol/timeframe match the request."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise ValueError("Agent output must be a non-empty JSON string.")

    payload: Any = json.loads(raw_text, parse_constant=_reject_non_finite_constant)
    if not isinstance(payload, dict):
        raise ValueError("Agent output JSON root must be an object.")

    parsed = AgentSignalOutput.model_validate(payload)
    norm_expected = _normalize_symbol(expected_symbol)
    if parsed.symbol != norm_expected:
        raise ValueError(
            f"Agent output symbol '{parsed.symbol}' does not match requested '{norm_expected}'."
        )
    if parsed.timeframe != expected_timeframe:
        raise ValueError(
            f"Agent output timeframe '{parsed.timeframe}' does not match requested '{expected_timeframe}'."
        )
    return parsed
