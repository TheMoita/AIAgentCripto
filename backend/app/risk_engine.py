"""Deterministic Spot-only risk engine aligned with SPEC.md Section 4."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Mapping, Optional

from app.models import (
    PortfolioState,
    RiskConfig,
    RiskDecision,
    RiskViolationCode,
    TradeSignal,
    _normalize_symbol,
    parse_ai_signal_json,
)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_sl_cooldown_remaining(
    symbol: str,
    last_stop_loss_timestamps: Mapping[str, datetime],
    sl_cooldown_hours: int,
    now: datetime,
) -> Optional[timedelta]:
    """Return remaining STOP_LOSS cooldown duration for a symbol, or None if inactive/expired."""
    if sl_cooldown_hours <= 0 or not last_stop_loss_timestamps:
        return None
    norm_symbol = _normalize_symbol(symbol)
    last_sl_ts = last_stop_loss_timestamps.get(norm_symbol)
    if last_sl_ts is None:
        last_sl_ts = last_stop_loss_timestamps.get(symbol)
    if last_sl_ts is None:
        for key, ts in last_stop_loss_timestamps.items():
            if _normalize_symbol(key) == norm_symbol:
                last_sl_ts = ts
                break
    if last_sl_ts is None:
        return None

    eval_now = _ensure_utc(now)
    sl_ts_utc = _ensure_utc(last_sl_ts)
    sl_cooldown = timedelta(hours=sl_cooldown_hours)
    sl_elapsed = eval_now - sl_ts_utc
    if sl_elapsed < sl_cooldown:
        return sl_cooldown - sl_elapsed
    return None


class RiskEngine:
    """Evaluates strict trade signals deterministically before any execution."""

    def __init__(self, config: RiskConfig) -> None:
        self.config = config

    @staticmethod
    def compute_daily_drawdown_pct(portfolio: PortfolioState) -> Decimal:
        """Compute current intraday drawdown ratio in [0, 1]."""
        if portfolio.total_equity_quote >= portfolio.daily_start_equity_quote:
            return Decimal("0")
        return (
            portfolio.daily_start_equity_quote - portfolio.total_equity_quote
        ) / portfolio.daily_start_equity_quote

    def evaluate_raw_json(
        self,
        raw_json: str,
        portfolio: PortfolioState,
        now: Optional[datetime] = None,
    ) -> RiskDecision:
        """Parse strict JSON signal and evaluate it against all risk rules."""
        signal = parse_ai_signal_json(raw_json)
        return self.evaluate(signal, portfolio, now=now)

    def evaluate(
        self,
        signal: TradeSignal,
        portfolio: PortfolioState,
        now: Optional[datetime] = None,
    ) -> RiskDecision:
        """Run all deterministic risk rules against a TradeSignal and PortfolioState."""
        eval_now = now or datetime.now(timezone.utc)
        if eval_now.tzinfo is None:
            eval_now = eval_now.replace(tzinfo=timezone.utc)
        else:
            eval_now = eval_now.astimezone(timezone.utc)

        codes: List[RiskViolationCode] = []
        reasons: List[str] = []

        def reject(code: RiskViolationCode, reason: str) -> None:
            codes.append(code)
            reasons.append(reason)

        # 1. Kill switch: blocks new BUY orders; allows manual SELL of existing positions
        if self.config.kill_switch and signal.action == "BUY":
            reject(
                RiskViolationCode.KILL_SWITCH_ACTIVE,
                "Kill switch is active; new BUY orders are blocked (manual SELL allowed).",
            )

        # 2. Defense-in-depth: Spot only & zero leverage
        if signal.market_type != "SPOT":
            reject(
                RiskViolationCode.NON_SPOT_MARKET_FORBIDDEN,
                f"Market type '{signal.market_type}' is forbidden; only SPOT is allowed.",
            )

        if signal.leverage != 1:
            reject(
                RiskViolationCode.LEVERAGE_FORBIDDEN,
                f"Leverage {signal.leverage}x is forbidden; only 1x Spot is allowed.",
            )

        # 3. Pair whitelist
        if signal.symbol not in self.config.pair_whitelist:
            reject(
                RiskViolationCode.PAIR_NOT_WHITELISTED,
                f"Symbol '{signal.symbol}' is not in pair_whitelist.",
            )

        # 4. Daily drawdown limit (blocks new BUY orders and signals kill switch)
        daily_drawdown_pct = self.compute_daily_drawdown_pct(portfolio)
        should_trigger_kill_switch = False
        if daily_drawdown_pct >= self.config.max_daily_drawdown_pct:
            should_trigger_kill_switch = True
            if signal.action == "BUY":
                reject(
                    RiskViolationCode.MAX_DAILY_DRAWDOWN_EXCEEDED,
                    (
                        f"Daily drawdown {daily_drawdown_pct:.4f} reached/exceeded "
                        f"limit {self.config.max_daily_drawdown_pct:.4f}."
                    ),
                )

        approved_notional = Decimal("0")
        stop_loss_distance_pct: Optional[Decimal] = None
        take_profit_distance_pct: Optional[Decimal] = None
        risk_reward_ratio: Optional[Decimal] = None

        # 5. Action-specific deterministic validation
        if signal.action == "BUY":
            if signal.confidence < self.config.min_confidence:
                reject(
                    RiskViolationCode.CONFIDENCE_TOO_LOW,
                    (
                        f"Signal confidence {signal.confidence} is below minimum "
                        f"{self.config.min_confidence}."
                    ),
                )

            current_exposure = portfolio.open_positions_quote.get(
                signal.symbol, Decimal("0")
            )
            open_count = (
                portfolio.open_positions_count
                if portfolio.open_positions_count is not None
                else sum(
                    1 for exposure in portfolio.open_positions_quote.values() if exposure > 0
                )
            )
            if (
                current_exposure <= Decimal("0")
                and open_count >= self.config.max_open_positions
            ):
                reject(
                    RiskViolationCode.MAX_OPEN_POSITIONS_EXCEEDED,
                    (
                        f"Open positions count ({open_count}) reached maximum "
                        f"{self.config.max_open_positions}."
                    ),
                )

            if (
                self.config.symbol_cooldown_minutes > 0
                and signal.symbol in portfolio.last_order_timestamps
            ):
                last_ts = portfolio.last_order_timestamps[signal.symbol]
                cooldown = timedelta(minutes=self.config.symbol_cooldown_minutes)
                elapsed = eval_now - last_ts
                if elapsed < cooldown:
                    remaining_min = int((cooldown - elapsed).total_seconds() // 60) + 1
                    reject(
                        RiskViolationCode.SYMBOL_COOLDOWN_ACTIVE,
                        (
                            f"Cooldown active for '{signal.symbol}': "
                            f"{remaining_min}m remaining of {self.config.symbol_cooldown_minutes}m."
                        ),
                    )

            sl_remaining = compute_sl_cooldown_remaining(
                symbol=signal.symbol,
                last_stop_loss_timestamps=portfolio.last_stop_loss_timestamps,
                sl_cooldown_hours=self.config.sl_cooldown_hours,
                now=eval_now,
            )
            if sl_remaining is not None:
                remaining_hours = int(sl_remaining.total_seconds() // 3600) + 1
                reject(
                    RiskViolationCode.STOP_LOSS_COOLDOWN_ACTIVE,
                    (
                        f"STOP_LOSS cooldown active for '{signal.symbol}': "
                        f"~{remaining_hours}h remaining of {self.config.sl_cooldown_hours}h after recent stop-loss."
                    ),
                )

            requested_notional: Optional[Decimal] = None

            if portfolio.total_equity_quote <= Decimal("0"):
                reject(
                    RiskViolationCode.INSUFFICIENT_EQUITY,
                    "Total portfolio equity must be > 0 for BUY orders.",
                )

            if signal.position_size_quote is not None:
                requested_notional = signal.position_size_quote
            elif signal.position_size_pct is not None:
                requested_notional = (
                    portfolio.total_equity_quote * signal.position_size_pct
                )
            else:
                reject(
                    RiskViolationCode.MISSING_POSITION_SIZE,
                    "BUY signal requires position_size_quote or position_size_pct.",
                )

            if requested_notional is not None:
                if requested_notional <= Decimal("0"):
                    reject(
                        RiskViolationCode.INVALID_POSITION_SIZE,
                        "Requested position size must be > 0.",
                    )
                else:
                    max_allowed = (
                        portfolio.total_equity_quote * self.config.max_position_size_pct
                    )
                    if self.config.max_position_size_quote is not None:
                        max_allowed = min(
                            max_allowed, self.config.max_position_size_quote
                        )

                    projected_exposure = current_exposure + requested_notional

                    if projected_exposure > max_allowed or (
                        signal.position_size_pct is not None
                        and signal.position_size_pct > self.config.max_position_size_pct
                    ):
                        reject(
                            RiskViolationCode.MAX_POSITION_SIZE_EXCEEDED,
                            (
                                f"Projected exposure {projected_exposure} exceeds "
                                f"max allowed position size {max_allowed}."
                            ),
                        )

                    if requested_notional > portfolio.available_quote_balance:
                        reject(
                            RiskViolationCode.INSUFFICIENT_QUOTE_BALANCE,
                            (
                                f"Requested notional {requested_notional} exceeds available "
                                f"Spot quote balance {portfolio.available_quote_balance}."
                            ),
                        )

                    approved_notional = requested_notional

            # Mandatory stop-loss validation on BUY (via stop_loss_pct or entry_price+stop_loss_price)
            if signal.stop_loss_pct is not None:
                if (
                    signal.stop_loss_pct <= Decimal("0")
                    or signal.stop_loss_pct >= Decimal("1")
                ):
                    reject(
                        RiskViolationCode.STOP_LOSS_INVALID_DIRECTION,
                        "For Spot BUY, stop_loss_pct must satisfy 0 < stop_loss_pct < 1.",
                    )
                else:
                    stop_loss_distance_pct = signal.stop_loss_pct
                    if (
                        signal.entry_price is not None
                        and signal.stop_loss_price is not None
                        and (
                            signal.stop_loss_price <= Decimal("0")
                            or signal.stop_loss_price >= signal.entry_price
                        )
                    ):
                        reject(
                            RiskViolationCode.STOP_LOSS_INVALID_DIRECTION,
                            "For Spot BUY, stop_loss_price must satisfy 0 < stop_loss_price < entry_price.",
                        )
            elif signal.stop_loss_price is not None:
                if signal.entry_price is None or signal.entry_price <= Decimal("0"):
                    reject(
                        RiskViolationCode.MISSING_OR_INVALID_ENTRY_PRICE,
                        "BUY signal requires entry_price > 0 to validate stop_loss_price.",
                    )
                elif (
                    signal.stop_loss_price <= Decimal("0")
                    or signal.stop_loss_price >= signal.entry_price
                ):
                    reject(
                        RiskViolationCode.STOP_LOSS_INVALID_DIRECTION,
                        "For Spot BUY, stop_loss_price must satisfy 0 < stop_loss_price < entry_price.",
                    )
                else:
                    stop_loss_distance_pct = (
                        signal.entry_price - signal.stop_loss_price
                    ) / signal.entry_price
            elif self.config.require_stop_loss:
                reject(
                    RiskViolationCode.STOP_LOSS_REQUIRED,
                    "Mandatory stop_loss_price or stop_loss_pct is missing on BUY signal.",
                )

            if stop_loss_distance_pct is not None:
                if stop_loss_distance_pct < self.config.min_stop_loss_pct:
                    reject(
                        RiskViolationCode.STOP_LOSS_TOO_TIGHT,
                        (
                            f"Stop-loss distance {stop_loss_distance_pct:.4f} is tighter "
                            f"than minimum {self.config.min_stop_loss_pct:.4f}."
                        ),
                    )
                if stop_loss_distance_pct > self.config.max_stop_loss_pct:
                    reject(
                        RiskViolationCode.STOP_LOSS_TOO_WIDE,
                        (
                            f"Stop-loss distance {stop_loss_distance_pct:.4f} is wider "
                            f"than maximum {self.config.max_stop_loss_pct:.4f}."
                        ),
                    )

            # Mandatory take-profit & Risk/Reward validation on BUY (SPEC.md Section 3 & 4)
            if signal.take_profit_pct is not None:
                if signal.take_profit_pct <= Decimal("0"):
                    reject(
                        RiskViolationCode.TAKE_PROFIT_INVALID_DIRECTION,
                        "For Spot BUY, take_profit_pct must be > 0.",
                    )
                else:
                    take_profit_distance_pct = signal.take_profit_pct
            elif signal.take_profit_price is not None:
                if signal.entry_price is None or signal.entry_price <= Decimal("0"):
                    if RiskViolationCode.MISSING_OR_INVALID_ENTRY_PRICE not in codes:
                        reject(
                            RiskViolationCode.MISSING_OR_INVALID_ENTRY_PRICE,
                            "BUY signal requires entry_price > 0 to validate take_profit_price.",
                        )
                elif signal.take_profit_price <= signal.entry_price:
                    reject(
                        RiskViolationCode.TAKE_PROFIT_INVALID_DIRECTION,
                        "For Spot BUY, take_profit_price must be > entry_price.",
                    )
                else:
                    take_profit_distance_pct = (
                        signal.take_profit_price - signal.entry_price
                    ) / signal.entry_price
            else:
                reject(
                    RiskViolationCode.TAKE_PROFIT_REQUIRED,
                    "Mandatory take_profit_price or take_profit_pct is missing on BUY signal.",
                )

            if (
                stop_loss_distance_pct is not None
                and stop_loss_distance_pct > Decimal("0")
                and take_profit_distance_pct is not None
                and take_profit_distance_pct > Decimal("0")
            ):
                risk_reward_ratio = take_profit_distance_pct / stop_loss_distance_pct
                if risk_reward_ratio < self.config.min_risk_reward_ratio:
                    reject(
                        RiskViolationCode.RISK_REWARD_TOO_LOW,
                        (
                            f"Risk/Reward ratio {risk_reward_ratio:.4f} is below "
                            f"minimum {self.config.min_risk_reward_ratio:.4f}."
                        ),
                    )

        elif signal.action == "SELL":
            current_exposure = portfolio.open_positions_quote.get(
                signal.symbol, Decimal("0")
            )
            if current_exposure <= Decimal("0"):
                reject(
                    RiskViolationCode.NO_SPOT_POSITION_TO_SELL,
                    f"No open Spot position for '{signal.symbol}' to sell (shorting forbidden).",
                )

            if signal.position_size_quote is not None:
                sell_notional = signal.position_size_quote
            elif signal.position_size_pct is not None:
                sell_notional = current_exposure * signal.position_size_pct
            else:
                sell_notional = current_exposure

            if sell_notional <= Decimal("0"):
                reject(
                    RiskViolationCode.INVALID_POSITION_SIZE,
                    "Requested sell notional must be > 0.",
                )
            elif current_exposure > Decimal("0") and sell_notional > current_exposure:
                reject(
                    RiskViolationCode.SELL_EXCEEDS_SPOT_POSITION,
                    (
                        f"Requested sell notional {sell_notional} exceeds open Spot "
                        f"position {current_exposure} (shorting forbidden)."
                    ),
                )
            else:
                approved_notional = sell_notional

        approved = len(codes) == 0
        executable = approved and signal.action in ("BUY", "SELL")
        if not executable:
            approved_notional = Decimal("0")

        return RiskDecision(
            approved=approved,
            executable=executable,
            action=signal.action,
            symbol=signal.symbol,
            approved_notional_quote=approved_notional,
            daily_drawdown_pct=daily_drawdown_pct,
            stop_loss_distance_pct=stop_loss_distance_pct,
            take_profit_distance_pct=take_profit_distance_pct,
            risk_reward_ratio=risk_reward_ratio,
            should_trigger_kill_switch=should_trigger_kill_switch,
            rejection_codes=codes,
            rejection_reasons=reasons,
        )
