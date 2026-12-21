"""Transactional signal lifecycle, Copilot approve/reject/expire, and PaperBroker orchestration."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import logging
from typing import Any, Collection, Dict, List, Literal, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

logger = logging.getLogger("uvicorn.error")

from app.config import Settings
from app.db.models import BotConfigRow, OrderRow, PaperPositionRow, SignalRow
from app.db.session import ensure_bot_config
from app.execution.base import BrokerExecutionError, ExecutionResult, OrderRequest
from app.execution.paper_broker import PaperBroker
from app.market_data import MarketDataProvider, TickerQuote
from app.models import (
    PortfolioState,
    RiskConfig,
    RiskDecision,
    RiskViolationCode,
    SignalStatus,
    TradeSignal,
    _normalize_symbol,
)
from app.risk_engine import RiskEngine

_QUANT_8 = Decimal("0.00000001")


def _q8(value: Decimal) -> Decimal:
    return value.quantize(_QUANT_8, rounding=ROUND_HALF_UP)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class SignalNotFoundError(Exception):
    """Raised when a requested signal_id does not exist."""


class SignalStateConflictError(Exception):
    """Raised when a signal cannot transition from its current status."""


class SignalExpiredError(SignalStateConflictError):
    """Raised when a PENDING_APPROVAL signal has passed its TTL."""


class SignalPriceDriftError(SignalExpiredError):
    """Raised when market price drifted beyond max_approval_price_drift_pct."""


class SignalPersistenceValidationError(ValueError):
    """Raised when a signal violates any SQLite signals table CHECK constraint."""


_VALID_SIGNAL_ACTIONS = ("BUY", "SELL", "HOLD")
_VALID_TRADING_MODES = ("PAPER", "TESTNET", "LIVE")
_VALID_RISK_STATUSES = ("PENDING", "APPROVED", "REJECTED")
_VALID_SIGNAL_STATUSES = tuple(s.value for s in SignalStatus)


def _validate_signal_row_constraints(signal_row: SignalRow) -> None:
    """Mirror every CHECK constraint on the signals table before INSERT/flush."""
    violations = []

    if signal_row.action not in _VALID_SIGNAL_ACTIONS:
        violations.append(f"action={signal_row.action!r} not in {_VALID_SIGNAL_ACTIONS}")
    if signal_row.market_type != "SPOT":
        violations.append(f"market_type={signal_row.market_type!r} != 'SPOT'")
    if signal_row.trading_mode not in _VALID_TRADING_MODES:
        violations.append(
            f"trading_mode={signal_row.trading_mode!r} not in {_VALID_TRADING_MODES}"
        )

    conf = Decimal(signal_row.confidence) if signal_row.confidence is not None else None
    if conf is None or not conf.is_finite() or conf < Decimal("0") or conf > Decimal("1"):
        violations.append(f"confidence={signal_row.confidence!r} violates [0, 1]")

    for col_name in (
        "entry_price",
        "reference_price",
        "stop_loss_price",
        "take_profit_price",
        "requested_notional_quote",
    ):
        val = getattr(signal_row, col_name)
        if val is not None:
            dec = Decimal(val)
            if not dec.is_finite() or dec <= Decimal("0"):
                violations.append(f"{col_name}={val!r} violates > 0")

    if signal_row.stop_loss_pct is not None:
        sl = Decimal(signal_row.stop_loss_pct)
        if not sl.is_finite() or sl <= Decimal("0") or sl >= Decimal("1"):
            violations.append(
                f"stop_loss_pct={signal_row.stop_loss_pct!r} violates (0, 1)"
            )

    if signal_row.take_profit_pct is not None:
        tp = Decimal(signal_row.take_profit_pct)
        if not tp.is_finite() or tp <= Decimal("0"):
            violations.append(
                f"take_profit_pct={signal_row.take_profit_pct!r} violates > 0"
            )

    if signal_row.requested_size_pct is not None:
        sz = Decimal(signal_row.requested_size_pct)
        if not sz.is_finite() or sz <= Decimal("0") or sz > Decimal("1"):
            violations.append(
                f"requested_size_pct={signal_row.requested_size_pct!r} violates (0, 1]"
            )

    if signal_row.risk_status not in _VALID_RISK_STATUSES:
        violations.append(
            f"risk_status={signal_row.risk_status!r} not in {_VALID_RISK_STATUSES}"
        )
    if signal_row.status not in _VALID_SIGNAL_STATUSES:
        violations.append(
            f"status={signal_row.status!r} not in {_VALID_SIGNAL_STATUSES}"
        )

    if violations:
        detail = "; ".join(violations)
        logger.warning(
            "Pre-insert signals constraint check rejected symbol=%s action=%s model=%s: %s",
            signal_row.symbol,
            signal_row.action,
            signal_row.model_name or "unknown",
            detail,
        )
        raise SignalPersistenceValidationError(
            f"Signal violates signals table CHECK constraints: {detail}"
        )


def expire_stale_signals(
    session: Session, now: Optional[datetime] = None
) -> int:
    """Expire all PENDING_APPROVAL signals whose expires_at timestamp has passed."""
    eval_now = _ensure_utc(now or _utcnow())
    pending = list(
        session.scalars(
            select(SignalRow).where(
                SignalRow.status == SignalStatus.PENDING_APPROVAL.value,
                SignalRow.expires_at.is_not(None),
            )
        ).all()
    )
    expired_count = 0
    for row in pending:
        if row.expires_at is not None and eval_now > _ensure_utc(row.expires_at):
            row.status = SignalStatus.EXPIRED.value
            row.rejection_reason = "Signal TTL expired during monitor cycle."
            row.decided_at = eval_now
            expired_count += 1
    if expired_count > 0:
        session.flush()
    return expired_count


def bot_config_to_risk_config(row: BotConfigRow) -> RiskConfig:
    """Convert persisted BotConfigRow into a deterministic RiskConfig."""
    return RiskConfig(
        pair_whitelist=frozenset(row.pair_whitelist),
        max_position_size_pct=Decimal(row.max_position_size_pct),
        max_position_size_quote=(
            Decimal(row.max_position_size_quote)
            if row.max_position_size_quote is not None
            else None
        ),
        max_open_positions=row.max_open_positions,
        require_stop_loss=bool(row.require_stop_loss),
        min_stop_loss_pct=Decimal(row.min_stop_loss_pct),
        max_stop_loss_pct=Decimal(row.max_stop_loss_pct),
        min_risk_reward_ratio=Decimal(row.min_risk_reward_ratio),
        max_daily_drawdown_pct=Decimal(row.max_daily_drawdown_pct),
        symbol_cooldown_minutes=row.symbol_cooldown_minutes,
        min_confidence=Decimal(row.min_confidence),
        execution_mode=row.execution_mode,  # type: ignore[arg-type]
        signal_ttl_minutes=row.signal_ttl_minutes,
        sl_cooldown_hours=row.sl_cooldown_hours,
        universe_mode=row.universe_mode,  # type: ignore[arg-type]
        scanner_max_candidates=row.scanner_max_candidates,
        scanner_min_volume_usdt=Decimal(row.scanner_min_volume_usdt),
        kill_switch=bool(row.kill_switch),
    )


def get_last_stop_loss_timestamps(session: Session) -> Dict[str, datetime]:
    """Fetch latest UTC STOP_LOSS timestamp per normalized symbol from orders and closed positions."""
    last_stop_loss_timestamps: Dict[str, datetime] = {}
    sl_orders = session.execute(
        select(
            OrderRow.symbol,
            func.max(func.coalesce(OrderRow.filled_at, OrderRow.created_at)),
        )
        .where(
            OrderRow.status == "FILLED",
            OrderRow.trigger_source == "STOP_LOSS",
        )
        .group_by(OrderRow.symbol)
    ).all()
    for symbol, ts in sl_orders:
        if ts is not None:
            norm = _normalize_symbol(symbol)
            utc_ts = _ensure_utc(ts)
            existing = last_stop_loss_timestamps.get(norm)
            if existing is None or utc_ts > existing:
                last_stop_loss_timestamps[norm] = utc_ts

    sl_positions = session.execute(
        select(
            PaperPositionRow.symbol,
            func.max(func.coalesce(PaperPositionRow.closed_at, PaperPositionRow.updated_at)),
        )
        .where(
            PaperPositionRow.status == "CLOSED",
            PaperPositionRow.close_reason == "STOP_LOSS",
        )
        .group_by(PaperPositionRow.symbol)
    ).all()
    for symbol, ts in sl_positions:
        if ts is not None:
            norm = _normalize_symbol(symbol)
            utc_ts = _ensure_utc(ts)
            existing = last_stop_loss_timestamps.get(norm)
            if existing is None or utc_ts > existing:
                last_stop_loss_timestamps[norm] = utc_ts

    return last_stop_loss_timestamps


def build_portfolio_state(
    session: Session,
    broker: PaperBroker,
    tickers: Optional[Dict[str, TickerQuote]] = None,
) -> PortfolioState:
    """Build RiskEngine PortfolioState from PaperBroker balances, positions, and orders."""
    balance = broker.get_balances(tickers=tickers, session=session)
    positions = broker.get_open_positions(tickers=tickers, session=session)

    open_positions_quote: Dict[str, Decimal] = {}
    for pos in positions:
        open_positions_quote[pos.symbol] = (
            open_positions_quote.get(pos.symbol, Decimal("0")) + pos.market_value_quote
        )

    last_orders = session.execute(
        select(
            OrderRow.symbol,
            func.max(func.coalesce(OrderRow.filled_at, OrderRow.created_at)),
        )
        .where(OrderRow.status == "FILLED")
        .group_by(OrderRow.symbol)
    ).all()

    last_order_timestamps: Dict[str, datetime] = {}
    for symbol, ts in last_orders:
        if ts is not None:
            last_order_timestamps[symbol] = _ensure_utc(ts)

    last_stop_loss_timestamps = get_last_stop_loss_timestamps(session)

    return PortfolioState(
        total_equity_quote=balance.total_equity_quote,
        available_quote_balance=balance.available_quote_balance,
        daily_start_equity_quote=balance.daily_start_equity_quote,
        open_positions_quote=open_positions_quote,
        open_positions_count=len(open_positions_quote),
        last_order_timestamps=last_order_timestamps,
        last_stop_loss_timestamps=last_stop_loss_timestamps,
    )


def _resolve_ticker(
    symbol: str,
    explicit_ticker: Optional[TickerQuote],
    market_data: Optional[MarketDataProvider],
    fallback_price: Optional[Decimal] = None,
    allow_dynamic: bool = False,
) -> Optional[TickerQuote]:
    if explicit_ticker is not None:
        if explicit_ticker.symbol != symbol:
            raise ValueError(
                f"Ticker symbol '{explicit_ticker.symbol}' does not match '{symbol}'."
            )
        return explicit_ticker
    if market_data is not None and (
        allow_dynamic or symbol in market_data.whitelist_symbols
    ):
        return market_data.fetch_ticker(symbol, allow_dynamic=allow_dynamic)
    if fallback_price is not None and fallback_price > Decimal("0"):
        return TickerQuote(
            symbol=symbol,
            bid=fallback_price,
            ask=fallback_price,
            last=fallback_price,
        )
    return None


def _compute_sl_tp_prices(
    signal: TradeSignal, reference_price: Optional[Decimal]
) -> Tuple[Optional[Decimal], Optional[Decimal]]:
    sl_price = signal.stop_loss_price
    tp_price = signal.take_profit_price

    if (
        sl_price is None
        and signal.stop_loss_pct is not None
        and reference_price is not None
        and reference_price > Decimal("0")
    ):
        sl_price = _q8(reference_price * (Decimal("1") - signal.stop_loss_pct))

    if (
        tp_price is None
        and signal.take_profit_pct is not None
        and reference_price is not None
        and reference_price > Decimal("0")
    ):
        tp_price = _q8(reference_price * (Decimal("1") + signal.take_profit_pct))

    return sl_price, tp_price


def _execute_signal_order(
    session: Session,
    broker: PaperBroker,
    signal_row: SignalRow,
    approved_notional: Decimal,
    ticker: TickerQuote,
    now: datetime,
    universe_source: Optional[Literal["WHITELIST", "SCANNER"]] = None,
) -> Tuple[SignalRow, Optional[ExecutionResult], Optional[str]]:
    reference_price = ticker.ask if signal_row.action == "BUY" else ticker.bid
    sl_price = signal_row.stop_loss_price
    tp_price = signal_row.take_profit_price

    if signal_row.action == "BUY":
        if sl_price is None and signal_row.stop_loss_pct is not None:
            sl_price = _q8(
                reference_price * (Decimal("1") - Decimal(signal_row.stop_loss_pct))
            )
            signal_row.stop_loss_price = sl_price
        if tp_price is None and signal_row.take_profit_pct is not None:
            tp_price = _q8(
                reference_price * (Decimal("1") + Decimal(signal_row.take_profit_pct))
            )
            signal_row.take_profit_price = tp_price

    order_notional: Optional[Decimal] = None
    if signal_row.action == "BUY":
        order_notional = (
            approved_notional if approved_notional > Decimal("0") else None
        )
    elif signal_row.requested_notional_quote is not None or (
        signal_row.requested_size_pct is not None
        and Decimal(signal_row.requested_size_pct) < Decimal("1")
    ):
        order_notional = (
            approved_notional if approved_notional > Decimal("0") else None
        )

    order_request = OrderRequest(
        symbol=signal_row.symbol,
        side=signal_row.action,  # type: ignore[arg-type]
        order_type="MARKET",
        notional_quote=order_notional,
        stop_loss_price=sl_price,
        take_profit_price=tp_price,
        signal_id=signal_row.id,
        trigger_source="SIGNAL",
        universe_source=universe_source,
    )

    try:
        execution_result = broker.submit_order(
            order_request, ticker=ticker, session=session, now=now
        )
        signal_row.status = SignalStatus.EXECUTED.value
        return signal_row, execution_result, None
    except BrokerExecutionError as exc:
        signal_row.status = SignalStatus.EXECUTION_FAILED.value
        signal_row.rejection_reason = str(exc)
        return signal_row, None, str(exc)


def submit_paper_signal(
    session: Session,
    settings: Settings,
    broker: PaperBroker,
    signal: TradeSignal,
    market_data: Optional[MarketDataProvider] = None,
    ticker: Optional[TickerQuote] = None,
    auto_execute: bool = False,
    model_name: Optional[str] = None,
    now: Optional[datetime] = None,
    allowed_symbols: Optional[Collection[str]] = None,
) -> Tuple[SignalRow, RiskDecision, Optional[ExecutionResult], Optional[str]]:
    """Persist a signal, run deterministic RiskEngine, and execute or queue for Copilot."""
    eval_now = _ensure_utc(now or _utcnow())
    bot_config = ensure_bot_config(session, settings)
    risk_config = bot_config_to_risk_config(bot_config)

    effective_risk_config = risk_config
    allow_dynamic = False
    if bot_config.universe_mode == "DYNAMIC_SCANNER" and allowed_symbols is not None:
        dynamic_universe = frozenset(risk_config.pair_whitelist) | frozenset(
            _normalize_symbol(sym) for sym in allowed_symbols
        )
        effective_risk_config = risk_config.model_copy(
            update={"pair_whitelist": dynamic_universe}
        )
        allow_dynamic = signal.symbol in dynamic_universe

    resolved_ticker: Optional[TickerQuote] = None
    if ticker is not None:
        resolved_ticker = _resolve_ticker(signal.symbol, ticker, None)
    elif signal.symbol in effective_risk_config.pair_whitelist and market_data is not None:
        resolved_ticker = _resolve_ticker(
            signal.symbol,
            None,
            market_data,
            allow_dynamic=allow_dynamic,
        )

    reference_price = signal.entry_price
    if reference_price is None and resolved_ticker is not None:
        reference_price = (
            resolved_ticker.ask if signal.action == "BUY" else resolved_ticker.bid
        )

    sl_price, tp_price = _compute_sl_tp_prices(signal, reference_price)

    signal_row = SignalRow(
        symbol=signal.symbol,
        action=signal.action,
        timeframe=signal.timeframe,
        market_type=signal.market_type,
        trading_mode="PAPER",
        confidence=signal.confidence,
        entry_price=reference_price,
        reference_price=reference_price,
        stop_loss_price=sl_price,
        take_profit_price=tp_price,
        stop_loss_pct=signal.stop_loss_pct,
        take_profit_pct=signal.take_profit_pct,
        requested_size_pct=signal.position_size_pct,
        requested_notional_quote=signal.position_size_quote,
        rationale=signal.rationale,
        raw_ai_payload=signal.model_dump(mode="json"),
        model_name=model_name,
        status=SignalStatus.PENDING_RISK.value,
        risk_status="PENDING",
    )
    _validate_signal_row_constraints(signal_row)
    try:
        session.add(signal_row)
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        logger.warning(
            "IntegrityError persisting signal symbol=%s action=%s model=%s stop_loss_pct=%r take_profit_pct=%r size_pct=%r confidence=%r: %s",
            signal_row.symbol,
            signal_row.action,
            signal_row.model_name or "unknown",
            signal_row.stop_loss_pct,
            signal_row.take_profit_pct,
            signal_row.requested_size_pct,
            signal_row.confidence,
            exc,
        )
        raise SignalPersistenceValidationError(
            f"Database CHECK/integrity violation persisting signal for '{signal_row.symbol}': {exc}"
        ) from exc

    tickers_map = {resolved_ticker.symbol: resolved_ticker} if resolved_ticker else {}
    portfolio = build_portfolio_state(session, broker, tickers=tickers_map)
    whitelist_norm = {_normalize_symbol(s) for s in bot_config.pair_whitelist}
    universe_source: Literal["WHITELIST", "SCANNER"] = (
        "WHITELIST"
        if _normalize_symbol(signal.symbol) in whitelist_norm
        else "SCANNER"
    )

    if bot_config.pause_new_entries and signal.action == "BUY":
        logger.info(
            "BUY signal blocked for %s: skipped: new entries paused",
            signal.symbol,
        )
        pause_reason = "New entries are paused (pause_new_entries=true)."
        blocked_decision = RiskDecision(
            approved=False,
            executable=False,
            action=signal.action,
            symbol=signal.symbol,
            approved_notional_quote=Decimal("0"),
            daily_drawdown_pct=Decimal("0"),
            max_daily_drawdown_pct=effective_risk_config.max_daily_drawdown_pct,
            should_trigger_kill_switch=False,
            rejection_codes=[RiskViolationCode.KILL_SWITCH_ACTIVE],
            rejection_reasons=[pause_reason],
        )
        signal_row.evaluated_at = eval_now
        signal_row.decided_at = eval_now
        signal_row.status = SignalStatus.BLOCKED_BY_RISK.value
        signal_row.risk_status = "REJECTED"
        signal_row.risk_rejection_reasons = [c.value for c in blocked_decision.rejection_codes]
        signal_row.rejection_reason = pause_reason
        signal_row.risk_evaluation = blocked_decision.model_dump(mode="json")
        session.flush()
        return signal_row, blocked_decision, None, None

    decision = RiskEngine(effective_risk_config).evaluate(
        signal, portfolio, now=eval_now
    )

    if decision.should_trigger_kill_switch and not bot_config.kill_switch:
        bot_config.kill_switch = True
        bot_config.kill_switch_reason = (
            f"Automatic kill switch: daily drawdown {decision.daily_drawdown_pct:.4f} "
            f">= limit {bot_config.max_daily_drawdown_pct:.4f}."
        )
        bot_config.kill_switch_triggered_at = eval_now
        bot_config.updated_by = "risk_engine"

    signal_row.evaluated_at = eval_now
    signal_row.risk_evaluation = decision.model_dump(mode="json")

    if not decision.approved:
        signal_row.status = SignalStatus.BLOCKED_BY_RISK.value
        signal_row.risk_status = "REJECTED"
        signal_row.risk_rejection_reasons = [c.value for c in decision.rejection_codes]
        signal_row.rejection_reason = "; ".join(decision.rejection_reasons)
        session.flush()
        return signal_row, decision, None, None

    signal_row.risk_status = "APPROVED"
    signal_row.risk_rejection_reasons = []

    if signal.action == "HOLD":
        signal_row.status = SignalStatus.APPROVED.value
        signal_row.decided_at = eval_now
        session.flush()
        return signal_row, decision, None, None

    if bot_config.execution_mode == "COPILOT" and not auto_execute:
        signal_row.status = SignalStatus.PENDING_APPROVAL.value
        signal_row.expires_at = eval_now + timedelta(
            minutes=bot_config.signal_ttl_minutes
        )
        session.flush()
        return signal_row, decision, None, None

    signal_row.status = SignalStatus.APPROVED.value
    signal_row.decided_at = eval_now

    exec_ticker = resolved_ticker or _resolve_ticker(
        signal.symbol,
        None,
        market_data,
        fallback_price=reference_price,
        allow_dynamic=allow_dynamic,
    )
    if exec_ticker is None:
        signal_row.status = SignalStatus.EXECUTION_FAILED.value
        signal_row.rejection_reason = (
            f"No market ticker available to execute '{signal.symbol}'."
        )
        session.flush()
        return signal_row, decision, None, signal_row.rejection_reason

    updated_row, execution_result, exec_error = _execute_signal_order(
        session=session,
        broker=broker,
        signal_row=signal_row,
        approved_notional=decision.approved_notional_quote,
        ticker=exec_ticker,
        now=eval_now,
        universe_source=universe_source,
    )
    session.flush()
    return updated_row, decision, execution_result, exec_error


def approve_signal(
    session: Session,
    settings: Settings,
    broker: PaperBroker,
    signal_id: str,
    market_data: Optional[MarketDataProvider] = None,
    ticker: Optional[TickerQuote] = None,
    now: Optional[datetime] = None,
) -> Tuple[SignalRow, Optional[ExecutionResult], Optional[str]]:
    """Approve a PENDING_APPROVAL signal (checking TTL and re-running RiskEngine)."""
    eval_now = _ensure_utc(now or _utcnow())
    signal_row = session.get(SignalRow, signal_id)
    if signal_row is None:
        raise SignalNotFoundError(f"Signal '{signal_id}' not found.")

    if signal_row.status != SignalStatus.PENDING_APPROVAL.value:
        raise SignalStateConflictError(
            f"Signal '{signal_id}' cannot be approved from status '{signal_row.status}'."
        )

    if signal_row.expires_at is not None and eval_now > _ensure_utc(
        signal_row.expires_at
    ):
        signal_row.status = SignalStatus.EXPIRED.value
        signal_row.rejection_reason = "Signal expired before user approval."
        signal_row.decided_at = eval_now
        session.commit()
        raise SignalExpiredError(
            f"Signal '{signal_id}' expired at {signal_row.expires_at}."
        )

    bot_config = ensure_bot_config(session, settings)
    if bot_config.pause_new_entries and signal_row.action == "BUY":
        raise SignalStateConflictError(
            "New entries are paused (pause_new_entries=true). Disable pause before approving BUY signals."
        )
    risk_config = bot_config_to_risk_config(bot_config)
    allow_dynamic = bot_config.universe_mode == "DYNAMIC_SCANNER"
    effective_risk_config = risk_config
    if allow_dynamic:
        effective_risk_config = risk_config.model_copy(
            update={
                "pair_whitelist": frozenset(risk_config.pair_whitelist)
                | frozenset({signal_row.symbol})
            }
        )

    exec_ticker = _resolve_ticker(
        signal_row.symbol,
        ticker,
        market_data,
        fallback_price=signal_row.reference_price or signal_row.entry_price,
        allow_dynamic=allow_dynamic,
    )
    if exec_ticker is not None:
        ref_price_raw = signal_row.reference_price or signal_row.entry_price
        if ref_price_raw is not None:
            ref_price = Decimal(ref_price_raw)
            current_price = (
                exec_ticker.ask if signal_row.action == "BUY" else exec_ticker.bid
            )
            if ref_price > Decimal("0"):
                drift_pct = abs(current_price - ref_price) / ref_price
                if drift_pct > settings.max_approval_price_drift_pct:
                    signal_row.status = SignalStatus.EXPIRED.value
                    signal_row.rejection_reason = (
                        f"Price drift {drift_pct:.4f} exceeded max_approval_price_drift_pct "
                        f"{settings.max_approval_price_drift_pct:.4f} "
                        f"(reference={ref_price}, current={current_price})."
                    )
                    signal_row.decided_at = eval_now
                    session.commit()
                    raise SignalPriceDriftError(signal_row.rejection_reason)

    tickers_map = {exec_ticker.symbol: exec_ticker} if exec_ticker else {}
    portfolio = build_portfolio_state(session, broker, tickers=tickers_map)

    trade_signal = TradeSignal.model_validate(signal_row.raw_ai_payload)
    decision = RiskEngine(effective_risk_config).evaluate(
        trade_signal, portfolio, now=eval_now
    )
    signal_row.evaluated_at = eval_now
    signal_row.risk_evaluation = decision.model_dump(mode="json")

    if not decision.approved:
        signal_row.status = SignalStatus.BLOCKED_BY_RISK.value
        signal_row.risk_status = "REJECTED"
        signal_row.risk_rejection_reasons = [c.value for c in decision.rejection_codes]
        signal_row.rejection_reason = "; ".join(decision.rejection_reasons)
        signal_row.decided_at = eval_now
        session.commit()
        raise SignalStateConflictError(
            f"Signal '{signal_id}' blocked by risk on approval: {signal_row.rejection_reason}"
        )

    signal_row.status = SignalStatus.APPROVED.value
    signal_row.decided_at = eval_now

    if exec_ticker is None:
        signal_row.status = SignalStatus.EXECUTION_FAILED.value
        signal_row.rejection_reason = (
            f"No market ticker available to execute '{signal_row.symbol}'."
        )
        session.flush()
        return signal_row, None, signal_row.rejection_reason

    approve_whitelist_norm = {_normalize_symbol(s) for s in bot_config.pair_whitelist}
    approve_universe_source: Literal["WHITELIST", "SCANNER"] = (
        "WHITELIST"
        if _normalize_symbol(signal_row.symbol) in approve_whitelist_norm
        else "SCANNER"
    )
    updated_row, execution_result, exec_error = _execute_signal_order(
        session=session,
        broker=broker,
        signal_row=signal_row,
        approved_notional=decision.approved_notional_quote,
        ticker=exec_ticker,
        now=eval_now,
        universe_source=approve_universe_source,
    )
    session.flush()
    return updated_row, execution_result, exec_error


def reject_signal(
    session: Session,
    signal_id: str,
    reason: Optional[str] = None,
    now: Optional[datetime] = None,
) -> SignalRow:
    """Reject a PENDING_APPROVAL signal manually in Copilot mode."""
    eval_now = _ensure_utc(now or _utcnow())
    signal_row = session.get(SignalRow, signal_id)
    if signal_row is None:
        raise SignalNotFoundError(f"Signal '{signal_id}' not found.")

    if signal_row.status != SignalStatus.PENDING_APPROVAL.value:
        raise SignalStateConflictError(
            f"Signal '{signal_id}' cannot be rejected from status '{signal_row.status}'."
        )

    if signal_row.expires_at is not None and eval_now > _ensure_utc(
        signal_row.expires_at
    ):
        signal_row.status = SignalStatus.EXPIRED.value
        signal_row.rejection_reason = "Signal expired before user decision."
        signal_row.decided_at = eval_now
        session.commit()
        raise SignalExpiredError(
            f"Signal '{signal_id}' expired at {signal_row.expires_at}."
        )

    signal_row.status = SignalStatus.REJECTED_BY_USER.value
    signal_row.rejection_reason = reason or "Rejected manually by user."
    signal_row.decided_at = eval_now
    session.flush()
    return signal_row


def build_monthly_pnl_calendar(
    session: Session,
    year: Optional[int] = None,
    month: Optional[int] = None,
    tz_offset_minutes: int = 0,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Aggregate realized P&L of CLOSED positions into daily local buckets for a month."""
    offset = timedelta(minutes=int(tz_offset_minutes))
    local_now = _ensure_utc(now or _utcnow()) + offset
    target_year = int(year) if year is not None else local_now.year
    target_month = int(month) if month is not None else local_now.month

    month_start_naive_utc = datetime(target_year, target_month, 1, tzinfo=timezone.utc)
    if target_month == 12:
        month_end_naive_utc = datetime(target_year + 1, 1, 1, tzinfo=timezone.utc)
    else:
        month_end_naive_utc = datetime(target_year, target_month + 1, 1, tzinfo=timezone.utc)

    # Query with a ±1 day buffer to handle any client timezone offset [-12h, +14h].
    query_start = month_start_naive_utc - timedelta(days=1)
    query_end = month_end_naive_utc + timedelta(days=1)

    closed_rows = list(
        session.scalars(
            select(PaperPositionRow)
            .where(
                PaperPositionRow.status == "CLOSED",
                PaperPositionRow.closed_at.is_not(None),
                PaperPositionRow.closed_at >= query_start,
                PaperPositionRow.closed_at < query_end,
            )
            .order_by(PaperPositionRow.closed_at.asc())
        ).all()
    )

    by_day: Dict[str, List[Dict[str, Any]]] = {}
    total_pnl = Decimal("0.00000000")
    total_trades = 0
    total_wins = 0
    total_losses = 0

    for row in closed_rows:
        if row.closed_at is None:
            continue
        closed_utc = _ensure_utc(row.closed_at)
        local_closed = closed_utc + offset
        if local_closed.year != target_year or local_closed.month != target_month:
            continue

        pnl = (
            _q8(Decimal(row.realized_pnl_quote))
            if row.realized_pnl_quote is not None
            else Decimal("0.00000000")
        )
        cost_basis = Decimal(row.cost_basis_quote)
        pnl_pct = (
            _q8((pnl / cost_basis) * Decimal("100"))
            if cost_basis > Decimal("0")
            else Decimal("0.00000000")
        )

        day_key = local_closed.strftime("%Y-%m-%d")
        by_day.setdefault(day_key, []).append(
            {
                "symbol": row.symbol,
                "realized_pnl_quote": pnl,
                "realized_pnl_pct": pnl_pct,
                "exit_reason": row.close_reason or "MANUAL",
                "closed_at": closed_utc,
            }
        )
        total_pnl = _q8(total_pnl + pnl)
        total_trades += 1
        if pnl > Decimal("0"):
            total_wins += 1
        elif pnl < Decimal("0"):
            total_losses += 1

    days_list: List[Dict[str, Any]] = []
    green_days = 0
    red_days = 0
    for day_key in sorted(by_day.keys()):
        trades = by_day[day_key]
        day_pnl = _q8(
            sum((t["realized_pnl_quote"] for t in trades), Decimal("0.00000000"))
        )
        day_wins = sum(1 for t in trades if t["realized_pnl_quote"] > Decimal("0"))
        day_losses = sum(1 for t in trades if t["realized_pnl_quote"] < Decimal("0"))
        if day_pnl > Decimal("0"):
            green_days += 1
        elif day_pnl < Decimal("0"):
            red_days += 1
        days_list.append(
            {
                "date": day_key,
                "realized_pnl_quote": day_pnl,
                "trade_count": len(trades),
                "win_count": day_wins,
                "loss_count": day_losses,
                "trades": trades,
            }
        )

    win_rate_pct = (
        _q8((Decimal(total_wins) / Decimal(total_trades)) * Decimal("100"))
        if total_trades > 0
        else Decimal("0.00000000")
    )

    return {
        "year": target_year,
        "month": target_month,
        "total_pnl_quote": total_pnl,
        "total_trades": total_trades,
        "win_count": total_wins,
        "loss_count": total_losses,
        "win_rate_pct": win_rate_pct,
        "green_days": green_days,
        "red_days": red_days,
        "days": days_list,
    }


