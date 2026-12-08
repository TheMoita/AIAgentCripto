"""Strict Pydantic contract for AI agent structured outputs (SPEC.md Section 3)."""

import json
from decimal import Decimal
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import TradeSignal, _normalize_symbol, _reject_non_finite_constant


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
        if self.action == "BUY":
            if (
                self.stop_loss_pct is None
                or self.stop_loss_pct <= Decimal("0")
                or self.stop_loss_pct >= Decimal("1")
            ):
                raise ValueError(
                    "BUY output requires 0 < stop_loss_pct < 1."
                )
            if self.take_profit_pct is None or self.take_profit_pct <= Decimal("0"):
                raise ValueError(
                    "BUY output requires take_profit_pct > 0."
                )
            if (
                self.position_size_pct is None
                or self.position_size_pct <= Decimal("0")
                or self.position_size_pct > Decimal("1")
            ):
                raise ValueError(
                    "BUY output requires 0 < position_size_pct <= 1."
                )
        elif self.action == "SELL" and self.position_size_pct is not None:
            if (
                self.position_size_pct <= Decimal("0")
                or self.position_size_pct > Decimal("1")
            ):
                raise ValueError("SELL position_size_pct must satisfy 0 < pct <= 1.")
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
