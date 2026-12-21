"""SQLite-backed PaperBroker implementing SPEC.md Section 5 in exact Decimal."""

import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Iterator, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db.models import (
    BotConfigRow,
    OrderRow,
    PaperAccountRow,
    PaperPositionRow,
    PortfolioSnapshotRow,
)
from app.db.session import ensure_bot_config, ensure_paper_account
from app.execution.base import (
    BrokerExecutionError,
    DuplicateSignalOrderError,
    ExecutionBroker,
    ExecutionResult,
    InsufficientBalanceError,
    InsufficientPositionError,
    MarkToMarketReport,
    OpenPositionView,
    OrderRequest,
    PositionAlreadyClosedError,
    PositionNotFoundError,
    BalanceSnapshot,
)
from app.market_data import TickerQuote

_QUANT_8 = Decimal("0.00000001")


def _q8(value: Decimal) -> Decimal:
    return value.quantize(_QUANT_8, rounding=ROUND_HALF_UP)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PaperBroker(ExecutionBroker):
    """Deterministic Spot paper-trading broker persisted in SQLite/SQLAlchemy."""

    def __init__(
        self,
        session_factory: sessionmaker,
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self.fee_rate: Decimal = settings.paper_fee_rate
        self.slippage_rate: Decimal = settings.paper_slippage_rate

    @contextmanager
    def _session_scope(
        self, external_session: Optional[Session] = None
    ) -> Iterator[Session]:
        if external_session is not None:
            yield external_session
            return
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def submit_order(
        self,
        request: OrderRequest,
        ticker: TickerQuote,
        session: Optional[Session] = None,
        now: Optional[datetime] = None,
    ) -> ExecutionResult:
        """Execute a Spot BUY or SELL order in simulation with slippage & fee."""
        if request.symbol != ticker.symbol:
            raise BrokerExecutionError(
                f"Ticker symbol '{ticker.symbol}' does not match order symbol '{request.symbol}'."
            )

        exec_now = now or _utcnow()
        if exec_now.tzinfo is None:
            exec_now = exec_now.replace(tzinfo=timezone.utc)
        else:
            exec_now = exec_now.astimezone(timezone.utc)

        with self._session_scope(session) as db:
            account = ensure_paper_account(db, self._settings)
            self._roll_daily_window_if_needed(account, db, {ticker.symbol: ticker}, exec_now)

            if request.side == "BUY":
                result = self._execute_buy(db, account, request, ticker, exec_now)
            else:
                result = self._execute_sell(db, account, request, ticker, exec_now)

            self._create_snapshot(db, account, {ticker.symbol: ticker}, exec_now)
            return result

    def get_balances(
        self,
        tickers: Optional[Dict[str, TickerQuote]] = None,
        session: Optional[Session] = None,
    ) -> BalanceSnapshot:
        """Compute Spot balances, equity, unrealized/realized PnL, and daily drawdown."""
        with self._session_scope(session) as db:
            account = ensure_paper_account(db, self._settings)
            return self._compute_balance_snapshot(db, account, tickers or {})

    def get_open_positions(
        self,
        tickers: Optional[Dict[str, TickerQuote]] = None,
        session: Optional[Session] = None,
    ) -> List[OpenPositionView]:
        """List all OPEN paper Spot positions valued against provided tickers (or entry_price)."""
        with self._session_scope(session) as db:
            return self._build_open_position_views(db, tickers or {})

    def close_position_by_id(
        self,
        position_id: str,
        ticker: TickerQuote,
        trigger_source: str = "MANUAL",
        close_reason: str = "MANUAL",
        session: Optional[Session] = None,
        now: Optional[datetime] = None,
    ) -> Tuple[ExecutionResult, BalanceSnapshot]:
        """Close one specific OPEN Spot position by ID and return (ExecutionResult, BalanceSnapshot)."""
        exec_now = now or _utcnow()
        if exec_now.tzinfo is None:
            exec_now = exec_now.replace(tzinfo=timezone.utc)
        else:
            exec_now = exec_now.astimezone(timezone.utc)

        with self._session_scope(session) as db:
            pos = db.get(PaperPositionRow, position_id)
            if pos is None:
                raise PositionNotFoundError(f"Position '{position_id}' not found.")
            if pos.status != "OPEN":
                raise PositionAlreadyClosedError(
                    f"Position '{position_id}' is already closed."
                )
            if pos.symbol != ticker.symbol:
                raise BrokerExecutionError(
                    f"Ticker symbol '{ticker.symbol}' does not match position symbol '{pos.symbol}'."
                )

            account = ensure_paper_account(db, self._settings)
            tickers_map = {ticker.symbol: ticker}
            self._roll_daily_window_if_needed(account, db, tickers_map, exec_now)
            result = self._close_specific_position(
                db=db,
                account=account,
                pos=pos,
                ticker=ticker,
                trigger_source=trigger_source,
                close_reason=close_reason,
                exec_now=exec_now,
            )
            self._create_snapshot(db, account, tickers_map, exec_now)
            balance = self._compute_balance_snapshot(db, account, tickers_map)
            return result, balance

    def evaluate_open_positions(
        self,
        tickers: Dict[str, TickerQuote],
        session: Optional[Session] = None,
        now: Optional[datetime] = None,
    ) -> MarkToMarketReport:
        """Evaluate open positions for SL/TP triggers and daily drawdown kill-switch."""
        eval_now = now or _utcnow()
        if eval_now.tzinfo is None:
            eval_now = eval_now.replace(tzinfo=timezone.utc)
        else:
            eval_now = eval_now.astimezone(timezone.utc)

        with self._session_scope(session) as db:
            account = ensure_paper_account(db, self._settings)
            bot_config = ensure_bot_config(db, self._settings)
            self._roll_daily_window_if_needed(account, db, tickers, eval_now)

            open_positions = list(
                db.scalars(
                    select(PaperPositionRow)
                    .where(PaperPositionRow.status == "OPEN")
                    .order_by(PaperPositionRow.opened_at.asc())
                ).all()
            )

            closed_orders: List[ExecutionResult] = []
            stop_loss_triggered = 0
            take_profit_triggered = 0

            for pos in open_positions:
                ticker = tickers.get(pos.symbol)
                if ticker is None:
                    continue

                trigger_source: Optional[str] = None
                if (
                    pos.stop_loss_price is not None
                    and ticker.bid <= pos.stop_loss_price
                ):
                    trigger_source = "STOP_LOSS"
                    stop_loss_triggered += 1
                elif (
                    pos.take_profit_price is not None
                    and ticker.bid >= pos.take_profit_price
                ):
                    trigger_source = "TAKE_PROFIT"
                    take_profit_triggered += 1

                if trigger_source is not None:
                    closed_res = self._close_specific_position(
                        db=db,
                        account=account,
                        pos=pos,
                        ticker=ticker,
                        trigger_source=trigger_source,
                        close_reason=trigger_source,
                        exec_now=eval_now,
                    )
                    closed_orders.append(closed_res)

            balance = self._compute_balance_snapshot(db, account, tickers)
            kill_switch_triggered = False
            if (
                balance.daily_drawdown_pct >= bot_config.max_daily_drawdown_pct
                and not bot_config.kill_switch
            ):
                bot_config.kill_switch = True
                bot_config.kill_switch_reason = (
                    f"Automatic kill switch: daily drawdown {balance.daily_drawdown_pct:.4f} "
                    f">= limit {bot_config.max_daily_drawdown_pct:.4f}."
                )
                bot_config.kill_switch_triggered_at = eval_now
                bot_config.updated_by = "paper_risk_monitor"
                kill_switch_triggered = True

            snapshot = self._create_snapshot(db, account, tickers, eval_now)
            return MarkToMarketReport(
                closed_orders=closed_orders,
                stop_loss_triggered=stop_loss_triggered,
                take_profit_triggered=take_profit_triggered,
                kill_switch_triggered=kill_switch_triggered,
                balance=balance,
                snapshot_id=snapshot.id,
            )

    def _execute_buy(
        self,
        db: Session,
        account: PaperAccountRow,
        request: OrderRequest,
        ticker: TickerQuote,
        exec_now: datetime,
    ) -> ExecutionResult:
        fill_price = _q8(ticker.ask * (Decimal("1") + self.slippage_rate))
        if fill_price <= Decimal("0"):
            raise BrokerExecutionError("Calculated BUY fill price must be > 0.")

        if request.notional_quote is not None:
            notional_quote = _q8(request.notional_quote)
            quantity = _q8(notional_quote / fill_price)
        elif request.quantity is not None:
            quantity = _q8(request.quantity)
            notional_quote = _q8(quantity * fill_price)
        else:
            raise BrokerExecutionError(
                "BUY order requires either notional_quote or quantity."
            )

        if quantity <= Decimal("0") or notional_quote <= Decimal("0"):
            raise BrokerExecutionError("Order quantity and notional_quote must be > 0.")

        fee = _q8(notional_quote * self.fee_rate)
        total_cost = _q8(notional_quote + fee)

        if account.available_quote_balance < total_cost:
            raise InsufficientBalanceError(
                f"Available {account.quote_currency} balance {account.available_quote_balance} "
                f"is lower than required cost {total_cost} (notional {notional_quote} + fee {fee})."
            )

        client_order_id = (
            request.client_order_id
            or f"paper-{request.symbol.replace('/', '-')}-{uuid.uuid4().hex[:12]}"
        )
        order = OrderRow(
            signal_id=request.signal_id,
            trigger_source=request.trigger_source,
            trading_mode="PAPER",
            market_type="SPOT",
            exchange_id=self._settings.exchange_id,
            exchange_order_id=f"sim-{uuid.uuid4().hex[:16]}",
            client_order_id=client_order_id,
            symbol=request.symbol,
            side="BUY",
            order_type=request.order_type,
            status="FILLED",
            quantity=quantity,
            filled_quantity=quantity,
            average_fill_price=fill_price,
            stop_loss_price=request.stop_loss_price,
            take_profit_price=request.take_profit_price,
            notional_quote=notional_quote,
            fee=fee,
            fee_currency=account.quote_currency,
            exchange_response={
                "simulated": True,
                "slippage_rate": str(self.slippage_rate),
                "fee_rate": str(self.fee_rate),
                "expected_price": str(ticker.ask),
                "ask": str(ticker.ask),
            },
            submitted_at=exec_now,
            filled_at=exec_now,
        )
        self._flush_order_with_idempotency(db, order)

        account.available_quote_balance = _q8(
            account.available_quote_balance - total_cost
        )

        position = PaperPositionRow(
            symbol=request.symbol,
            status="OPEN",
            quantity=quantity,
            entry_price=fill_price,
            cost_basis_quote=total_cost,
            stop_loss_price=request.stop_loss_price,
            take_profit_price=request.take_profit_price,
            opened_order_id=order.id,
            universe_source=request.universe_source,
            opened_at=exec_now,
        )
        db.add(position)
        db.flush()

        return ExecutionResult(
            order_id=order.id,
            client_order_id=order.client_order_id,
            signal_id=order.signal_id,
            symbol=order.symbol,
            side="BUY",
            status=order.status,
            trigger_source=order.trigger_source,
            quantity=order.quantity,
            fill_price=fill_price,
            notional_quote=order.notional_quote,
            fee=order.fee,
            fee_currency=account.quote_currency,
            stop_loss_price=order.stop_loss_price,
            take_profit_price=order.take_profit_price,
            realized_pnl_quote=None,
            realized_pnl_pct=None,
            filled_at=exec_now,
        )

    def _execute_sell(
        self,
        db: Session,
        account: PaperAccountRow,
        request: OrderRequest,
        ticker: TickerQuote,
        exec_now: datetime,
    ) -> ExecutionResult:
        open_positions = list(
            db.scalars(
                select(PaperPositionRow)
                .where(
                    PaperPositionRow.symbol == request.symbol,
                    PaperPositionRow.status == "OPEN",
                )
                .order_by(PaperPositionRow.opened_at.asc())
            ).all()
        )
        if not open_positions:
            raise InsufficientPositionError(
                f"No open Spot position for '{request.symbol}' to sell."
            )

        fill_price = _q8(ticker.bid * (Decimal("1") - self.slippage_rate))
        if fill_price <= Decimal("0"):
            raise BrokerExecutionError("Calculated SELL fill price must be > 0.")

        total_open_qty = _q8(sum((p.quantity for p in open_positions), Decimal("0")))
        if request.quantity is not None:
            sell_quantity = _q8(request.quantity)
            if sell_quantity <= Decimal("0") or sell_quantity > total_open_qty:
                raise InsufficientPositionError(
                    f"Requested sell quantity {sell_quantity} exceeds open quantity {total_open_qty}."
                )
        elif request.notional_quote is not None:
            max_mark_value = _q8(total_open_qty * ticker.bid)
            if request.notional_quote > max_mark_value + Decimal("0.00000001"):
                raise InsufficientPositionError(
                    f"Requested sell notional {request.notional_quote} exceeds open position value {max_mark_value}."
                )
            computed_qty = _q8(request.notional_quote / fill_price)
            sell_quantity = min(computed_qty, total_open_qty)
        else:
            sell_quantity = total_open_qty

        if sell_quantity <= Decimal("0"):
            raise BrokerExecutionError("SELL quantity must be > 0.")

        gross_proceeds = _q8(sell_quantity * fill_price)
        fee = _q8(gross_proceeds * self.fee_rate)
        net_proceeds = _q8(gross_proceeds - fee)

        client_order_id = (
            request.client_order_id
            or f"paper-{request.symbol.replace('/', '-')}-{uuid.uuid4().hex[:12]}"
        )
        order = OrderRow(
            signal_id=request.signal_id,
            trigger_source=request.trigger_source,
            trading_mode="PAPER",
            market_type="SPOT",
            exchange_id=self._settings.exchange_id,
            exchange_order_id=f"sim-{uuid.uuid4().hex[:16]}",
            client_order_id=client_order_id,
            symbol=request.symbol,
            side="SELL",
            order_type=request.order_type,
            status="FILLED",
            quantity=sell_quantity,
            filled_quantity=sell_quantity,
            average_fill_price=fill_price,
            notional_quote=gross_proceeds,
            fee=fee,
            fee_currency=account.quote_currency,
            exchange_response={
                "simulated": True,
                "slippage_rate": str(self.slippage_rate),
                "fee_rate": str(self.fee_rate),
                "expected_price": str(ticker.bid),
                "bid": str(ticker.bid),
            },
            submitted_at=exec_now,
            filled_at=exec_now,
        )
        self._flush_order_with_idempotency(db, order)

        close_reason = (
            request.trigger_source
            if request.trigger_source in ("STOP_LOSS", "TAKE_PROFIT", "MANUAL")
            else "SIGNAL"
        )
        total_realized_pnl = Decimal("0")
        total_cost_basis = Decimal("0")
        remaining_to_sell = sell_quantity

        for pos in open_positions:
            if remaining_to_sell <= Decimal("0"):
                break
            if pos.quantity <= remaining_to_sell:
                slice_qty = pos.quantity
                slice_cost = pos.cost_basis_quote
                slice_gross = _q8(slice_qty * fill_price)
                slice_fee = _q8(slice_gross * self.fee_rate)
                slice_pnl = _q8((slice_gross - slice_fee) - slice_cost)

                pos.status = "CLOSED"
                pos.closed_order_id = order.id
                pos.close_reason = close_reason
                pos.exit_price = fill_price
                pos.realized_pnl_quote = slice_pnl
                pos.closed_at = exec_now

                total_realized_pnl += slice_pnl
                total_cost_basis += slice_cost
                remaining_to_sell = _q8(remaining_to_sell - slice_qty)
            else:
                slice_qty = remaining_to_sell
                ratio = slice_qty / pos.quantity
                slice_cost = _q8(pos.cost_basis_quote * ratio)
                slice_gross = _q8(slice_qty * fill_price)
                slice_fee = _q8(slice_gross * self.fee_rate)
                slice_pnl = _q8((slice_gross - slice_fee) - slice_cost)

                pos.quantity = _q8(pos.quantity - slice_qty)
                pos.cost_basis_quote = _q8(pos.cost_basis_quote - slice_cost)

                closed_slice = PaperPositionRow(
                    symbol=pos.symbol,
                    status="CLOSED",
                    quantity=slice_qty,
                    entry_price=pos.entry_price,
                    cost_basis_quote=slice_cost,
                    stop_loss_price=pos.stop_loss_price,
                    take_profit_price=pos.take_profit_price,
                    opened_order_id=pos.opened_order_id,
                    closed_order_id=order.id,
                    close_reason=close_reason,
                    universe_source=pos.universe_source,
                    exit_price=fill_price,
                    realized_pnl_quote=slice_pnl,
                    opened_at=pos.opened_at,
                    closed_at=exec_now,
                )
                db.add(closed_slice)
                total_realized_pnl += slice_pnl
                total_cost_basis += slice_cost
                remaining_to_sell = Decimal("0")

        account.available_quote_balance = _q8(
            account.available_quote_balance + net_proceeds
        )
        account.realized_pnl_quote = _q8(
            account.realized_pnl_quote + total_realized_pnl
        )
        db.flush()

        realized_pnl_pct = (
            _q8((total_realized_pnl / total_cost_basis) * Decimal("100"))
            if total_cost_basis > Decimal("0")
            else None
        )

        return ExecutionResult(
            order_id=order.id,
            client_order_id=order.client_order_id,
            signal_id=order.signal_id,
            symbol=order.symbol,
            side="SELL",
            status=order.status,
            trigger_source=order.trigger_source,
            quantity=order.quantity,
            fill_price=fill_price,
            notional_quote=order.notional_quote,
            fee=order.fee,
            fee_currency=account.quote_currency,
            realized_pnl_quote=_q8(total_realized_pnl),
            realized_pnl_pct=realized_pnl_pct,
            filled_at=exec_now,
        )

    def _close_specific_position(
        self,
        db: Session,
        account: PaperAccountRow,
        pos: PaperPositionRow,
        ticker: TickerQuote,
        trigger_source: str,
        close_reason: str,
        exec_now: datetime,
    ) -> ExecutionResult:
        fill_price = _q8(ticker.bid * (Decimal("1") - self.slippage_rate))
        gross_proceeds = _q8(pos.quantity * fill_price)
        fee = _q8(gross_proceeds * self.fee_rate)
        net_proceeds = _q8(gross_proceeds - fee)
        realized_pnl = _q8(net_proceeds - pos.cost_basis_quote)

        order = OrderRow(
            signal_id=None,
            trigger_source=trigger_source,
            trading_mode="PAPER",
            market_type="SPOT",
            exchange_id=self._settings.exchange_id,
            exchange_order_id=f"sim-{uuid.uuid4().hex[:16]}",
            client_order_id=f"paper-{trigger_source.lower()}-{uuid.uuid4().hex[:12]}",
            symbol=pos.symbol,
            side="SELL",
            order_type="MARKET",
            status="FILLED",
            quantity=pos.quantity,
            filled_quantity=pos.quantity,
            average_fill_price=fill_price,
            notional_quote=gross_proceeds,
            fee=fee,
            fee_currency=account.quote_currency,
            exchange_response={
                "simulated": True,
                "trigger_source": trigger_source,
                "manual_close": trigger_source == "MANUAL",
                "expected_price": str(ticker.bid),
                "bid": str(ticker.bid),
            },
            submitted_at=exec_now,
            filled_at=exec_now,
        )
        db.add(order)
        db.flush()

        pos.status = "CLOSED"
        pos.closed_order_id = order.id
        pos.close_reason = close_reason
        pos.exit_price = fill_price
        pos.realized_pnl_quote = realized_pnl
        pos.closed_at = exec_now

        account.available_quote_balance = _q8(
            account.available_quote_balance + net_proceeds
        )
        account.realized_pnl_quote = _q8(account.realized_pnl_quote + realized_pnl)
        db.flush()

        realized_pnl_pct = (
            _q8((realized_pnl / pos.cost_basis_quote) * Decimal("100"))
            if pos.cost_basis_quote > Decimal("0")
            else None
        )

        return ExecutionResult(
            order_id=order.id,
            client_order_id=order.client_order_id,
            signal_id=None,
            symbol=order.symbol,
            side="SELL",
            status=order.status,
            trigger_source=order.trigger_source,
            quantity=order.quantity,
            fill_price=fill_price,
            notional_quote=order.notional_quote,
            fee=order.fee,
            fee_currency=account.quote_currency,
            realized_pnl_quote=realized_pnl,
            realized_pnl_pct=realized_pnl_pct,
            filled_at=exec_now,
        )

    @staticmethod
    def _flush_order_with_idempotency(db: Session, order: OrderRow) -> None:
        try:
            with db.begin_nested():
                db.add(order)
                db.flush()
        except IntegrityError as exc:
            if order.signal_id is not None:
                existing = db.scalars(
                    select(OrderRow).where(OrderRow.signal_id == order.signal_id)
                ).first()
                if existing is not None:
                    raise DuplicateSignalOrderError(
                        f"Order already exists for signal_id='{order.signal_id}'."
                    ) from exc
            raise BrokerExecutionError(f"Database integrity error creating order: {exc}") from exc

    def _build_open_position_views(
        self, db: Session, tickers: Dict[str, TickerQuote]
    ) -> List[OpenPositionView]:
        rows = list(
            db.scalars(
                select(PaperPositionRow)
                .where(PaperPositionRow.status == "OPEN")
                .order_by(PaperPositionRow.opened_at.asc())
            ).all()
        )
        views: List[OpenPositionView] = []
        for pos in rows:
            ticker = tickers.get(pos.symbol)
            current_price = ticker.last if ticker is not None else pos.entry_price
            market_value = _q8(pos.quantity * current_price)
            unrealized_pnl = _q8(market_value - pos.cost_basis_quote)
            unrealized_pnl_pct = (
                _q8((unrealized_pnl / pos.cost_basis_quote) * Decimal("100"))
                if pos.cost_basis_quote > Decimal("0")
                else Decimal("0.00000000")
            )
            views.append(
                OpenPositionView(
                    position_id=pos.id,
                    symbol=pos.symbol,
                    quantity=pos.quantity,
                    entry_price=pos.entry_price,
                    cost_basis_quote=pos.cost_basis_quote,
                    current_price=current_price,
                    market_value_quote=market_value,
                    unrealized_pnl_quote=unrealized_pnl,
                    unrealized_pnl_pct=unrealized_pnl_pct,
                    stop_loss_price=pos.stop_loss_price,
                    take_profit_price=pos.take_profit_price,
                    opened_at=pos.opened_at,
                )
            )
        return views

    def _compute_balance_snapshot(
        self,
        db: Session,
        account: PaperAccountRow,
        tickers: Dict[str, TickerQuote],
    ) -> BalanceSnapshot:
        views = self._build_open_position_views(db, tickers)
        allocated = _q8(sum((v.market_value_quote for v in views), Decimal("0")))
        unrealized = _q8(sum((v.unrealized_pnl_quote for v in views), Decimal("0")))
        total_equity = _q8(account.available_quote_balance + allocated)
        daily_pnl = _q8(total_equity - account.daily_start_equity_quote)
        if total_equity < account.daily_start_equity_quote:
            drawdown = _q8(
                (account.daily_start_equity_quote - total_equity)
                / account.daily_start_equity_quote
            )
        else:
            drawdown = Decimal("0.00000000")

        return BalanceSnapshot(
            quote_currency=account.quote_currency,
            initial_balance_quote=account.initial_balance_quote,
            available_quote_balance=account.available_quote_balance,
            allocated_quote_value=allocated,
            total_equity_quote=total_equity,
            daily_start_equity_quote=account.daily_start_equity_quote,
            daily_pnl_quote=daily_pnl,
            daily_drawdown_pct=drawdown,
            realized_pnl_quote=account.realized_pnl_quote,
            unrealized_pnl_quote=unrealized,
        )

    def _roll_daily_window_if_needed(
        self,
        account: PaperAccountRow,
        db: Session,
        tickers: Dict[str, TickerQuote],
        now: datetime,
    ) -> None:
        today_str = now.strftime("%Y-%m-%d")
        if account.daily_start_date != today_str:
            balance = self._compute_balance_snapshot(db, account, tickers)
            if balance.total_equity_quote > Decimal("0"):
                account.daily_start_equity_quote = balance.total_equity_quote
            account.daily_start_date = today_str

    def _create_snapshot(
        self,
        db: Session,
        account: PaperAccountRow,
        tickers: Dict[str, TickerQuote],
        now: datetime,
    ) -> PortfolioSnapshotRow:
        views = self._build_open_position_views(db, tickers)
        balance = self._compute_balance_snapshot(db, account, tickers)
        serialized_positions = [
            {
                "position_id": v.position_id,
                "symbol": v.symbol,
                "quantity": str(v.quantity),
                "entry_price": str(v.entry_price),
                "current_price": str(v.current_price),
                "market_value_quote": str(v.market_value_quote),
                "unrealized_pnl_quote": str(v.unrealized_pnl_quote),
                "unrealized_pnl_pct": str(v.unrealized_pnl_pct),
                "stop_loss_price": str(v.stop_loss_price)
                if v.stop_loss_price is not None
                else None,
                "take_profit_price": str(v.take_profit_price)
                if v.take_profit_price is not None
                else None,
            }
            for v in views
        ]
        snapshot = PortfolioSnapshotRow(
            trading_mode="PAPER",
            quote_currency=account.quote_currency,
            total_equity_quote=balance.total_equity_quote,
            available_quote_balance=balance.available_quote_balance,
            allocated_quote_value=balance.allocated_quote_value,
            daily_start_equity_quote=balance.daily_start_equity_quote,
            daily_pnl_quote=balance.daily_pnl_quote,
            daily_drawdown_pct=balance.daily_drawdown_pct,
            positions=serialized_positions,
            snapshot_at=now,
        )
        db.add(snapshot)
        db.flush()
        return snapshot
