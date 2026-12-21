"""FastAPI entrypoint for AIAgentCripto backend (Phase 3)."""

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, AsyncIterator, Dict, List, Literal, Optional

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.agent.context import ExternalContextProvider, SafeContextCollector
from app.agent.providers import LLMProvider, build_llm_provider
from app.agent.runner import TradingAgentRunner
from app.auth import require_api_auth
from app.config import Settings, load_settings
from app.db.models import (
    AgentRunRow,
    OrderRow,
    PaperPositionRow,
    PortfolioSnapshotRow,
    SignalRow,
)
from app.db.session import create_db_engine, create_session_factory, ensure_bot_config
from app.execution.base import (
    BalanceSnapshot,
    ExecutionResult,
    OpenPositionView,
    PositionAlreadyClosedError,
    PositionNotFoundError,
    UtcDateTime,
)
from app.execution.paper_broker import PaperBroker
from app.market_data import MarketDataProvider, TickerQuote
from app.models import PortfolioState, RiskConfig, RiskDecision, TradeSignal, _normalize_symbol
from app.risk_engine import RiskEngine, compute_sl_cooldown_remaining
from app.scheduler import AnalysisCycleResult, MonitorCycleResult, TradingScheduler
from app.services.telegram_notifier import TelegramNotifier, notify_execution_result
from app.services.trading_service import (
    SignalNotFoundError,
    SignalStateConflictError,
    approve_signal,
    bot_config_to_risk_config,
    build_monthly_pnl_calendar,
    build_portfolio_analytics,
    compute_daily_realized_pnl,
    get_last_stop_loss_timestamps,
    reject_signal,
    submit_paper_signal,
)


class RiskEvaluationRequest(BaseModel):
    """Request payload for deterministic signal risk evaluation."""

    model_config = ConfigDict(extra="forbid")

    signal: TradeSignal
    portfolio: PortfolioState
    config: Optional[RiskConfig] = None


class ConfigResponse(BaseModel):
    """Public-safe runtime configuration exposed to authenticated control-plane clients."""

    trading_mode: Literal["PAPER", "TESTNET"]
    market_type: Literal["SPOT"]
    exchange_id: str
    kill_switch: bool
    kill_switch_reason: Optional[str] = None
    pause_new_entries: bool = False
    cycle_running: bool = False
    risk_config: RiskConfig


