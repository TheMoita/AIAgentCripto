"""Deterministic anomaly detector that wakes the LLM agent on sharp moves."""

from collections import deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import logging
import threading
from typing import Any, Collection, Deque, Dict, List, Mapping, Optional, Tuple

from app.market_data import TickerQuote
from app.models import _normalize_symbol
from app.risk_engine import compute_sl_cooldown_remaining

logger = logging.getLogger(__name__)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class HybridTriggerEvent:
    """Single-symbol market anomaly authorized to trigger isolated LLM analysis."""

    symbol: str
    pct_change: Decimal
    direction: str
    reference_price: Decimal
    current_price: Decimal
    window_minutes: int
    triggered_at: datetime
    reason: str

    @property
    def telegram_note(self) -> str:
        """Discreet Portuguese label appended to open/close Telegram notifications."""
        return (
            f"Evento híbrido: {self.pct_change:+.2f}% em {self.window_minutes}m"
        )


class HybridTriggerDetector:
    """Sliding-window price anomaly detector with cooldown, cycle proximity, and daily caps."""

    def __init__(
        self,
        enabled: bool = True,
        price_change_pct: float = 3.0,
        window_minutes: int = 60,
        cooldown_minutes: int = 120,
        skip_near_cycle_minutes: int = 15,
        max_triggers_per_day: int = 8,
    ) -> None:
        self._enabled = bool(enabled)
        self._threshold_pct = Decimal(str(price_change_pct))
        self._window_minutes = max(1, int(window_minutes))
        self._cooldown_minutes = max(1, int(cooldown_minutes))
        self._skip_near_cycle_minutes = max(0, int(skip_near_cycle_minutes))
        self._max_triggers_per_day = max(0, int(max_triggers_per_day))

        self._lock = threading.Lock()
        self._history: Dict[str, Deque[Tuple[datetime, Decimal]]] = {}
        self._last_triggered_at: Dict[str, datetime] = {}
        self._previous_triggered_at: Dict[str, Optional[datetime]] = {}
        self._last_event: Optional[HybridTriggerEvent] = None
        self._previous_event: Optional[HybridTriggerEvent] = None
        self._daily_date: Optional[date] = None
        self._daily_count: int = 0

    def _roll_daily_counter_locked(self, utc_day: date) -> None:
        if self._daily_date != utc_day:
            self._daily_date = utc_day
            self._daily_count = 0

    def _update_window_locked(
        self, symbol: str, eval_now: datetime, price: Decimal
    ) -> Deque[Tuple[datetime, Decimal]]:
        samples = self._history.setdefault(symbol, deque())
        cutoff = eval_now - timedelta(minutes=self._window_minutes)
        while samples and samples[0][0] < cutoff:
            samples.popleft()
        samples.append((eval_now, price))
        return samples

    @staticmethod
    def _compute_window_change(
        samples: Deque[Tuple[datetime, Decimal]], current_price: Decimal
    ) -> Optional[Tuple[Decimal, Decimal]]:
        """Return largest magnitude (pct_change, reference_price) inside the window."""
        if len(samples) < 2 or current_price <= Decimal("0"):
            return None

        positive_prices = [price for _, price in samples if price > Decimal("0")]
        if not positive_prices:
            return None

        min_price = min(positive_prices)
        max_price = max(positive_prices)
        up_pct = ((current_price - min_price) / min_price) * Decimal("100")
        down_pct = ((current_price - max_price) / max_price) * Decimal("100")

        if abs(up_pct) >= abs(down_pct):
            return (up_pct, min_price)
        return (down_pct, max_price)

    def _near_regular_cycle_reason(
        self,
        eval_now: datetime,
        last_cycle_at: Optional[datetime],
        next_cycle_at: Optional[datetime],
    ) -> Optional[str]:
        if self._skip_near_cycle_minutes <= 0:
            return None
        margin = timedelta(minutes=self._skip_near_cycle_minutes)

        if last_cycle_at is not None:
            last_utc = _ensure_utc(last_cycle_at)
            elapsed = eval_now - last_utc
            if timedelta(0) <= elapsed <= margin:
                mins = int(elapsed.total_seconds() // 60)
                return f"regular 4h cycle ran {mins}m ago"

        if next_cycle_at is not None:
            next_utc = _ensure_utc(next_cycle_at)
            remaining = next_utc - eval_now
            if timedelta(0) <= remaining <= margin:
                mins = int(remaining.total_seconds() // 60)
                return f"regular 4h cycle starts in {mins}m"

        return None

    def revert_trigger(self, symbol: str) -> None:
        """Roll back the most recent trigger authorization if lock reservation loses a race."""
        with self._lock:
            if self._daily_count > 0:
                self._daily_count -= 1
            if symbol in self._previous_triggered_at:
                prev = self._previous_triggered_at.pop(symbol)
                if prev is None:
                    self._last_triggered_at.pop(symbol, None)
                else:
                    self._last_triggered_at[symbol] = prev
            if self._last_event is not None and self._last_event.symbol == symbol:
                self._last_event = self._previous_event
                self._previous_event = None

    def get_status(self, now: Optional[datetime] = None) -> Dict[str, Any]:
        """Return current hybrid trigger quota and last authorized event (UTC day rolled)."""
        eval_now = _ensure_utc(now or datetime.now(timezone.utc))
        with self._lock:
            self._roll_daily_counter_locked(eval_now.date())
            last_event = self._last_event
            return {
                "enabled": self._enabled,
                "triggers_used_today": self._daily_count,
                "max_triggers_per_day": self._max_triggers_per_day,
                "price_change_pct_threshold": float(self._threshold_pct),
                "window_minutes": self._window_minutes,
                "cooldown_minutes": self._cooldown_minutes,
                "last_trigger_at": last_event.triggered_at if last_event else None,
                "last_trigger_symbol": last_event.symbol if last_event else None,
                "last_trigger_reason": last_event.reason if last_event else None,
            }

    def get_daily_count(self, now: Optional[datetime] = None) -> int:
        eval_now = _ensure_utc(now or datetime.now(timezone.utc))
        with self._lock:
            self._roll_daily_counter_locked(eval_now.date())
            return self._daily_count

    def evaluate_tickers(
        self,
        tickers: Mapping[str, TickerQuote],
        now: Optional[datetime] = None,
        is_cycle_running: bool = False,
        kill_switch_active: bool = False,
        last_cycle_at: Optional[datetime] = None,
        next_cycle_at: Optional[datetime] = None,
        open_position_symbols: Collection[str] = (),
        last_stop_loss_timestamps: Optional[Mapping[str, datetime]] = None,
        sl_cooldown_hours: int = 0,
        pause_new_entries: bool = False,
    ) -> List[HybridTriggerEvent]:
        """Update sliding windows and authorize at most one anomaly event if guardrails pass."""
        eval_now = _ensure_utc(now or datetime.now(timezone.utc))
        open_pos_set = {_normalize_symbol(sym) for sym in open_position_symbols}
        sl_map = last_stop_loss_timestamps or {}
        candidates: List[Tuple[Decimal, str, Decimal, Decimal]] = []

        with self._lock:
            self._roll_daily_counter_locked(eval_now.date())

            for symbol in sorted(tickers.keys()):
                quote = tickers[symbol]
                if quote.last <= Decimal("0"):
                    continue
                samples = self._update_window_locked(symbol, eval_now, quote.last)
                change = self._compute_window_change(samples, quote.last)
                if change is None:
                    continue
                pct_change, ref_price = change
                if abs(pct_change) >= self._threshold_pct:
                    candidates.append((pct_change, symbol, ref_price, quote.last))

            if not candidates:
                return []

            # Prioritize open positions first, then largest |pct_change| move, then symbol name.
            candidates.sort(
                key=lambda item: (
                    0 if _normalize_symbol(item[1]) in open_pos_set else 1,
                    -abs(item[0]),
                    item[1],
                )
            )

            if not self._enabled:
                logger.info(
                    "Hybrid trigger suppressed for %s: HYBRID_TRIGGER_ENABLED=false",
                    ", ".join(item[1] for item in candidates),
                )
                return []

            if kill_switch_active:
                logger.info(
                    "Hybrid trigger suppressed for %s: kill_switch is active",
                    ", ".join(item[1] for item in candidates),
                )
                return []

            if is_cycle_running:
                logger.info(
                    "Hybrid trigger suppressed for %s: analysis cycle already running",
                    ", ".join(item[1] for item in candidates),
                )
                return []

            proximity_reason = self._near_regular_cycle_reason(
                eval_now, last_cycle_at=last_cycle_at, next_cycle_at=next_cycle_at
            )
            if proximity_reason is not None:
                logger.info(
                    "Hybrid trigger suppressed for %s: %s (margin=%sm)",
                    ", ".join(item[1] for item in candidates),
                    proximity_reason,
                    self._skip_near_cycle_minutes,
                )
                return []

            if self._daily_count >= self._max_triggers_per_day:
                logger.info(
                    "Hybrid trigger suppressed for %s: daily cap reached (%s/%s UTC)",
                    ", ".join(item[1] for item in candidates),
                    self._daily_count,
                    self._max_triggers_per_day,
                )
                return []

            cooldown_delta = timedelta(minutes=self._cooldown_minutes)
            for pct_change, symbol, ref_price, current_price in candidates:
                has_open_position = _normalize_symbol(symbol) in open_pos_set
                if pause_new_entries and not has_open_position:
                    logger.info(
                        "Hybrid trigger suppressed for %s (%+.2f%% in %sm): skipped: new entries paused",
                        symbol,
                        float(pct_change),
                        self._window_minutes,
                    )
                    continue
                if not has_open_position:
                    sl_remaining = compute_sl_cooldown_remaining(
                        symbol=symbol,
                        last_stop_loss_timestamps=sl_map,
                        sl_cooldown_hours=sl_cooldown_hours,
                        now=eval_now,
                    )
                    if sl_remaining is not None:
                        remaining_min = int(max(0.0, sl_remaining.total_seconds() // 60))
                        logger.info(
                            "Hybrid trigger suppressed for %s (%+.2f%% in %sm): suppressed: sl_cooldown (%sm remaining of %sh)",
                            symbol,
                            float(pct_change),
                            self._window_minutes,
                            remaining_min,
                            sl_cooldown_hours,
                        )
                        continue

                last_sym_trigger = self._last_triggered_at.get(symbol)
                if last_sym_trigger is not None and (eval_now - last_sym_trigger) < cooldown_delta:
                    remaining_min = int(
                        max(
                            0.0,
                            (cooldown_delta - (eval_now - last_sym_trigger)).total_seconds()
                            // 60,
                        )
                    )
                    logger.info(
                        "Hybrid trigger suppressed for %s (%+.2f%% in %sm): symbol cooldown active (%sm remaining)",
                        symbol,
                        float(pct_change),
                        self._window_minutes,
                        remaining_min,
                    )
                    continue

                self._previous_triggered_at[symbol] = last_sym_trigger
                self._last_triggered_at[symbol] = eval_now
                self._daily_count += 1
                direction = "UP" if pct_change >= Decimal("0") else "DOWN"
                reason = f"{pct_change:+.2f}% in {self._window_minutes}m"
                event = HybridTriggerEvent(
                    symbol=symbol,
                    pct_change=pct_change.quantize(Decimal("0.01")),
                    direction=direction,
                    reference_price=ref_price,
                    current_price=current_price,
                    window_minutes=self._window_minutes,
                    triggered_at=eval_now,
                    reason=reason,
                )
                self._previous_event = self._last_event
                self._last_event = event
                deferred = [item[1] for item in candidates if item[1] != symbol]
                if deferred:
                    logger.info(
                        "Hybrid trigger capped at 1 per tick: deferred %s in favor of %s (open_pos=%s)",
                        ", ".join(deferred),
                        symbol,
                        has_open_position,
                    )
                logger.info(
                    "Hybrid trigger authorized for %s (%s, open_pos=%s, ref=%s, last=%s, daily=%s/%s)",
                    symbol,
                    reason,
                    has_open_position,
                    ref_price,
                    current_price,
                    self._daily_count,
                    self._max_triggers_per_day,
                )
                return [event]

            return []
