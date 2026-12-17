"""Dual-job background scheduler and manual cycle orchestrator for Phase 3."""

import logging
import threading
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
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
from app.services.telegram_notifier import TelegramNotifier, notify_execution_result
from app.services.trading_service import expire_stale_signals

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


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
    ) -> None:
        self._settings = settings
        self._session_factory = session_factory
        self._broker = broker
        self._market_data = market_data
        self._agent_runner = agent_runner
        self._scanner = scanner or DynamicMarketScanner(market_data)
        self._notifier = notifier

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
        while not self._stop_event.wait(timeout=interval_seconds):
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
                    all_syms = sorted(whitelist_syms | open_pos_syms)
                    tickers = {}
                    for sym in all_syms:
                        try:
                            tickers[sym] = self._market_data.fetch_ticker(
                                sym,
                                allow_dynamic=(sym not in whitelist_syms),
                            )
                        except Exception:
                            logger.warning(
                                "monitor_job failed fetching ticker for '%s'; skipping symbol.",
                                sym,
                                exc_info=True,
                            )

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

                return MonitorCycleResult(
                    skipped_locked=False,
                    expired_signals_count=expired_count,
                    mark_to_market=report,
                )
        finally:
            self._monitor_lock.release()

    def run_analysis_cycle(
        self,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
        now: Optional[datetime] = None,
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
    ) -> AnalysisCycleResult:
        """Execute an analysis cycle whose lock was already acquired via reserve_analysis_cycle."""
        target_timeframe = (timeframe or self._settings.analysis_timeframe).strip()
        try:
            return self._run_analysis_cycle_locked(
                symbol=symbol,
                timeframe=target_timeframe,
                now=now,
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
    ) -> AnalysisCycleResult:
        target_timeframe = (timeframe or self._settings.analysis_timeframe).strip()
        eval_now = now or _utcnow()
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
                    )
                    session.commit()
                    outcomes.append(outcome)
                    if (
                        self._notifier is not None
                        and outcome.execution_result is not None
                    ):
                        notify_execution_result(
                            self._notifier,
                            outcome.execution_result,
                            self._settings.trading_mode,
                            reason=outcome.signal_reasoning or "",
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
                if attempted and all(
                    item.status in ("PROVIDER_ERROR", "VALIDATION_ERROR")
                    for item in attempted
                ):
                    last_error = attempted[-1].error_message or "Sem detalhes."
                    self._notifier.notify_error(
                        "Ciclo de Análise AI",
                        f"Todos os {len(attempted)} pares falharam ({target_timeframe}). Último erro: {last_error}",
                    )

            return AnalysisCycleResult(
                skipped_locked=False,
                kill_switch_active=False,
                timeframe=target_timeframe,
                items=outcomes,
            )