class KillSwitchRequest(BaseModel):
    """Toggle kill_switch state in bot_config."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool
    reason: Optional[str] = None


class ConfigUpdateRequest(BaseModel):
    """Editable bot_config parameters updated from Flutter Settings / API."""

    model_config = ConfigDict(extra="forbid")

    pair_whitelist: Optional[List[str]] = None
    execution_mode: Optional[Literal["COPILOT", "AUTONOMOUS"]] = None
    universe_mode: Optional[Literal["WHITELIST", "DYNAMIC_SCANNER"]] = None
    max_open_positions: Optional[int] = Field(default=None, ge=1, le=20)
    sl_cooldown_hours: Optional[int] = Field(default=None, ge=0, le=168)
    scanner_max_candidates: Optional[int] = Field(default=None, ge=1, le=20)
    scanner_min_volume_usdt: Optional[Decimal] = Field(default=None, gt=Decimal("0"))

    @field_validator("pair_whitelist")
    @classmethod
    def validate_pair_whitelist(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        normalized: List[str] = []
        seen = set()
        for raw in value:
            sym = _normalize_symbol(raw)
            base, quote = sym.split("/")
            if ":" in sym or quote != "USDT" or not base:
                raise ValueError(
                    f"Invalid Spot USDT pair '{raw}'. Expected format like 'BTC/USDT'."
                )
            if sym not in seen:
                seen.add(sym)
                normalized.append(sym)
        if not normalized:
            raise ValueError("pair_whitelist must contain at least one Spot USDT pair.")
        return normalized

    @field_validator("execution_mode", mode="before")
    @classmethod
    def normalize_execution_mode(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return str(value).strip().upper()

    @field_validator("universe_mode", mode="before")
    @classmethod
    def normalize_universe_mode(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return str(value).strip().upper()


class SnapshotView(BaseModel):
    """Serialized latest portfolio snapshot."""

    id: str
    trading_mode: str
    quote_currency: str
    total_equity_quote: Decimal
    available_quote_balance: Decimal
    allocated_quote_value: Decimal
    daily_start_equity_quote: Decimal
    daily_pnl_quote: Decimal
    daily_drawdown_pct: Decimal
    snapshot_at: UtcDateTime


class PortfolioResponse(BaseModel):
    """Portfolio balances, open positions, and latest snapshot."""

    balance: BalanceSnapshot
    open_positions: List[OpenPositionView]
    latest_snapshot: Optional[SnapshotView] = None


class CalendarTradeView(BaseModel):
    """Lightweight closed trade entry inside a daily P&L calendar bucket."""

    symbol: str
    realized_pnl_quote: Decimal
    realized_pnl_pct: Decimal
    exit_reason: str
    closed_at: UtcDateTime


class CalendarDaySummaryView(BaseModel):
    """Aggregated realized P&L summary for one local calendar day."""

    date: str
    realized_pnl_quote: Decimal
    trade_count: int
    win_count: int
    loss_count: int
    trades: List[CalendarTradeView]


class PnlCalendarResponse(BaseModel):
    """Monthly realized P&L calendar aggregation response."""

    year: int
    month: int
    total_pnl_quote: Decimal
    total_trades: int
    win_count: int
    loss_count: int
    win_rate_pct: Decimal
    green_days: int
    red_days: int
    days: List[CalendarDaySummaryView]


class SignalView(BaseModel):
    """API representation of a persisted signal."""

    id: str
    symbol: str
    action: str
    timeframe: Optional[str] = None
    status: str
    risk_status: str
    confidence: Decimal
    entry_price: Optional[Decimal] = None
    reference_price: Optional[Decimal] = None
    stop_loss_price: Optional[Decimal] = None
    take_profit_price: Optional[Decimal] = None
    stop_loss_pct: Optional[Decimal] = None
    take_profit_pct: Optional[Decimal] = None
    requested_size_pct: Optional[Decimal] = None
    requested_notional_quote: Optional[Decimal] = None
    reasoning: str
    rejection_reason: Optional[str] = None
    risk_rejection_reasons: List[str]
    expires_at: Optional[UtcDateTime] = None
    evaluated_at: Optional[UtcDateTime] = None
    decided_at: Optional[UtcDateTime] = None
    created_at: UtcDateTime


class PaginatedSignalsResponse(BaseModel):
    """Paginated list of trading signals."""

    items: List[SignalView]
    total: int
    limit: int
    offset: int


class OrderView(BaseModel):
    """API representation of a persisted Spot order."""

    id: str
    signal_id: Optional[str] = None
    trigger_source: str
    trading_mode: str
    market_type: str
    exchange_id: str
    client_order_id: str
    symbol: str
    side: str
    order_type: str
    status: str
    quantity: Decimal
    filled_quantity: Decimal
    average_fill_price: Optional[Decimal] = None
    stop_loss_price: Optional[Decimal] = None
    take_profit_price: Optional[Decimal] = None
    notional_quote: Decimal
    fee: Decimal
    fee_currency: Optional[str] = None
    realized_pnl_quote: Optional[Decimal] = None
    realized_pnl_pct: Optional[Decimal] = None
    filled_at: Optional[UtcDateTime] = None
    created_at: UtcDateTime


class PaginatedOrdersResponse(BaseModel):
    """Paginated list of Spot orders."""

    items: List[OrderView]
    total: int
    limit: int
    offset: int


class PaperExecuteSignalRequest(BaseModel):
    """Submit a signal through RiskEngine and PaperBroker (or Copilot queue)."""

    model_config = ConfigDict(extra="forbid")

    signal: TradeSignal
    ticker: Optional[TickerQuote] = None
    auto_execute: bool = False


class SignalActionRequest(BaseModel):
    """Optional parameters for Copilot approve/reject actions."""

    model_config = ConfigDict(extra="forbid")

    ticker: Optional[TickerQuote] = None
    reason: Optional[str] = None


class SignalActionResponse(BaseModel):
    """Result of signal submission or Copilot approve/reject transition."""

    signal: SignalView
    risk_decision: Optional[RiskDecision] = None
    execution: Optional[ExecutionResult] = None
    error: Optional[str] = None


class AgentRunCycleRequest(BaseModel):
    """Optional parameters for triggering a manual AI analysis cycle."""

    model_config = ConfigDict(extra="forbid")

    symbol: Optional[str] = None
    timeframe: Optional[str] = None


class AgentCycleTriggerResponse(BaseModel):
    """Immediate 202 Accepted response for async background analysis cycle."""

    status: Literal["started", "already_running"]


class AgentRunView(BaseModel):
    """API representation of one audited agent_runs record."""

    id: str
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
    input_context_json: Dict[str, Any]
    raw_output_text: Optional[str] = None
    error_message: Optional[str] = None
    signal_id: Optional[str] = None
    trigger_source: str = "scheduled"
    trigger_reason: Optional[str] = None
    signal_action: Optional[str] = None
    signal_status: Optional[str] = None
    created_at: UtcDateTime


class HybridTriggerStatusView(BaseModel):
    """Current in-memory status of the hybrid anomaly trigger detector."""

    enabled: bool
    triggers_used_today: int
    max_triggers_per_day: int
    price_change_pct_threshold: float
    window_minutes: int
    cooldown_minutes: int
    last_trigger_at: Optional[UtcDateTime] = None
    last_trigger_symbol: Optional[str] = None
    last_trigger_reason: Optional[str] = None


class SlCooldownStatusView(BaseModel):
    """Active Stop-Loss cooldown entry for a symbol without an open position."""

    symbol: str
    remaining_seconds: int
    expires_at: UtcDateTime


class AgentStatusResponse(BaseModel):
    """Snapshot of hybrid trigger quota and active Stop-Loss cooldowns."""

    hybrid_trigger: HybridTriggerStatusView
    sl_cooldowns: List[SlCooldownStatusView]


class PauseControlRequest(BaseModel):
    """Toggle pause_new_entries (blocks BUY entries while SL/TP monitor stays active)."""

    model_config = ConfigDict(extra="forbid")

    paused: bool


class PauseControlResponse(BaseModel):
    """Updated pause state for new entries."""

    pause_new_entries: bool
    trading_mode: str
    updated_at: UtcDateTime


class ManualClosePositionResponse(BaseModel):
    """Summary returned after manually closing one OPEN Spot position."""

    position_id: str
    symbol: str
    status: str
    close_reason: str
    order_id: str
    quantity: Decimal
    exit_price: Decimal
    fee: Decimal
    realized_pnl_quote: Decimal
    realized_pnl_pct: Optional[Decimal] = None
    closed_at: UtcDateTime
    balance: BalanceSnapshot


class RecentFailoverView(BaseModel):
    """Details of a recent LLM fallback execution in the last 24h."""

    primary_model: str
    fallback_model: str
    occurred_at: UtcDateTime


class SystemHealthSummaryResponse(BaseModel):
    """Compact backend health and telemetry strip payload."""

    trading_mode: str
    pause_new_entries: bool
    next_cycle_at: Optional[UtcDateTime] = None
    last_monitor_tick_at: Optional[UtcDateTime] = None
    last_monitor_age_seconds: Optional[int] = None
    active_llm_provider: str
    active_llm_model: str
    has_recent_failover: bool = False
    recent_failover: Optional[RecentFailoverView] = None


class SymbolAnalyticsView(BaseModel):
    """Realized performance metrics aggregated by trading pair."""

    symbol: str
    trade_count: int
    win_count: int
    loss_count: int
    win_rate_pct: Decimal
    total_pnl_quote: Decimal
    avg_pnl_quote: Decimal
    source: Literal["WHITELIST", "SCANNER"]


class SourceAnalyticsView(BaseModel):
    """Realized performance comparison for WHITELIST vs SCANNER positions."""

    source: Literal["WHITELIST", "SCANNER"]
    trade_count: int
    win_count: int
    loss_count: int
    win_rate_pct: Decimal
    total_pnl_quote: Decimal


class ExitReasonAnalyticsView(BaseModel):
    """Realized performance breakdown by close_reason."""

    reason: str
    trade_count: int
    win_count: int
    loss_count: int
    win_rate_pct: Decimal
    total_pnl_quote: Decimal


class PortfolioAnalyticsResponse(BaseModel):
    """Execution quality and performance analytics payload."""

    days: Optional[int] = None
    total_closed_trades: int
    win_count: int
    loss_count: int
    total_realized_pnl_quote: Decimal
    win_rate_pct: Decimal
    profit_factor: Optional[Decimal] = None
    total_fees_quote: Decimal
    avg_slippage_pct: Optional[Decimal] = None
    avg_slippage_bps: Optional[Decimal] = None
    by_symbol: List[SymbolAnalyticsView]
    by_source: List[SourceAnalyticsView]
    by_exit_reason: List[ExitReasonAnalyticsView]


class PaginatedAgentRunsResponse(BaseModel):
    """Paginated list of AI agent audit runs."""

    items: List[AgentRunView]
    total: int
    limit: int
    offset: int


class MonitorRunRequest(BaseModel):
    """Optional ticker overrides for manual monitor execution."""

    model_config = ConfigDict(extra="forbid")

    tickers: Optional[Dict[str, TickerQuote]] = None


class TelegramTestResponse(BaseModel):
    """Result of testing Telegram notification delivery."""

    enabled: bool
    sent: bool
    detail: str


def _to_signal_view(row: SignalRow) -> SignalView:
    return SignalView(
        id=row.id,
        symbol=row.symbol,
        action=row.action,
        timeframe=row.timeframe,
        status=row.status,
        risk_status=row.risk_status,
        confidence=Decimal(row.confidence),
        entry_price=Decimal(row.entry_price) if row.entry_price is not None else None,
        reference_price=(
            Decimal(row.reference_price) if row.reference_price is not None else None
        ),
        stop_loss_price=(
            Decimal(row.stop_loss_price) if row.stop_loss_price is not None else None
        ),
        take_profit_price=(
            Decimal(row.take_profit_price)
            if row.take_profit_price is not None
            else None
        ),
        stop_loss_pct=(
            Decimal(row.stop_loss_pct) if row.stop_loss_pct is not None else None
        ),
        take_profit_pct=(
            Decimal(row.take_profit_pct) if row.take_profit_pct is not None else None
        ),
        requested_size_pct=(
            Decimal(row.requested_size_pct)
            if row.requested_size_pct is not None
            else None
        ),
        requested_notional_quote=(
            Decimal(row.requested_notional_quote)
            if row.requested_notional_quote is not None
            else None
        ),
        reasoning=row.rationale,
        rejection_reason=row.rejection_reason,
        risk_rejection_reasons=list(row.risk_rejection_reasons or []),
        expires_at=row.expires_at,
        evaluated_at=row.evaluated_at,
        decided_at=row.decided_at,
        created_at=row.created_at,
    )


def _to_order_view(
    row: OrderRow,
    realized_pnl_quote: Optional[Decimal] = None,
    realized_pnl_pct: Optional[Decimal] = None,
) -> OrderView:
    return OrderView(
        id=row.id,
        signal_id=row.signal_id,
        trigger_source=row.trigger_source,
        trading_mode=row.trading_mode,
        market_type=row.market_type,
        exchange_id=row.exchange_id,
        client_order_id=row.client_order_id,
        symbol=row.symbol,
        side=row.side,
        order_type=row.order_type,
        status=row.status,
        quantity=Decimal(row.quantity),
        filled_quantity=Decimal(row.filled_quantity),
        average_fill_price=(
            Decimal(row.average_fill_price)
            if row.average_fill_price is not None
            else None
        ),
        stop_loss_price=(
            Decimal(row.stop_loss_price) if row.stop_loss_price is not None else None
        ),
        take_profit_price=(
            Decimal(row.take_profit_price)
            if row.take_profit_price is not None
            else None
        ),
        notional_quote=Decimal(row.notional_quote),
        fee=Decimal(row.fee),
        fee_currency=row.fee_currency,
        realized_pnl_quote=realized_pnl_quote,
        realized_pnl_pct=realized_pnl_pct,
        filled_at=row.filled_at,
        created_at=row.created_at,
    )


def _to_agent_run_view(
    row: AgentRunRow,
    signal_action: Optional[str] = None,
    signal_status: Optional[str] = None,
) -> AgentRunView:
    ctx = dict(row.input_context_json or {})
    raw_trigger = ctx.get("trigger")
    trigger_dict = raw_trigger if isinstance(raw_trigger, dict) else {}
    raw_source = trigger_dict.get("source")
    trigger_source = (
        raw_source.strip()
        if isinstance(raw_source, str) and raw_source.strip()
        else "scheduled"
    )
    raw_reason = trigger_dict.get("reason")
    trigger_reason = (
        raw_reason.strip()
        if isinstance(raw_reason, str) and raw_reason.strip()
        else None
    )
    return AgentRunView(
        id=row.id,
        symbol=row.symbol,
        timeframe=row.timeframe,
        provider=row.provider,
        model_name=row.model_name,
        status=row.status,
        latency_ms=row.latency_ms,
        prompt_tokens=row.prompt_tokens,
        output_tokens=row.output_tokens,
        thoughts_tokens=row.thoughts_tokens,
        total_tokens=row.total_tokens,
        input_context_json=ctx,
        raw_output_text=row.raw_output_text,
        error_message=row.error_message,
        signal_id=row.signal_id,
        trigger_source=trigger_source,
        trigger_reason=trigger_reason,
        signal_action=signal_action,
        signal_status=signal_status,
        created_at=row.created_at,
    )


def create_app(
    settings: Optional[Settings] = None,
    market_data_provider: Optional[MarketDataProvider] = None,
    llm_provider: Optional[LLMProvider] = None,
    context_provider: Optional[ExternalContextProvider] = None,
    telegram_notifier: Optional[TelegramNotifier] = None,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    app_settings = settings or load_settings()
    engine = create_db_engine(app_settings.database_url)
    session_factory = create_session_factory(engine)
    broker = PaperBroker(session_factory=session_factory, settings=app_settings)
    market_data = market_data_provider or MarketDataProvider(
        exchange_id=app_settings.exchange_id,
        whitelist_symbols=app_settings.pair_whitelist,
    )
    resolved_llm = llm_provider or build_llm_provider(app_settings)
    context_collector = SafeContextCollector(provider=context_provider)
    notifier = telegram_notifier or TelegramNotifier.from_settings(app_settings)
    agent_runner = TradingAgentRunner(
        settings=app_settings,
        broker=broker,
        llm_provider=resolved_llm,
        context_collector=context_collector,
    )
    scheduler = TradingScheduler(
        settings=app_settings,
        session_factory=session_factory,
        broker=broker,
        market_data=market_data,
        agent_runner=agent_runner,
        notifier=notifier,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if app_settings.scheduler_enabled:
            scheduler.start()
        if notifier.is_configured:
            live_execution_mode = app_settings.execution_mode
            try:
                with session_factory() as session:
                    bot_config = ensure_bot_config(session, app_settings)
                    session.commit()
                    live_execution_mode = bot_config.execution_mode
            except Exception:
                pass
            notifier.notify_startup(
                trading_mode=app_settings.trading_mode,
                execution_mode=live_execution_mode,
            )
        try:
            yield
        finally:
            scheduler.stop()

    fastapi_app = FastAPI(
        title="AIAgentCripto Backend",
        version="0.3.0",
        description="Spot-only AI crypto trading backend with deterministic risk engine, PaperBroker, and audited AI agent.",
        lifespan=lifespan,
    )
    fastapi_app.state.settings = app_settings
    fastapi_app.state.db_engine = engine
    fastapi_app.state.session_factory = session_factory
    fastapi_app.state.paper_broker = broker
    fastapi_app.state.market_data = market_data
    fastapi_app.state.agent_runner = agent_runner
    fastapi_app.state.scheduler = scheduler
    fastapi_app.state.telegram_notifier = notifier

    @fastapi_app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": detail},
            headers=getattr(exc, "headers", None),
        )

    @fastapi_app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(part) for part in first.get("loc", ()))
        msg = first.get("msg", "Invalid request payload.")
        detail = f"{loc}: {msg}" if loc else msg
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": detail},
        )

    @fastapi_app.get("/health")
    def health() -> Dict[str, Any]:
        live_kill_switch = app_settings.kill_switch
        live_pause_new_entries = False
        live_execution_mode = app_settings.execution_mode
        live_universe_mode = app_settings.universe_mode
        try:
            with session_factory() as session:
                bot_config = ensure_bot_config(session, app_settings)
                session.commit()
                live_kill_switch = bool(bot_config.kill_switch)
                live_pause_new_entries = bool(bot_config.pause_new_entries)
                live_execution_mode = bot_config.execution_mode
                live_universe_mode = bot_config.universe_mode
        except Exception:
            pass
        return {
            "status": "ok",
            "trading_mode": app_settings.trading_mode,
            "market_type": app_settings.market_type,
            "exchange_id": app_settings.exchange_id,
            "execution_mode": live_execution_mode,
            "universe_mode": live_universe_mode,
            "kill_switch": live_kill_switch,
            "pause_new_entries": live_pause_new_entries,
            "scheduler_enabled": app_settings.scheduler_enabled,
            "cycle_running": scheduler.is_analysis_running,
            "llm_provider": resolved_llm.provider_name,
            "database_dialect": engine.dialect.name,
        }

    def _to_config_response(bot_config: Any) -> ConfigResponse:
        return ConfigResponse(
            trading_mode=app_settings.trading_mode,
            market_type=app_settings.market_type,
            exchange_id=bot_config.exchange_id,
            kill_switch=bool(bot_config.kill_switch),
            kill_switch_reason=bot_config.kill_switch_reason,
            pause_new_entries=bool(bot_config.pause_new_entries),
            cycle_running=scheduler.is_analysis_running,
            risk_config=bot_config_to_risk_config(bot_config),
        )

    @fastapi_app.get(
        "/api/v1/config",
        response_model=ConfigResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def get_config() -> ConfigResponse:
        with session_factory() as session:
            bot_config = ensure_bot_config(session, app_settings)
            session.commit()
            return _to_config_response(bot_config)

    @fastapi_app.put(
        "/api/v1/config",
        response_model=ConfigResponse,
        dependencies=[Depends(require_api_auth)],
    )
    @fastapi_app.patch(
        "/api/v1/config",
        response_model=ConfigResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def update_config(payload: ConfigUpdateRequest) -> ConfigResponse:
        with session_factory() as session:
            bot_config = ensure_bot_config(session, app_settings)
            if payload.pair_whitelist is not None:
                bot_config.pair_whitelist = payload.pair_whitelist
                market_data.update_whitelist(payload.pair_whitelist)
            if payload.execution_mode is not None:
                bot_config.execution_mode = payload.execution_mode
            if payload.universe_mode is not None:
                bot_config.universe_mode = payload.universe_mode
            if payload.max_open_positions is not None:
                bot_config.max_open_positions = payload.max_open_positions
            if payload.sl_cooldown_hours is not None:
                bot_config.sl_cooldown_hours = payload.sl_cooldown_hours
            if payload.scanner_max_candidates is not None:
                bot_config.scanner_max_candidates = payload.scanner_max_candidates
            if payload.scanner_min_volume_usdt is not None:
                bot_config.scanner_min_volume_usdt = payload.scanner_min_volume_usdt
            bot_config.updated_by = "api_user"
            session.commit()
            session.refresh(bot_config)
            return _to_config_response(bot_config)

    @fastapi_app.post(
        "/api/v1/config/kill-switch",
        response_model=ConfigResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def set_kill_switch(payload: KillSwitchRequest) -> ConfigResponse:
        with session_factory() as session:
            bot_config = ensure_bot_config(session, app_settings)
            bot_config.kill_switch = payload.enabled
            if payload.enabled:
                bot_config.kill_switch_reason = (
                    payload.reason or "Manually activated via API."
                )
            else:
                bot_config.kill_switch_reason = payload.reason
                bot_config.kill_switch_triggered_at = None
            bot_config.updated_by = "api_user"
            session.commit()
            session.refresh(bot_config)
            return _to_config_response(bot_config)

    @fastapi_app.post(
        "/api/v1/risk/evaluate",
        response_model=RiskDecision,
        dependencies=[Depends(require_api_auth)],
    )
    def evaluate_risk(payload: RiskEvaluationRequest) -> RiskDecision:
        if payload.config is not None:
            risk_config = payload.config
        else:
            with session_factory() as session:
                bot_config = ensure_bot_config(session, app_settings)
                session.commit()
                risk_config = bot_config_to_risk_config(bot_config)
        return RiskEngine(risk_config).evaluate(payload.signal, payload.portfolio)

    @fastapi_app.get(
        "/api/v1/portfolio",
        response_model=PortfolioResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def get_portfolio(
        refresh_prices: bool = Query(default=False),
        tz_offset_minutes: int = Query(default=0, ge=-720, le=840),
    ) -> PortfolioResponse:
        with session_factory() as session:
            open_pos_syms = list(
                dict.fromkeys(
                    _normalize_symbol(sym)
                    for sym in session.scalars(
                        select(PaperPositionRow.symbol).where(
                            PaperPositionRow.status == "OPEN"
                        )
                    ).all()
                )
            )
            latest = session.scalars(
                select(PortfolioSnapshotRow)
                .order_by(PortfolioSnapshotRow.snapshot_at.desc())
                .limit(1)
            ).first()

            tickers: Dict[str, TickerQuote] = {}
            if open_pos_syms:
                tickers = market_data.get_latest_tickers_for_symbols(
                    open_pos_syms,
                    allow_dynamic_symbols=open_pos_syms,
                    max_age_seconds=8.0,
                    force_refresh=refresh_prices,
                )
                # Fallback to last persisted mark-to-market price from latest snapshot if unavailable.
                if latest is not None and isinstance(latest.positions, list):
                    missing_syms = [s for s in open_pos_syms if s not in tickers]
                    if missing_syms:
                        snap_prices: Dict[str, Decimal] = {}
                        for entry in latest.positions:
                            if not isinstance(entry, dict):
                                continue
                            raw_sym = entry.get("symbol")
                            raw_price = entry.get("current_price")
                            if not raw_sym or raw_price is None:
                                continue
                            try:
                                norm = _normalize_symbol(str(raw_sym))
                                px = Decimal(str(raw_price))
                                if px.is_finite() and px > Decimal("0"):
                                    snap_prices[norm] = px
                            except Exception:
                                continue
                        for sym in missing_syms:
                            px = snap_prices.get(sym)
                            if px is not None:
                                tickers[sym] = TickerQuote(
                                    symbol=sym, bid=px, ask=px, last=px
                                )

            balance = broker.get_balances(tickers=tickers, session=session)
            daily_realized_pnl = compute_daily_realized_pnl(
                session=session,
                tz_offset_minutes=tz_offset_minutes,
            )
            balance = balance.model_copy(
                update={
                    "daily_pnl_quote": daily_realized_pnl,
                    "daily_realized_pnl_quote": daily_realized_pnl,
                }
            )
            positions = broker.get_open_positions(tickers=tickers, session=session)
            session.commit()

            snapshot_view = (
                SnapshotView(
                    id=latest.id,
                    trading_mode=latest.trading_mode,
                    quote_currency=latest.quote_currency,
                    total_equity_quote=Decimal(latest.total_equity_quote),
                    available_quote_balance=Decimal(latest.available_quote_balance),
                    allocated_quote_value=Decimal(latest.allocated_quote_value),
                    daily_start_equity_quote=Decimal(latest.daily_start_equity_quote),
                    daily_pnl_quote=Decimal(latest.daily_pnl_quote),
                    daily_drawdown_pct=Decimal(latest.daily_drawdown_pct),
                    snapshot_at=latest.snapshot_at,
                )
                if latest is not None
                else None
            )
            return PortfolioResponse(
                balance=balance,
                open_positions=positions,
                latest_snapshot=snapshot_view,
            )

    @fastapi_app.get(
        "/api/v1/portfolio/pnl-calendar",
        response_model=PnlCalendarResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def get_portfolio_pnl_calendar(
        year: Optional[int] = Query(default=None, ge=2000, le=2100),
        month: Optional[int] = Query(default=None, ge=1, le=12),
        tz_offset_minutes: int = Query(default=0, ge=-720, le=840),
    ) -> PnlCalendarResponse:
        with session_factory() as session:
            payload = build_monthly_pnl_calendar(
                session=session,
                year=year,
                month=month,
                tz_offset_minutes=tz_offset_minutes,
            )
            session.commit()
            return PnlCalendarResponse(**payload)

    @fastapi_app.get(
        "/api/v1/signals",
        response_model=PaginatedSignalsResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def list_signals(
        limit: int = Query(default=20, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        status_filter: Optional[str] = Query(default=None, alias="status"),
        symbol: Optional[str] = Query(default=None),
    ) -> PaginatedSignalsResponse:
        with session_factory() as session:
            stmt = select(SignalRow)
            count_stmt = select(func.count(SignalRow.id))
            if status_filter:
                statuses = [
                    item.strip().upper()
                    for item in status_filter.split(",")
                    if item.strip()
                ]
                if len(statuses) == 1:
                    stmt = stmt.where(SignalRow.status == statuses[0])
                    count_stmt = count_stmt.where(SignalRow.status == statuses[0])
                elif len(statuses) > 1:
                    stmt = stmt.where(SignalRow.status.in_(statuses))
                    count_stmt = count_stmt.where(SignalRow.status.in_(statuses))
            if symbol:
                normalized_symbol = symbol.strip().upper()
                stmt = stmt.where(SignalRow.symbol == normalized_symbol)
                count_stmt = count_stmt.where(SignalRow.symbol == normalized_symbol)

            total = int(session.scalar(count_stmt) or 0)
            rows = list(
                session.scalars(
                    stmt.order_by(SignalRow.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                ).all()
            )
            return PaginatedSignalsResponse(
                items=[_to_signal_view(row) for row in rows],
                total=total,
                limit=limit,
                offset=offset,
            )

    @fastapi_app.post(
        "/api/v1/signals/{signal_id}/approve",
        response_model=SignalActionResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def approve_signal_endpoint(
        signal_id: str,
        payload: Optional[SignalActionRequest] = None,
    ) -> SignalActionResponse:
        ticker = payload.ticker if payload is not None else None
        with session_factory() as session:
            try:
                row, execution, exec_error = approve_signal(
                    session=session,
                    settings=app_settings,
                    broker=broker,
                    signal_id=signal_id,
                    market_data=market_data,
                    ticker=ticker,
                )
                session.commit()
                if execution is not None:
                    notify_execution_result(
                        notifier,
                        execution,
                        app_settings.trading_mode,
                        reason=row.rationale or "",
                    )
                return SignalActionResponse(
                    signal=_to_signal_view(row),
                    execution=execution,
                    error=exec_error,
                )
            except SignalNotFoundError as exc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
                ) from exc
            except SignalStateConflictError as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT, detail=str(exc)
                ) from exc

    @fastapi_app.post(
        "/api/v1/signals/{signal_id}/reject",
        response_model=SignalActionResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def reject_signal_endpoint(
        signal_id: str,
        payload: Optional[SignalActionRequest] = None,
    ) -> SignalActionResponse:
        reason = payload.reason if payload is not None else None
        with session_factory() as session:
            try:
                row = reject_signal(session=session, signal_id=signal_id, reason=reason)
                session.commit()
                return SignalActionResponse(signal=_to_signal_view(row))
            except SignalNotFoundError as exc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
                ) from exc
            except SignalStateConflictError as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT, detail=str(exc)
                ) from exc

    @fastapi_app.get(
        "/api/v1/orders",
        response_model=PaginatedOrdersResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def list_orders(
        limit: int = Query(default=20, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        symbol: Optional[str] = Query(default=None),
        status_filter: Optional[str] = Query(default=None, alias="status"),
    ) -> PaginatedOrdersResponse:
        with session_factory() as session:
            stmt = select(OrderRow)
            count_stmt = select(func.count(OrderRow.id))
            if symbol:
                normalized_symbol = symbol.strip().upper()
                stmt = stmt.where(OrderRow.symbol == normalized_symbol)
                count_stmt = count_stmt.where(OrderRow.symbol == normalized_symbol)
            if status_filter:
                normalized_status = status_filter.strip().upper()
                stmt = stmt.where(OrderRow.status == normalized_status)
                count_stmt = count_stmt.where(OrderRow.status == normalized_status)

            total = int(session.scalar(count_stmt) or 0)
            rows = list(
                session.scalars(
                    stmt.order_by(OrderRow.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                ).all()
            )
            sell_order_ids = [row.id for row in rows if row.side == "SELL"]
            pnl_by_order: Dict[str, Any] = {}
            if sell_order_ids:
                closed_rows = session.execute(
                    select(
                        PaperPositionRow.closed_order_id,
                        PaperPositionRow.realized_pnl_quote,
                        PaperPositionRow.cost_basis_quote,
                    ).where(
                        PaperPositionRow.status == "CLOSED",
                        PaperPositionRow.closed_order_id.in_(sell_order_ids),
                    )
                ).all()
                agg: Dict[str, List[Decimal]] = {}
                for closed_oid, raw_pnl, raw_cost in closed_rows:
                    if not closed_oid:
                        continue
                    entry = agg.setdefault(
                        closed_oid, [Decimal("0"), Decimal("0")]
                    )
                    if raw_pnl is not None:
                        entry[0] += Decimal(raw_pnl)
                    if raw_cost is not None:
                        entry[1] += Decimal(raw_cost)
                quant8 = Decimal("0.00000001")
                for oid, (sum_pnl, sum_cost) in agg.items():
                    pnl_q8 = sum_pnl.quantize(quant8)
                    pct_q8 = (
                        ((sum_pnl / sum_cost) * Decimal("100")).quantize(quant8)
                        if sum_cost > Decimal("0")
                        else None
                    )
                    pnl_by_order[oid] = (pnl_q8, pct_q8)
            return PaginatedOrdersResponse(
                items=[
                    _to_order_view(
                        row,
                        realized_pnl_quote=(
                            pnl_by_order[row.id][0] if row.id in pnl_by_order else None
                        ),
                        realized_pnl_pct=(
                            pnl_by_order[row.id][1] if row.id in pnl_by_order else None
                        ),
                    )
                    for row in rows
                ],
                total=total,
                limit=limit,
                offset=offset,
            )

    @fastapi_app.post(
        "/api/v1/paper/execute-signal",
        response_model=SignalActionResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def execute_paper_signal_endpoint(
        payload: PaperExecuteSignalRequest,
    ) -> SignalActionResponse:
        with session_factory() as session:
            row, decision, execution, exec_error = submit_paper_signal(
                session=session,
                settings=app_settings,
                broker=broker,
                signal=payload.signal,
                market_data=market_data,
                ticker=payload.ticker,
                auto_execute=payload.auto_execute,
            )
            session.commit()
            if execution is not None:
                notify_execution_result(
                    notifier,
                    execution,
                    app_settings.trading_mode,
                    reason=row.rationale or "",
                )
            return SignalActionResponse(
                signal=_to_signal_view(row),
                risk_decision=decision,
                execution=execution,
                error=exec_error,
            )

    @fastapi_app.post(
        "/api/v1/agent/run-cycle",
        status_code=status.HTTP_202_ACCEPTED,
        response_model=AgentCycleTriggerResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def run_agent_cycle_endpoint(
        background_tasks: BackgroundTasks,
        payload: Optional[AgentRunCycleRequest] = None,
    ) -> AgentCycleTriggerResponse:
        req_symbol = payload.symbol if payload is not None else None
        req_timeframe = payload.timeframe if payload is not None else None
        try:
            validated_symbol = scheduler.validate_analysis_symbol(req_symbol)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
            ) from exc

        if not scheduler.reserve_analysis_cycle():
            return AgentCycleTriggerResponse(status="already_running")

        try:
            background_tasks.add_task(
                scheduler.run_reserved_analysis_cycle,
                symbol=validated_symbol,
                timeframe=req_timeframe,
            )
        except Exception:
            scheduler.release_analysis_cycle()
            raise
        return AgentCycleTriggerResponse(status="started")

    @fastapi_app.get(
        "/api/v1/agent/runs",
        response_model=PaginatedAgentRunsResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def list_agent_runs(
        limit: int = Query(default=20, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        symbol: Optional[str] = Query(default=None),
        status_filter: Optional[str] = Query(default=None, alias="status"),
    ) -> PaginatedAgentRunsResponse:
        with session_factory() as session:
            stmt = select(AgentRunRow)
            count_stmt = select(func.count(AgentRunRow.id))
            if symbol:
                normalized_symbol = symbol.strip().upper()
                stmt = stmt.where(AgentRunRow.symbol == normalized_symbol)
                count_stmt = count_stmt.where(AgentRunRow.symbol == normalized_symbol)
            if status_filter:
                normalized_status = status_filter.strip().upper()
                stmt = stmt.where(AgentRunRow.status == normalized_status)
                count_stmt = count_stmt.where(AgentRunRow.status == normalized_status)

            total = int(session.scalar(count_stmt) or 0)
            rows = list(
                session.scalars(
                    stmt.order_by(AgentRunRow.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                ).all()
            )
            signal_ids = [row.signal_id for row in rows if row.signal_id]
            signal_meta: Dict[str, Any] = {}
            if signal_ids:
                meta_rows = session.execute(
                    select(SignalRow.id, SignalRow.action, SignalRow.status).where(
                        SignalRow.id.in_(signal_ids)
                    )
                ).all()
                signal_meta = {
                    sig_id: (action, sig_status)
                    for sig_id, action, sig_status in meta_rows
                }
            return PaginatedAgentRunsResponse(
                items=[
                    _to_agent_run_view(
                        row,
                        signal_action=signal_meta[row.signal_id][0]
                        if row.signal_id in signal_meta
                        else None,
                        signal_status=signal_meta[row.signal_id][1]
                        if row.signal_id in signal_meta
                        else None,
                    )
                    for row in rows
                ],
                total=total,
                limit=limit,
                offset=offset,
            )

    @fastapi_app.get(
        "/api/v1/agent/status",
        response_model=AgentStatusResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def get_agent_status() -> AgentStatusResponse:
        eval_now = datetime.now(timezone.utc)
        hybrid_data = scheduler.hybrid_trigger.get_status(now=eval_now)
        sl_cooldowns: List[SlCooldownStatusView] = []
        with session_factory() as session:
            bot_config = ensure_bot_config(session, app_settings)
            open_symbols = {
                _normalize_symbol(sym)
                for sym in session.scalars(
                    select(PaperPositionRow.symbol).where(
                        PaperPositionRow.status == "OPEN"
                    )
                ).all()
            }
            last_sl_map = get_last_stop_loss_timestamps(session)
            for sym in last_sl_map.keys():
                if _normalize_symbol(sym) in open_symbols:
                    continue
                remaining = compute_sl_cooldown_remaining(
                    symbol=sym,
                    last_stop_loss_timestamps=last_sl_map,
                    sl_cooldown_hours=bot_config.sl_cooldown_hours,
                    now=eval_now,
                )
                if remaining is not None:
                    rem_seconds = int(remaining.total_seconds())
                    if rem_seconds > 0:
                        sl_cooldowns.append(
                            SlCooldownStatusView(
                                symbol=sym,
                                remaining_seconds=rem_seconds,
                                expires_at=eval_now + remaining,
                            )
                        )
        sl_cooldowns.sort(key=lambda item: (item.remaining_seconds, item.symbol))
        return AgentStatusResponse(
            hybrid_trigger=HybridTriggerStatusView(**hybrid_data),
            sl_cooldowns=sl_cooldowns,
        )

    @fastapi_app.post(
        "/api/v1/controls/pause",
        response_model=PauseControlResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def set_pause_new_entries(payload: PauseControlRequest) -> PauseControlResponse:
        eval_now = datetime.now(timezone.utc)
        with session_factory() as session:
            bot_config = ensure_bot_config(session, app_settings)
            changed = bool(bot_config.pause_new_entries) != bool(payload.paused)
            bot_config.pause_new_entries = bool(payload.paused)
            bot_config.updated_by = "api_user"
            session.commit()
            session.refresh(bot_config)
            paused_state = bool(bot_config.pause_new_entries)
        if changed and notifier.is_configured:
            notifier.notify_pause_changed(
                paused=paused_state, trading_mode=app_settings.trading_mode
            )
        return PauseControlResponse(
            pause_new_entries=paused_state,
            trading_mode=app_settings.trading_mode,
            updated_at=eval_now,
        )

    @fastapi_app.post(
        "/api/v1/positions/{position_id}/close",
        response_model=ManualClosePositionResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def manual_close_position(position_id: str) -> ManualClosePositionResponse:
        acquired = scheduler.monitor_lock.acquire(timeout=5.0)
        if not acquired:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Another execution is currently in progress. Please retry.",
            )
        try:
            eval_now = datetime.now(timezone.utc)
            with session_factory() as session:
                pos = session.get(PaperPositionRow, position_id)
                if pos is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Position '{position_id}' not found.",
                    )
                if pos.status != "OPEN":
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Position '{position_id}' is already closed.",
                    )

                symbol = _normalize_symbol(pos.symbol)
                ticker: Optional[TickerQuote] = None
                fetched = market_data.get_latest_tickers_for_symbols(
                    [symbol],
                    allow_dynamic_symbols=[symbol],
                    max_age_seconds=0.0,
                    force_refresh=True,
                )
                ticker = fetched.get(symbol)
                if ticker is None:
                    latest_snap = session.scalars(
                        select(PortfolioSnapshotRow)
                        .order_by(PortfolioSnapshotRow.snapshot_at.desc())
                        .limit(1)
                    ).first()
                    if latest_snap is not None and isinstance(latest_snap.positions, list):
                        for entry in latest_snap.positions:
                            if not isinstance(entry, dict):
                                continue
                            raw_sym = entry.get("symbol")
                            raw_px = entry.get("current_price")
                            if raw_sym and raw_px is not None:
                                try:
                                    if _normalize_symbol(str(raw_sym)) == symbol:
                                        px = Decimal(str(raw_px))
                                        if px.is_finite() and px > Decimal("0"):
                                            ticker = TickerQuote(
                                                symbol=symbol, bid=px, ask=px, last=px
                                            )
                                            break
                                except Exception:
                                    continue
                if ticker is None:
                    fallback_px = Decimal(pos.entry_price)
                    ticker = TickerQuote(
                        symbol=symbol,
                        bid=fallback_px,
                        ask=fallback_px,
                        last=fallback_px,
                    )

                try:
                    result, balance = broker.close_position_by_id(
                        position_id=position_id,
                        ticker=ticker,
                        trigger_source="MANUAL",
                        close_reason="MANUAL",
                        session=session,
                        now=eval_now,
                    )
                except PositionNotFoundError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
                    ) from exc
                except PositionAlreadyClosedError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT, detail=str(exc)
                    ) from exc
                session.commit()

            if notifier.is_configured:
                notifier.notify_close(
                    symbol=result.symbol,
                    trigger="Fecho Manual",
                    exit_price=result.fill_price,
                    pnl_usdt=result.realized_pnl_quote,
                    pnl_pct=result.realized_pnl_pct,
                    trading_mode=app_settings.trading_mode,
                )

            return ManualClosePositionResponse(
                position_id=position_id,
                symbol=result.symbol,
                status="CLOSED",
                close_reason="MANUAL",
                order_id=result.order_id,
                quantity=result.quantity,
                exit_price=result.fill_price,
                fee=result.fee,
                realized_pnl_quote=result.realized_pnl_quote or Decimal("0"),
                realized_pnl_pct=result.realized_pnl_pct,
                closed_at=result.filled_at,
                balance=balance,
            )
        finally:
            scheduler.monitor_lock.release()

    @fastapi_app.get(
        "/api/v1/system/health-summary",
        response_model=SystemHealthSummaryResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def get_system_health_summary() -> SystemHealthSummaryResponse:
        eval_now = datetime.now(timezone.utc)
        cutoff_24h = eval_now - timedelta(hours=24)
        with session_factory() as session:
            bot_config = ensure_bot_config(session, app_settings)
            paused = bool(bot_config.pause_new_entries)

            recent_success_runs = list(
                session.scalars(
                    select(AgentRunRow)
                    .where(
                        AgentRunRow.status == "SUCCESS",
                        AgentRunRow.created_at >= cutoff_24h,
                    )
                    .order_by(AgentRunRow.created_at.desc())
                    .limit(20)
                ).all()
            )
            session.commit()

        active_provider = resolved_llm.provider_name
        active_model = app_settings.llm_model
        recent_failover: Optional[RecentFailoverView] = None
        if recent_success_runs:
            latest_ok = recent_success_runs[0]
            active_provider = latest_ok.provider or active_provider
            active_model = latest_ok.model_name or active_model
            for run in recent_success_runs:
                if run.model_name and run.model_name != app_settings.llm_model:
                    recent_failover = RecentFailoverView(
                        primary_model=app_settings.llm_model,
                        fallback_model=run.model_name,
                        occurred_at=run.created_at,
                    )
                    break

        last_tick = scheduler.last_monitor_tick_at
        last_age_seconds: Optional[int] = None
        if last_tick is not None:
            last_age_seconds = max(0, int((eval_now - last_tick).total_seconds()))

        next_cycle = (
            scheduler.next_regular_cycle_at
            if scheduler.is_running and not paused
            else None
        )

        return SystemHealthSummaryResponse(
            trading_mode=app_settings.trading_mode,
            pause_new_entries=paused,
            next_cycle_at=next_cycle,
            last_monitor_tick_at=last_tick,
            last_monitor_age_seconds=last_age_seconds,
            active_llm_provider=active_provider,
            active_llm_model=active_model,
            has_recent_failover=recent_failover is not None,
            recent_failover=recent_failover,
        )

    @fastapi_app.get(
        "/api/v1/portfolio/analytics",
        response_model=PortfolioAnalyticsResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def get_portfolio_analytics(
        days: Optional[int] = Query(default=None, ge=1, le=3650),
    ) -> PortfolioAnalyticsResponse:
        with session_factory() as session:
            payload = build_portfolio_analytics(
                session=session,
                settings=app_settings,
                days=days,
            )
            session.commit()
            return PortfolioAnalyticsResponse(**payload)

    @fastapi_app.post(
        "/api/v1/monitor/run",
        response_model=MonitorCycleResult,
        dependencies=[Depends(require_api_auth)],
    )
    def run_monitor_endpoint(
        payload: Optional[MonitorRunRequest] = None,
    ) -> MonitorCycleResult:
        tickers_override = payload.tickers if payload is not None else None
        return scheduler.run_monitor_cycle(tickers_override=tickers_override)

    @fastapi_app.post(
        "/api/v1/notifications/telegram/test",
        response_model=TelegramTestResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def test_telegram_notification() -> TelegramTestResponse:
        if not app_settings.telegram_enabled:
            return TelegramTestResponse(
                enabled=False,
                sent=False,
                detail="Telegram notifications are disabled (TELEGRAM_ENABLED=false).",
            )
        if not notifier.is_configured:
            return TelegramTestResponse(
                enabled=True,
                sent=False,
                detail="Telegram is enabled, but TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is missing.",
            )
        test_message = (
            f"🔔 <b>CAIA Teste Telegram</b>\n"
            f"• Modo ativo: <code>{app_settings.trading_mode}</code>"
        )
        sent = notifier.send(test_message)
        return TelegramTestResponse(
            enabled=True,
            sent=sent,
            detail=(
                "Test message sent successfully."
                if sent
                else "Failed to send Telegram test message. Check backend logs."
            ),
        )

    return fastapi_app


app = create_app()
