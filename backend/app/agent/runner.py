"""Agent runner orchestrating context building, strict JSON validation, and audit logging."""

import json
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Collection, Dict, FrozenSet, Optional, Set

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agent.context import SafeContextCollector
from app.agent.providers import LLMProvider, LLMProviderError, SYSTEM_PROMPT
from app.agent.schemas import parse_agent_output_json
from app.config import Settings
from app.db.models import AgentRunRow, BotConfigRow
from app.db.session import ensure_bot_config
from app.execution.base import ExecutionResult, OpenPositionView
from app.execution.paper_broker import PaperBroker
from app.market_data import IndicatorSnapshot, MarketDataProvider, TickerQuote
from app.services.trading_service import (
    SignalPersistenceValidationError,
    submit_paper_signal,
)

logger = logging.getLogger("uvicorn.error")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class AgentRunOutcome(BaseModel):
    """Summary of one AI agent run for a symbol/timeframe."""

    model_config = ConfigDict(extra="forbid")

    agent_run_id: str
    symbol: str
    timeframe: str
    provider: str
    model_name: str
    status: str
    latency_ms: int
    prompt_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    thoughts_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    signal_id: Optional[str] = None
    signal_status: Optional[str] = None
    error_message: Optional[str] = None
    error_status_code: Optional[int] = Field(default=None, exclude=True)
    execution_result: Optional[ExecutionResult] = Field(default=None, exclude=True)
    signal_reasoning: Optional[str] = Field(default=None, exclude=True)


