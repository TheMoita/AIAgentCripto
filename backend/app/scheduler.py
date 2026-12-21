"""Dual-job background scheduler and manual cycle orchestrator for Phase 3."""

import logging
import random
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional, Set

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.agent.runner import AgentRunOutcome, TradingAgentRunner
from app.config import Settings
from app.db.models import AgentRunRow, PaperPositionRow
from app.db.session import ensure_bot_config
from app.execution.base import MarkToMarketReport
from app.execution.paper_broker import PaperBroker
from app.market.scanner import DynamicMarketScanner
from app.market_data import MarketDataProvider, TickerQuote, compute_indicators
from app.models import _normalize_symbol
from app.services.hybrid_trigger import HybridTriggerDetector, HybridTriggerEvent
from app.services.telegram_notifier import TelegramNotifier, notify_execution_result
from app.services.trading_service import (
    SignalPersistenceValidationError,
    expire_stale_signals,
    get_last_stop_loss_timestamps,
)

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def compute_next_analysis_wait_seconds(
    now: datetime,
    interval_seconds: int,
    offset_seconds: int = 90,
    jitter_seconds: float = 0.0,
) -> float:
    """Stagger hourly/4h analysis runs past the :00 UTC candle boundary to avoid API spikes."""
    if interval_seconds < 3600:
        return float(max(1, interval_seconds))
    utc_now = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)
    epoch = utc_now.timestamp()
    next_boundary = ((int(epoch) // interval_seconds) + 1) * interval_seconds
    target_ts = next_boundary + max(0, offset_seconds) + max(0.0, jitter_seconds)
    wait = target_ts - epoch
    if wait < 1.0:
        target_ts += interval_seconds
        wait = target_ts - epoch
    return max(1.0, wait)


class MonitorCycleResult(BaseModel):
    """Result of one monitor_job pass (SL/TP, drawdown kill_switch, signal TTL expiry)."""

    model_config = ConfigDict(extra="forbid")

    skipped_locked: bool = False
    expired_signals_count: int = 0
    mark_to_market: Optional[MarkToMarketReport] = None


class AnalysisCycleResult(BaseModel):
    """Result of one analysis_job pass across whitelisted Spot pairs."""

    model_config = ConfigDict(extra="forbid")

    skipped_locked: bool = False
    kill_switch_active: bool = False
    timeframe: str
    items: List[AgentRunOutcome] = Field(default_factory=list)


class TradingScheduler:
    """Coordinates non-overlapping monitor_job and analysis_job cycles."""

    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker,
        broker: PaperBroker,
        market_data: MarketDataProvider,
        agent_runner: TradingAgentRunner,
        scanner: Optional[DynamicMarketScanner] = None,
        notifier: Optional[TelegramNotifier] = None,
        hybrid_trigger: Optional[HybridTriggerDetector] = None,
        hybrid_dispatcher: Optional[Callable[[HybridTriggerEvent], None]] = None,
    ) -> None:
        self._settings = settings
        self._session_factory = session_factory
        self._broker = broker
        self._market_data = market_data
        self._agent_runner = agent_runner
        self._scanner = scanner or DynamicMarketScanner(
            market_data,
            pair_blacklist=settings.scanner_pair_blacklist,
        )
        self._notifier = notifier
        self._hybrid_trigger = hybrid_trigger or HybridTriggerDetector(
            enabled=settings.hybrid_trigger_enabled,
            price_change_pct=settings.hybrid_price_change_pct,
            window_minutes=settings.hybrid_window_minutes,
            cooldown_minutes=settings.hybrid_cooldown_minutes,
            skip_near_cycle_minutes=settings.hybrid_skip_near_cycle_minutes,
            max_triggers_per_day=settings.hybrid_max_triggers_per_day,
        )
        self._hybrid_dispatcher = hybrid_dispatcher
        self._last_regular_cycle_at: Optional[datetime] = None
        self._next_regular_cycle_at: Optional[datetime] = None
        self._last_monitor_tick_at: Optional[datetime] = None

        self._monitor_lock = threading.Lock()
        self._analysis_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._threads: List[threading.Thread] = []

    @property
    def is_running(self) -> bool:
        return any(t.is_alive() for t in self._threads)

    @property
    def is_analysis_running(self) -> bool:
        return self._analysis_lock.locked()

    @property
    def hybrid_trigger(self) -> HybridTriggerDetector:
        return self._hybrid_trigger

    @property
    def last_monitor_tick_at(self) -> Optional[datetime]:
        return self._last_monitor_tick_at

    @property
    def next_regular_cycle_at(self) -> Optional[datetime]:
        return self._next_regular_cycle_at

    @property
    def monitor_lock(self) -> threading.Lock:
        return self._monitor_lock

    def validate_analysis_symbol(self, symbol: Optional[str]) -> Optional[str]:
        """Validate requested symbol against bot_config universe before background scheduling."""
        if symbol is None:
            return None
        with self._session_factory() as session:
            bot_config = ensure_bot_config(session, self._settings)
            whitelist = [_normalize_symbol(item) for item in bot_config.pair_whitelist]
            open_pos_syms = {
                _normalize_symbol(sym)
                for sym in session.scalars(
                    select(PaperPositionRow.symbol).where(
                        PaperPositionRow.status == "OPEN"
                    )
                ).all()
            }
            is_dynamic = bot_config.universe_mode == "DYNAMIC_SCANNER"
            session.commit()
        norm_symbol = _normalize_symbol(symbol)
        if ":" in norm_symbol:
            raise ValueError(f"Symbol '{norm_symbol}' is not a valid Spot pair.")
        if not is_dynamic and norm_symbol not in whitelist and norm_symbol not in open_pos_syms:
            raise ValueError(
                f"Symbol '{norm_symbol}' is not in bot_config pair_whitelist."
            )
        return norm_symbol

    def reserve_analysis_cycle(self) -> bool:
        """Acquire non-blocking analysis lock prior to launching a background task."""
        return self._analysis_lock.acquire(blocking=False)

    def release_analysis_cycle(self) -> None:
        """Release analysis lock if currently held."""
        if self._analysis_lock.locked():
            self._analysis_lock.release()

    def start(self) -> None:
        """Start daemon threads for monitor_job and analysis_job if not already running."""
        if self.is_running:
            return
        self._stop_event.clear()

        monitor_thread = threading.Thread(
            target=self._run_loop,
            args=(
                "monitor_job",
                self._settings.monitor_interval_seconds,
                self.run_monitor_cycle,
            ),
            daemon=True,
            name="scheduler-monitor-job",
        )
        analysis_thread = threading.Thread(
            target=self._run_loop,
            args=(
                "analysis_job",
                self._settings.analysis_interval_seconds,
                self.run_analysis_cycle,
            ),
            daemon=True,
            name="scheduler-analysis-job",
        )
        self._threads = [monitor_thread, analysis_thread]
        for thread in self._threads:
            thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        """Signal background loops to stop and wait briefly for clean shutdown."""
        self._stop_event.set()
        for thread in self._threads:
            thread.join(timeout=timeout)
        self._threads = []

    def _run_loop(self, job_name: str, interval_seconds: int, fn: object) -> None:
        while True:
            if job_name == "analysis_job":
                wait_seconds = compute_next_analysis_wait_seconds(
                    now=_utcnow(),
                    interval_seconds=interval_seconds,
                    offset_seconds=self._settings.analysis_start_offset_seconds,
                    jitter_seconds=random.uniform(0.0, 30.0),
                )
                self._next_regular_cycle_at = _utcnow() + timedelta(
                    seconds=wait_seconds
                )
            else:
                wait_seconds = float(interval_seconds)

            if self._stop_event.wait(timeout=wait_seconds):
                break
            try:
                fn()  # type: ignore[operator]
            except Exception as exc:
                logger.exception("Unhandled error in scheduled job '%s'.", job_name)
                if job_name != "monitor_job" and self._notifier is not None:
                    self._notifier.notify_error(
                        f"Scheduler ({job_name})", str(exc)
                    )

    def run_monitor_cycle(
        self,
        tickers_override: Optional[Dict[str, TickerQuote]] = None,
        now: Optional[datetime] = None,
    ) -> MonitorCycleResult:
        """Run mark-to-market SL/TP/drawdown checks and signal TTL expiry (runs even when kill_switch=True)."""
        if not self._monitor_lock.acquire(blocking=False):
            return MonitorCycleResult(skipped_locked=True)

        try:
            eval_now = now or _utcnow()
            with self._session_factory() as session:
                bot_config = ensure_bot_config(session, self._settings)
                if tickers_override is not None:
                    tickers: Dict[str, TickerQuote] = {
                        _normalize_symbol(sym): quote
                        for sym, quote in tickers_override.items()
                    }
                else:
                    whitelist_syms = {
                        _normalize_symbol(raw_symbol)
                        for raw_symbol in bot_config.pair_whitelist
                    }
                    open_pos_syms = {
                        _normalize_symbol(sym)
                        for sym in session.scalars(
                            select(PaperPositionRow.symbol).where(
                                PaperPositionRow.status == "OPEN"
                            )
                        ).all()
                    }
                    if bot_config.universe_mode == "DYNAMIC_SCANNER":
                        cached_candidates = {
                            _normalize_symbol(sym)
                            for sym in self._scanner.get_cached_candidates()
                        }
                        base_universe = cached_candidates if cached_candidates else whitelist_syms
                    else:
                        base_universe = whitelist_syms
                    all_syms = sorted(base_universe | open_pos_syms)
                    tickers = self._market_data.fetch_tickers_for_symbols(
                        all_syms,
                        allow_dynamic_symbols=(set(all_syms) - whitelist_syms),
                    )
                if tickers:
                    self._market_data.update_ticker_cache(tickers)

                report = self._broker.evaluate_open_positions(
                    tickers, session=session, now=eval_now
                )
                expired_count = expire_stale_signals(session, now=eval_now)
                session.commit()

                if self._notifier is not None:
                    for closed_order in report.closed_orders:
                        notify_execution_result(
                            self._notifier,
                            closed_order,
                            self._settings.trading_mode,
                        )
                    if report.kill_switch_triggered:
                        self._notifier.notify_error(
                            "Kill Switch Automático",
                            (
                                f"Drawdown diário atingido ({report.balance.daily_drawdown_pct:.4f}). "
                                "Novas compras bloqueadas."
                            ),
                        )

                current_open_pos_syms = {
                    _normalize_symbol(sym)
                    for sym in session.scalars(
                        select(PaperPositionRow.symbol).where(
                            PaperPositionRow.status == "OPEN"
                        )
                    ).all()
                }
                last_sl_timestamps = get_last_stop_loss_timestamps(session)

                hybrid_events = self._hybrid_trigger.evaluate_tickers(
                    tickers,
                    now=eval_now,
                    is_cycle_running=self.is_analysis_running,
                    kill_switch_active=bool(
                        bot_config.kill_switch or report.kill_switch_triggered
                    ),
                    last_cycle_at=self._last_regular_cycle_at,
                    next_cycle_at=self._next_regular_cycle_at,
                    open_position_symbols=current_open_pos_syms,
                    last_stop_loss_timestamps=last_sl_timestamps,
                    sl_cooldown_hours=int(bot_config.sl_cooldown_hours),
                    pause_new_entries=bool(bot_config.pause_new_entries),
                )
                for event in hybrid_events:
                    self._dispatch_hybrid_event(event)

                self._last_monitor_tick_at = eval_now
                return MonitorCycleResult(
                    skipped_locked=False,
                    expired_signals_count=expired_count,
                    mark_to_market=report,
                )
        finally:
            self._monitor_lock.release()

    def _dispatch_hybrid_event(self, event: HybridTriggerEvent) -> None:
        """Schedule single-symbol hybrid LLM analysis without blocking the 60s monitor loop."""
        if self._hybrid_dispatcher is not None:
            self._hybrid_dispatcher(event)
            return

        if not self.reserve_analysis_cycle():
            self._hybrid_trigger.revert_trigger(event.symbol)
            logger.info(
                "Hybrid trigger skipped for %s: analysis lock acquired concurrently",
                event.symbol,
            )
            return

        safe_sym = event.symbol.replace("/", "-")
        thread = threading.Thread(
            target=self._run_reserved_hybrid_thread,
            args=(event,),
            daemon=True,
            name=f"hybrid-analysis-{safe_sym}",
        )
        try:
            thread.start()
        except Exception:
            self.release_analysis_cycle()
            self._hybrid_trigger.revert_trigger(event.symbol)
            logger.exception(
                "Failed to spawn hybrid analysis thread for %s", event.symbol
            )

    def _run_reserved_hybrid_thread(self, event: HybridTriggerEvent) -> None:
        try:
            self.run_reserved_analysis_cycle(
                symbol=event.symbol,
                trigger_source="hybrid_event",
                trigger_reason=event.reason,
                hybrid_note=event.telegram_note,
            )
        except Exception:
            logger.exception(
                "Hybrid background analysis failed for %s (%s)",
                event.symbol,
                event.reason,
            )

    def run_analysis_cycle(
        self,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
        now: Optional[datetime] = None,
        trigger_source: str = "scheduled",
        trigger_reason: Optional[str] = None,
        hybrid_note: str = "",
    ) -> AnalysisCycleResult:
        """Run AI analysis across whitelisted pairs (blocked if kill_switch=True)."""
        target_timeframe = (timeframe or self._settings.analysis_timeframe).strip()
        if not self._analysis_lock.acquire(blocking=False):
            return AnalysisCycleResult(
                skipped_locked=True,
                timeframe=target_timeframe,
            )

        try:
            return self._run_analysis_cycle_locked(
                symbol=symbol,
                timeframe=target_timeframe,
                now=now,
                trigger_source=trigger_source,
                trigger_reason=trigger_reason,
                hybrid_note=hybrid_note,
            )
        except Exception as exc:
            if self._notifier is not None:
                self._notifier.notify_error("Erro Crítico no Ciclo AI", str(exc))
            raise
        finally:
            self._agent_runner.reset_cycle_state()
            self._analysis_lock.release()

    def run_reserved_analysis_cycle(
        self,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
        now: Optional[datetime] = None,
        trigger_source: str = "scheduled",
        trigger_reason: Optional[str] = None,
        hybrid_note: str = "",
    ) -> AnalysisCycleResult:
        """Execute an analysis cycle whose lock was already acquired via reserve_analysis_cycle."""
        target_timeframe = (timeframe or self._settings.analysis_timeframe).strip()
        try:
            return self._run_analysis_cycle_locked(
                symbol=symbol,
                timeframe=target_timeframe,
                now=now,
                trigger_source=trigger_source,
                trigger_reason=trigger_reason,
                hybrid_note=hybrid_note,
            )
        except Exception as exc:
            if self._notifier is not None:
                self._notifier.notify_error("Erro Crítico no Ciclo AI", str(exc))
            raise
        finally:
            self._agent_runner.reset_cycle_state()
            self._analysis_lock.release()

    def _run_analysis_cycle_locked(
        self,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
        now: Optional[datetime] = None,
        trigger_source: str = "scheduled",
        trigger_reason: Optional[str] = None,
        hybrid_note: str = "",
    ) -> AnalysisCycleResult:
        target_timeframe = (timeframe or self._settings.analysis_timeframe).strip()
        eval_now = now or _utcnow()
        if symbol is None and trigger_source == "scheduled":
            self._last_regular_cycle_at = eval_now
        with self._session_factory() as session:
            bot_config = ensure_bot_config(session, self._settings)
            whitelist = [
                _normalize_symbol(item) for item in bot_config.pair_whitelist
            ]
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
            open_pos_set = set(open_pos_syms)
            is_dynamic_mode = bot_config.universe_mode == "DYNAMIC_SCANNER"

            if symbol is not None:
                norm_symbol = _normalize_symbol(symbol)
                if (
                    not is_dynamic_mode
                    and norm_symbol not in whitelist
                    and norm_symbol not in open_pos_set
                ):
                    raise ValueError(
                        f"Symbol '{norm_symbol}' is not in bot_config pair_whitelist."
                    )
                target_symbols = [norm_symbol]
            else:
                selection = self._scanner.select_universe(
                    bot_config=bot_config,
                    open_position_symbols=open_pos_syms,
                    timeframe=target_timeframe,
                )
                target_symbols = selection.symbols

            outcomes: List[AgentRunOutcome] = []

            if bot_config.kill_switch:
                for sym in target_symbols:
                    run_row = AgentRunRow(
                        symbol=sym,
                        timeframe=target_timeframe,
                        provider=self._agent_runner.provider_name,
                        model_name=self._agent_runner.model_name,
                        status="SKIPPED",
                        latency_ms=0,
                        input_context_json={"kill_switch": True},
                        raw_output_text=None,
                        error_message="Skipped: kill_switch is active.",
                        signal_id=None,
                        created_at=eval_now,
                    )
                    session.add(run_row)
                    session.flush()
                    outcomes.append(
                        AgentRunOutcome(
                            agent_run_id=run_row.id,
                            symbol=sym,
                            timeframe=target_timeframe,
                            provider=run_row.provider,
                            model_name=run_row.model_name,
                            status=run_row.status,
                            latency_ms=0,
                            error_message=run_row.error_message,
                        )
                    )
                session.commit()
                return AnalysisCycleResult(
                    skipped_locked=False,
                    kill_switch_active=True,
                    timeframe=target_timeframe,
                    items=outcomes,
                )

            if bot_config.pause_new_entries:
                active_symbols: List[str] = []
                for sym in target_symbols:
                    if sym in open_pos_set:
                        active_symbols.append(sym)
                        continue
                    logger.info(
                        "Analysis skipped for %s: skipped: new entries paused",
                        sym,
                    )
                    run_row = AgentRunRow(
                        symbol=sym,
                        timeframe=target_timeframe,
                        provider=self._agent_runner.provider_name,
                        model_name=self._agent_runner.model_name,
                        status="SKIPPED",
                        latency_ms=0,
                        input_context_json={
                            "symbol": sym,
                            "timeframe": target_timeframe,
                            "pause_new_entries": True,
                            "trigger": {
                                "source": trigger_source,
                                "reason": trigger_reason,
                            },
                        },
                        raw_output_text=None,
                        error_message="Skipped: new entries paused.",
                        signal_id=None,
                        created_at=eval_now,
                    )
                    session.add(run_row)
                    session.flush()
                    outcomes.append(
                        AgentRunOutcome(
                            agent_run_id=run_row.id,
                            symbol=sym,
                            timeframe=target_timeframe,
                            provider=run_row.provider,
                            model_name=run_row.model_name,
                            status=run_row.status,
                            latency_ms=0,
                            error_message=run_row.error_message,
                        )
                    )
                target_symbols = active_symbols

            session.commit()
            cycle_degraded_models: Set[str] = set()

            for idx, sym in enumerate(target_symbols):
                if idx > 0 and outcomes and outcomes[-1].status != "SKIPPED":
                    self._agent_runner.pause_between_symbols()
                allow_dynamic_sym = (
                    is_dynamic_mode or sym in open_pos_set or sym not in whitelist
                )
                try:
                    candles = self._market_data.fetch_ohlcv(
                        sym,
                        timeframe=target_timeframe,
                        limit=100,
                        allow_dynamic=allow_dynamic_sym,
                    )
                    ticker = self._market_data.fetch_ticker(
                        sym, allow_dynamic=allow_dynamic_sym
                    )
                    indicators = compute_indicators(candles)
                    outcome = self._agent_runner.run_for_symbol(
                        session=session,
                        symbol=sym,
                        timeframe=target_timeframe,
                        ticker=ticker,
                        indicators=indicators,
                        market_data=self._market_data,
                        now=now,
                        degraded_models=cycle_degraded_models,
                        allowed_symbols=target_symbols,
                        trigger_source=trigger_source,
                        trigger_reason=trigger_reason,
                    )
                    session.commit()
                    outcomes.append(outcome)
                    if (
                        trigger_source == "hybrid_event"
                        and outcome.execution_result is None
                        and outcome.status == "SUCCESS"
                    ):
                        logger.info(
                            "Hybrid run for %s (%s) resulted in HOLD/non-executed (%s); no Telegram alert sent.",
                            sym,
                            trigger_reason or "n/a",
                            outcome.signal_status,
                        )
                    if (
                        self._notifier is not None
                        and outcome.execution_result is not None
                    ):
                        notify_execution_result(
                            self._notifier,
                            outcome.execution_result,
                            self._settings.trading_mode,
                            reason=outcome.signal_reasoning or "",
                            hybrid_note=hybrid_note,
                        )
                except (SignalPersistenceValidationError, IntegrityError) as exc:
                    session.rollback()
                    logger.warning(
                        "Signal validation/persistence error for symbol=%s: %s",
                        sym,
                        exc,
                    )
                    run_row = AgentRunRow(
                        symbol=sym,
                        timeframe=target_timeframe,
                        provider=self._agent_runner.provider_name,
                        model_name=self._agent_runner.model_name,
                        status="VALIDATION_ERROR",
                        latency_ms=0,
                        input_context_json={
                            "symbol": sym,
                            "timeframe": target_timeframe,
                        },
                        raw_output_text=None,
                        error_message=f"Signal validation/persistence error: {exc}",
                        signal_id=None,
                        created_at=eval_now,
                    )
                    session.add(run_row)
                    session.commit()
                    outcomes.append(
                        AgentRunOutcome(
                            agent_run_id=run_row.id,
                            symbol=sym,
                            timeframe=target_timeframe,
                            provider=run_row.provider,
                            model_name=run_row.model_name,
                            status=run_row.status,
                            latency_ms=0,
                            error_message=run_row.error_message,
                        )
                    )
                except Exception as exc:
                    session.rollback()
                    run_row = AgentRunRow(
                        symbol=sym,
                        timeframe=target_timeframe,
                        provider=self._agent_runner.provider_name,
                        model_name=self._agent_runner.model_name,
                        status="PROVIDER_ERROR",
                        latency_ms=0,
                        input_context_json={
                            "symbol": sym,
                            "timeframe": target_timeframe,
                        },
                        raw_output_text=None,
                        error_message=f"Market data or execution error: {exc}",
                        signal_id=None,
                        created_at=eval_now,
                    )
                    session.add(run_row)
                    session.commit()
                    outcomes.append(
                        AgentRunOutcome(
                            agent_run_id=run_row.id,
                            symbol=sym,
                            timeframe=target_timeframe,
                            provider=run_row.provider,
                            model_name=run_row.model_name,
                            status=run_row.status,
                            latency_ms=0,
                            error_message=run_row.error_message,
                        )
                    )

            if self._notifier is not None:
                attempted = [item for item in outcomes if item.status != "SKIPPED"]
                failed = [
                    item
                    for item in attempted
                    if item.status in ("PROVIDER_ERROR", "VALIDATION_ERROR")
                ]
                if failed:
                    summary_lines = []
                    for item in failed:
                        code_label = (
                            f"HTTP {item.error_status_code}"
                            if item.error_status_code is not None
                            else item.status
                        )
                        detail_snippet = (item.error_message or "Sem detalhes.")[:120]
                        summary_lines.append(
                            f"{item.symbol} [{item.model_name}] ({code_label}): {detail_snippet}"
                        )
                    has_provider_errors = any(
                        item.status == "PROVIDER_ERROR" for item in failed
                    )
                    has_validation_errors = any(
                        item.status == "VALIDATION_ERROR" for item in failed
                    )
                    if has_validation_errors and not has_provider_errors:
                        context_label = (
                            f"Erro de Validação AI ({len(failed)}/{len(attempted)} ativos)"
                        )
                    elif len(failed) == len(attempted):
                        context_label = "Ciclo de Análise AI"
                    else:
                        context_label = f"Falha LLM ({len(failed)}/{len(attempted)} ativos)"
                    self._notifier.notify_error(
                        context_label,
                        "\n".join(summary_lines),
                    )

            return AnalysisCycleResult(
                skipped_locked=False,
                kill_switch_active=False,
                timeframe=target_timeframe,
                items=outcomes,
            )