def _q2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _q4(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def _win_rate(wins: int, total: int) -> Decimal:
    if total <= 0:
        return Decimal("0.00")
    return _q2((Decimal(wins) / Decimal(total)) * Decimal("100"))


def compute_daily_realized_pnl(
    session: Session,
    tz_offset_minutes: int = 0,
    now: Optional[datetime] = None,
) -> Decimal:
    """Return net realized P&L for positions closed today in the caller's timezone (aligned with Calendar)."""
    eval_now = _ensure_utc(now or _utcnow())
    offset_delta = timedelta(minutes=tz_offset_minutes)
    local_today = (eval_now + offset_delta).date()

    closed_rows = list(
        session.scalars(
            select(PaperPositionRow).where(PaperPositionRow.status == "CLOSED")
        ).all()
    )
    total = Decimal("0.00000000")
    for pos in closed_rows:
        ts = pos.closed_at or pos.updated_at
        if ts is None:
            continue
        if (_ensure_utc(ts) + offset_delta).date() == local_today:
            total = _q8(total + Decimal(pos.realized_pnl_quote or Decimal("0")))
    return total


def build_portfolio_analytics(
    session: Session,
    settings: Settings,
    days: Optional[int] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Aggregate execution quality and performance analytics from CLOSED positions and FILLED orders."""
    eval_now = _ensure_utc(now or _utcnow())
    cutoff = (eval_now - timedelta(days=days)) if days is not None else None
    bot_config = ensure_bot_config(session, settings)
    whitelist_set = {_normalize_symbol(s) for s in bot_config.pair_whitelist}

    pos_stmt = select(PaperPositionRow).where(PaperPositionRow.status == "CLOSED")
    if cutoff is not None:
        pos_stmt = pos_stmt.where(
            func.coalesce(PaperPositionRow.closed_at, PaperPositionRow.updated_at) >= cutoff
        )
    closed_positions = list(
        session.scalars(
            pos_stmt.order_by(
                func.coalesce(PaperPositionRow.closed_at, PaperPositionRow.updated_at).asc()
            )
        ).all()
    )

    order_stmt = select(OrderRow).where(OrderRow.status == "FILLED")
    if cutoff is not None:
        order_stmt = order_stmt.where(
            func.coalesce(OrderRow.filled_at, OrderRow.created_at) >= cutoff
        )
    filled_orders = list(session.scalars(order_stmt).all())

    total_fees = _q8(
        sum((Decimal(order.fee) for order in filled_orders), Decimal("0.00000000"))
    )

    slippage_samples: List[Decimal] = []
    for order in filled_orders:
        if order.average_fill_price is None:
            continue
        resp = order.exchange_response if isinstance(order.exchange_response, dict) else {}
        expected_raw = resp.get("expected_price") or (
            resp.get("ask") if order.side == "BUY" else resp.get("bid")
        )
        if expected_raw is None:
            continue
        try:
            expected = Decimal(str(expected_raw))
            fill = Decimal(order.average_fill_price)
        except Exception:
            continue
        if (
            not expected.is_finite()
            or not fill.is_finite()
            or expected <= Decimal("0")
            or fill <= Decimal("0")
            or fill == expected
        ):
            continue
        if order.side == "BUY":
            slip_pct = ((fill - expected) / expected) * Decimal("100")
        else:
            slip_pct = ((expected - fill) / expected) * Decimal("100")
        slippage_samples.append(slip_pct)

    if slippage_samples:
        avg_slip_pct: Optional[Decimal] = _q4(
            sum(slippage_samples, Decimal("0")) / Decimal(len(slippage_samples))
        )
        avg_slip_bps: Optional[Decimal] = _q2(avg_slip_pct * Decimal("100"))
    else:
        avg_slip_pct = None
        avg_slip_bps = None

    total_closed = len(closed_positions)
    total_wins = 0
    total_losses = 0
    total_pnl = Decimal("0.00000000")
    gross_profit = Decimal("0.00000000")
    gross_loss = Decimal("0.00000000")

    by_symbol_acc: Dict[str, Dict[str, Any]] = {}
    by_source_acc: Dict[str, Dict[str, Any]] = {
        "WHITELIST": {"trade_count": 0, "win_count": 0, "loss_count": 0, "total_pnl": Decimal("0.00000000")},
        "SCANNER": {"trade_count": 0, "win_count": 0, "loss_count": 0, "total_pnl": Decimal("0.00000000")},
    }
    by_reason_acc: Dict[str, Dict[str, Any]] = {}

    for pos in closed_positions:
        sym = _normalize_symbol(pos.symbol)
        pnl = _q8(Decimal(pos.realized_pnl_quote or Decimal("0")))
        total_pnl = _q8(total_pnl + pnl)
        is_win = pnl > Decimal("0")
        is_loss = pnl < Decimal("0")
        if is_win:
            total_wins += 1
            gross_profit = _q8(gross_profit + pnl)
        elif is_loss:
            total_losses += 1
            gross_loss = _q8(gross_loss + abs(pnl))

        stored_source = (pos.universe_source or "").strip().upper()
        if stored_source in ("WHITELIST", "SCANNER"):
            source = stored_source
        else:
            source = "WHITELIST" if sym in whitelist_set else "SCANNER"

        sym_entry = by_symbol_acc.setdefault(
            sym,
            {
                "trade_count": 0,
                "win_count": 0,
                "loss_count": 0,
                "total_pnl": Decimal("0.00000000"),
                "source": source,
            },
        )
        sym_entry["trade_count"] += 1
        sym_entry["total_pnl"] = _q8(sym_entry["total_pnl"] + pnl)
        sym_entry["source"] = source
        if is_win:
            sym_entry["win_count"] += 1
        elif is_loss:
            sym_entry["loss_count"] += 1

        src_entry = by_source_acc[source]
        src_entry["trade_count"] += 1
        src_entry["total_pnl"] = _q8(src_entry["total_pnl"] + pnl)
        if is_win:
            src_entry["win_count"] += 1
        elif is_loss:
            src_entry["loss_count"] += 1

        reason = (pos.close_reason or "UNKNOWN").strip().upper()
        reason_entry = by_reason_acc.setdefault(
            reason,
            {
                "trade_count": 0,
                "win_count": 0,
                "loss_count": 0,
                "total_pnl": Decimal("0.00000000"),
            },
        )
        reason_entry["trade_count"] += 1
        reason_entry["total_pnl"] = _q8(reason_entry["total_pnl"] + pnl)
        if is_win:
            reason_entry["win_count"] += 1
        elif is_loss:
            reason_entry["loss_count"] += 1

    profit_factor: Optional[Decimal] = (
        _q2(gross_profit / gross_loss) if gross_loss > Decimal("0") else None
    )

    by_symbol = [
        {
            "symbol": sym,
            "trade_count": entry["trade_count"],
            "win_count": entry["win_count"],
            "loss_count": entry["loss_count"],
            "win_rate_pct": _win_rate(entry["win_count"], entry["trade_count"]),
            "total_pnl_quote": entry["total_pnl"],
            "avg_pnl_quote": _q8(entry["total_pnl"] / Decimal(entry["trade_count"])),
            "source": entry["source"],
        }
        for sym, entry in by_symbol_acc.items()
    ]
    by_symbol.sort(key=lambda item: (-item["total_pnl_quote"], item["symbol"]))

    by_source = [
        {
            "source": source_key,
            "trade_count": by_source_acc[source_key]["trade_count"],
            "win_count": by_source_acc[source_key]["win_count"],
            "loss_count": by_source_acc[source_key]["loss_count"],
            "win_rate_pct": _win_rate(
                by_source_acc[source_key]["win_count"],
                by_source_acc[source_key]["trade_count"],
            ),
            "total_pnl_quote": by_source_acc[source_key]["total_pnl"],
        }
        for source_key in ("WHITELIST", "SCANNER")
    ]

    by_exit_reason = [
        {
            "reason": reason_key,
            "trade_count": entry["trade_count"],
            "win_count": entry["win_count"],
            "loss_count": entry["loss_count"],
            "win_rate_pct": _win_rate(entry["win_count"], entry["trade_count"]),
            "total_pnl_quote": entry["total_pnl"],
        }
        for reason_key, entry in by_reason_acc.items()
    ]
    by_exit_reason.sort(key=lambda item: (-item["trade_count"], item["reason"]))

    return {
        "days": days,
        "total_closed_trades": total_closed,
        "win_count": total_wins,
        "loss_count": total_losses,
        "total_realized_pnl_quote": total_pnl,
        "win_rate_pct": _win_rate(total_wins, total_closed),
        "profit_factor": profit_factor,
        "total_fees_quote": total_fees,
        "avg_slippage_pct": avg_slip_pct,
        "avg_slippage_bps": avg_slip_bps,
        "by_symbol": by_symbol,
        "by_source": by_source,
        "by_exit_reason": by_exit_reason,
    }