class TradingAgentRunner:
    """Runs the AI agent for a single symbol and audits every attempt in agent_runs."""

    def __init__(
        self,
        settings: Settings,
        broker: PaperBroker,
        llm_provider: LLMProvider,
        context_collector: Optional[SafeContextCollector] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
    ) -> None:
        self._settings = settings
        self._broker = broker
        self._llm = llm_provider
        self._context_collector = context_collector or SafeContextCollector()
        self._sleep_fn = sleep_fn or time.sleep
        self._degraded_models: Set[str] = set()

    @property
    def degraded_models(self) -> FrozenSet[str]:
        return frozenset(self._degraded_models)

    def reset_cycle_state(self) -> None:
        """Reset per-cycle degraded models so the next cycle retries the full chain."""
        self._degraded_models.clear()

    def pause_between_symbols(self) -> None:
        """Wait configured delay between consecutive symbol LLM calls."""
        if self._settings.llm_symbol_delay_seconds > 0:
            self._sleep_fn(self._settings.llm_symbol_delay_seconds)

    def count_daily_llm_calls(
        self, session: Session, now: Optional[datetime] = None
    ) -> int:
        """Count effective LLM calls (non-SKIPPED agent_runs) in the current UTC day."""
        eval_now = _ensure_utc(now or _utcnow())
        day_start = datetime(
            eval_now.year, eval_now.month, eval_now.day, tzinfo=timezone.utc
        )
        day_end = day_start + timedelta(days=1)
        count = session.scalar(
            select(func.count(AgentRunRow.id)).where(
                AgentRunRow.status != "SKIPPED",
                AgentRunRow.created_at >= day_start,
                AgentRunRow.created_at < day_end,
            )
        )
        return int(count or 0)

    @property
    def provider_name(self) -> str:
        return self._llm.provider_name

    @property
    def model_name(self) -> str:
        return self._llm.model_name

    def build_input_context(
        self,
        symbol: str,
        timeframe: str,
        ticker: TickerQuote,
        indicators: IndicatorSnapshot,
        position_view: Optional[OpenPositionView],
        bot_config: BotConfigRow,
        trigger_source: str = "scheduled",
        trigger_reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Build isolated quantitative + sanitized context payload (zero secrets/tools)."""
        untrusted_news = self._context_collector.collect(symbol)
        position_payload: Optional[Dict[str, Any]] = None
        if position_view is not None:
            position_payload = {
                "quantity": str(position_view.quantity),
                "entry_price": str(position_view.entry_price),
                "current_price": str(position_view.current_price),
                "unrealized_pnl_quote": str(position_view.unrealized_pnl_quote),
                "stop_loss_price": (
                    str(position_view.stop_loss_price)
                    if position_view.stop_loss_price is not None
                    else None
                ),
                "take_profit_price": (
                    str(position_view.take_profit_price)
                    if position_view.take_profit_price is not None
                    else None
                ),
            }

        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "market": {
                "bid": str(ticker.bid),
                "ask": str(ticker.ask),
                "last": str(ticker.last),
            },
            "indicators": {
                "ema_20": (
                    str(indicators.ema_20) if indicators.ema_20 is not None else None
                ),
                "ema_50": (
                    str(indicators.ema_50) if indicators.ema_50 is not None else None
                ),
                "rsi_14": (
                    str(indicators.rsi_14) if indicators.rsi_14 is not None else None
                ),
                "atr_14": (
                    str(indicators.atr_14) if indicators.atr_14 is not None else None
                ),
            },
            "open_position": position_payload,
            "risk_limits": {
                "market_type": "SPOT",
                "max_position_size_pct": str(bot_config.max_position_size_pct),
                "min_stop_loss_pct": str(bot_config.min_stop_loss_pct),
                "max_stop_loss_pct": str(bot_config.max_stop_loss_pct),
                "min_risk_reward_ratio": str(bot_config.min_risk_reward_ratio),
                "min_confidence": str(bot_config.min_confidence),
                "execution_mode": bot_config.execution_mode,
            },
            "trigger": {
                "source": trigger_source,
                "reason": trigger_reason,
            },
            "external_context": untrusted_news,
        }

    def run_for_symbol(
        self,
        session: Session,
        symbol: str,
        timeframe: str,
        ticker: TickerQuote,
        indicators: IndicatorSnapshot,
        market_data: Optional[MarketDataProvider] = None,
        now: Optional[datetime] = None,
        degraded_models: Optional[Set[str]] = None,
        allowed_symbols: Optional[Collection[str]] = None,
        trigger_source: str = "scheduled",
        trigger_reason: Optional[str] = None,
    ) -> AgentRunOutcome:
        """Invoke LLMProvider, strictly validate JSON, log AgentRunRow, and route through RiskEngine."""
        eval_now = _ensure_utc(now or _utcnow())
        bot_config = ensure_bot_config(session, self._settings)

        used_daily_calls = self.count_daily_llm_calls(session, now=eval_now)
        if used_daily_calls >= self._settings.max_daily_llm_calls:
            skip_msg = (
                f"Skipped: daily LLM call limit reached "
                f"({used_daily_calls}/{self._settings.max_daily_llm_calls} UTC)."
            )
            run_row = AgentRunRow(
                symbol=symbol,
                timeframe=timeframe,
                provider=self._llm.provider_name,
                model_name=self._llm.model_name,
                status="SKIPPED",
                latency_ms=0,
                input_context_json={
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "daily_llm_calls": used_daily_calls,
                    "max_daily_llm_calls": self._settings.max_daily_llm_calls,
                    "trigger": {
                        "source": trigger_source,
                        "reason": trigger_reason,
                    },
                },
                raw_output_text=None,
                error_message=skip_msg,
                signal_id=None,
                created_at=eval_now,
            )
            session.add(run_row)
            session.flush()
            return AgentRunOutcome(
                agent_run_id=run_row.id,
                symbol=symbol,
                timeframe=timeframe,
                provider=run_row.provider,
                model_name=run_row.model_name,
                status=run_row.status,
                latency_ms=0,
                error_message=run_row.error_message,
            )

        positions = self._broker.get_open_positions(
            tickers={symbol: ticker}, session=session
        )
        symbol_position = next((p for p in positions if p.symbol == symbol), None)

        input_context = self.build_input_context(
            symbol=symbol,
            timeframe=timeframe,
            ticker=ticker,
            indicators=indicators,
            position_view=symbol_position,
            bot_config=bot_config,
            trigger_source=trigger_source,
            trigger_reason=trigger_reason,
        )

        active_degraded = (
            degraded_models if degraded_models is not None else self._degraded_models
        )
        validation_failed_models: Set[str] = set()
        retried_validation_models: Set[str] = set()
        model_chain = self._llm.model_chain or (self._llm.model_name,)
        max_validation_rounds = max(2, len(model_chain) * 2)
        start = time.monotonic()

        llm_response = None
        parsed_output = None
        last_validation_error: Optional[Exception] = None

        for _ in range(max_validation_rounds):
            attempt_skip_models = set(active_degraded) | validation_failed_models
            round_start = time.monotonic()
            try:
                llm_response = self._llm.generate_signal_with_skips(
                    SYSTEM_PROMPT,
                    input_context,
                    skip_models=attempt_skip_models,
                )
                if llm_response.degraded_models:
                    active_degraded.update(llm_response.degraded_models)
            except LLMProviderError as exc:
                if exc.degraded_models:
                    active_degraded.update(exc.degraded_models)
                latency_ms = max(0, int((time.monotonic() - start) * 1000))
                failed_model = exc.model_name or self._llm.model_name
                run_row = AgentRunRow(
                    symbol=symbol,
                    timeframe=timeframe,
                    provider=self._llm.provider_name,
                    model_name=failed_model,
                    status="PROVIDER_ERROR",
                    latency_ms=latency_ms,
                    input_context_json=input_context,
                    raw_output_text=None,
                    error_message=str(exc),
                    signal_id=None,
                    created_at=eval_now,
                )
                session.add(run_row)
                session.flush()
                return AgentRunOutcome(
                    agent_run_id=run_row.id,
                    symbol=symbol,
                    timeframe=timeframe,
                    provider=run_row.provider,
                    model_name=run_row.model_name,
                    status=run_row.status,
                    latency_ms=run_row.latency_ms,
                    error_message=run_row.error_message,
                    error_status_code=exc.status_code,
                )

            try:
                parsed_output = parse_agent_output_json(
                    llm_response.raw_text,
                    expected_symbol=symbol,
                    expected_timeframe=timeframe,
                )
                break
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                last_validation_error = exc
                raw_excerpt = (llm_response.raw_text or "")[:300].replace("\n", " ")
                finish_label = llm_response.finish_reason or "UNKNOWN"
                logger.warning(
                    "Agent JSON validation failed: symbol=%s model=%s finish_reason=%s error=%s raw_excerpt=%r",
                    symbol,
                    llm_response.model_name,
                    finish_label,
                    exc,
                    raw_excerpt,
                )

                used_model = llm_response.model_name
                round_elapsed = time.monotonic() - round_start
                budget_half = self._settings.llm_model_budget_seconds * 0.5
                if (
                    used_model not in retried_validation_models
                    and round_elapsed < budget_half
                ):
                    retried_validation_models.add(used_model)
                    logger.warning(
                        "Retrying symbol=%s once on model=%s after VALIDATION_ERROR (finish_reason=%s)",
                        symbol,
                        used_model,
                        finish_label,
                    )
                    if self._llm.provider_name != "mock":
                        self._sleep_fn(1.0)
                    continue
                if round_elapsed >= budget_half and used_model not in retried_validation_models:
                    logger.warning(
                        "Skipping same-model VALIDATION_ERROR retry due to latency budget: symbol=%s model=%s elapsed=%.1fs budget_half=%.1fs",
                        symbol,
                        used_model,
                        round_elapsed,
                        budget_half,
                    )

                validation_failed_models.add(used_model)
                remaining_models = [
                    m
                    for m in model_chain
                    if m not in active_degraded and m not in validation_failed_models
                ]
                if remaining_models:
                    logger.warning(
                        "Failing over after persistent VALIDATION_ERROR: symbol=%s failed_model=%s next_model=%s",
                        symbol,
                        used_model,
                        remaining_models[0],
                    )
                    continue
                break

        assert llm_response is not None
        if parsed_output is None:
            assert last_validation_error is not None
            err_msg = str(last_validation_error)
            if llm_response.finish_reason:
                err_msg = f"{err_msg} [finish_reason={llm_response.finish_reason}]"
            total_latency_ms = max(
                llm_response.latency_ms,
                int((time.monotonic() - start) * 1000),
            )
            run_row = AgentRunRow(
                symbol=symbol,
                timeframe=timeframe,
                provider=llm_response.provider,
                model_name=llm_response.model_name,
                status="VALIDATION_ERROR",
                latency_ms=total_latency_ms,
                input_context_json=input_context,
                raw_output_text=llm_response.raw_text,
                error_message=err_msg,
                prompt_tokens=llm_response.prompt_tokens,
                output_tokens=llm_response.output_tokens,
                thoughts_tokens=llm_response.thoughts_tokens,
                total_tokens=llm_response.total_tokens,
                signal_id=None,
                created_at=eval_now,
            )
            session.add(run_row)
            session.flush()
            return AgentRunOutcome(
                agent_run_id=run_row.id,
                symbol=symbol,
                timeframe=timeframe,
                provider=run_row.provider,
                model_name=run_row.model_name,
                status=run_row.status,
                latency_ms=run_row.latency_ms,
                prompt_tokens=run_row.prompt_tokens,
                output_tokens=run_row.output_tokens,
                thoughts_tokens=run_row.thoughts_tokens,
                total_tokens=run_row.total_tokens,
                error_message=run_row.error_message,
            )

        trade_signal = parsed_output.to_trade_signal()
        try:
            signal_row, _, execution_result, _ = submit_paper_signal(
                session=session,
                settings=self._settings,
                broker=self._broker,
                signal=trade_signal,
                market_data=market_data,
                ticker=ticker,
                auto_execute=False,
                model_name=llm_response.model_name,
                now=eval_now,
                allowed_symbols=allowed_symbols,
            )
        except (SignalPersistenceValidationError, IntegrityError) as exc:
            session.rollback()
            logger.warning(
                "Signal persistence validation error: symbol=%s model=%s action=%s "
                "stop_loss_pct=%r take_profit_pct=%r position_size_pct=%r error=%s",
                symbol,
                llm_response.model_name,
                trade_signal.action,
                trade_signal.stop_loss_pct,
                trade_signal.take_profit_pct,
                trade_signal.position_size_pct,
                exc,
            )
            run_row = AgentRunRow(
                symbol=symbol,
                timeframe=timeframe,
                provider=llm_response.provider,
                model_name=llm_response.model_name,
                status="VALIDATION_ERROR",
                latency_ms=max(
                    llm_response.latency_ms,
                    int((time.monotonic() - start) * 1000),
                ),
                input_context_json=input_context,
                raw_output_text=llm_response.raw_text,
                error_message=str(exc),
                prompt_tokens=llm_response.prompt_tokens,
                output_tokens=llm_response.output_tokens,
                thoughts_tokens=llm_response.thoughts_tokens,
                total_tokens=llm_response.total_tokens,
                signal_id=None,
                created_at=eval_now,
            )
            session.add(run_row)
            session.flush()
            return AgentRunOutcome(
                agent_run_id=run_row.id,
                symbol=symbol,
                timeframe=timeframe,
                provider=run_row.provider,
                model_name=run_row.model_name,
                status=run_row.status,
                latency_ms=run_row.latency_ms,
                prompt_tokens=run_row.prompt_tokens,
                output_tokens=run_row.output_tokens,
                thoughts_tokens=run_row.thoughts_tokens,
                total_tokens=run_row.total_tokens,
                error_message=run_row.error_message,
            )

        run_row = AgentRunRow(
            symbol=symbol,
            timeframe=timeframe,
            provider=llm_response.provider,
            model_name=llm_response.model_name,
            status="SUCCESS",
            latency_ms=llm_response.latency_ms,
            input_context_json=input_context,
            raw_output_text=llm_response.raw_text,
            error_message=None,
            prompt_tokens=llm_response.prompt_tokens,
            output_tokens=llm_response.output_tokens,
            thoughts_tokens=llm_response.thoughts_tokens,
            total_tokens=llm_response.total_tokens,
            signal_id=signal_row.id,
            created_at=eval_now,
        )
        session.add(run_row)
        session.flush()

        return AgentRunOutcome(
            agent_run_id=run_row.id,
            symbol=symbol,
            timeframe=timeframe,
            provider=run_row.provider,
            model_name=run_row.model_name,
            status=run_row.status,
            latency_ms=run_row.latency_ms,
            prompt_tokens=run_row.prompt_tokens,
            output_tokens=run_row.output_tokens,
            thoughts_tokens=run_row.thoughts_tokens,
            total_tokens=run_row.total_tokens,
            signal_id=signal_row.id,
            signal_status=signal_row.status,
            error_message=None,
            execution_result=execution_result,
            signal_reasoning=signal_row.rationale,
        )
