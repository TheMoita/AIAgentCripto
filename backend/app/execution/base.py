"""Abstract ExecutionBroker interface and Decimal execution models."""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Literal, Optional
from typing_extensions import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, PlainSerializer, field_validator

from app.market_data import TickerQuote
from app.models import _normalize_symbol


def ensure_utc_datetime(value: datetime) -> datetime:
    """Normalize naive/offset datetimes to explicit UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def serialize_utc_datetime(value: datetime) -> str:
    """Serialize datetime as RFC 3339 / ISO-8601 UTC string with trailing Z."""
    return ensure_utc_datetime(value).isoformat().replace("+00:00", "Z")


UtcDateTime = Annotated[
    datetime,
    AfterValidator(ensure_utc_datetime),
    PlainSerializer(serialize_utc_datetime, return_type=str, when_used="json"),
]


class BrokerExecutionError(Exception):
    """Base exception for broker execution failures."""


class InsufficientBalanceError(BrokerExecutionError):
    """Raised when Spot quote balance is insufficient for a BUY order."""


class InsufficientPositionError(BrokerExecutionError):
    """Raised when open Spot position quantity is insufficient for a SELL order."""


class DuplicateSignalOrderError(BrokerExecutionError):
    """Raised when an order already exists for the given signal_id (idempotency)."""


class PositionNotFoundError(BrokerExecutionError):
    """Raised when a requested position_id does not exist."""


class PositionAlreadyClosedError(BrokerExecutionError):
    """Raised when attempting to close a position that is no longer OPEN."""


class OrderRequest(BaseModel):
    """Spot order submission request passed to an ExecutionBroker."""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    side: Literal["BUY", "SELL"]
    order_type: Literal["MARKET", "LIMIT", "STOP_LOSS_LIMIT"] = "MARKET"
    notional_quote: Optional[Decimal] = Field(default=None, gt=Decimal("0"))
    quantity: Optional[Decimal] = Field(default=None, gt=Decimal("0"))
    stop_loss_price: Optional[Decimal] = Field(default=None, gt=Decimal("0"))
    take_profit_price: Optional[Decimal] = Field(default=None, gt=Decimal("0"))
    signal_id: Optional[str] = None
    trigger_source: Literal["SIGNAL", "STOP_LOSS", "TAKE_PROFIT", "MANUAL"] = "SIGNAL"
    universe_source: Optional[Literal["WHITELIST", "SCANNER"]] = None
    client_order_id: Optional[str] = None

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        return _normalize_symbol(value)


class ExecutionResult(BaseModel):
    """Persisted order fill summary returned by ExecutionBroker.submit_order."""

    model_config = ConfigDict(extra="forbid")

    order_id: str
    client_order_id: str
    signal_id: Optional[str] = None
    symbol: str
    side: Literal["BUY", "SELL"]
    status: str
    trigger_source: str
    quantity: Decimal
    fill_price: Decimal
    notional_quote: Decimal
    fee: Decimal
    fee_currency: str
    stop_loss_price: Optional[Decimal] = None
    take_profit_price: Optional[Decimal] = None
    realized_pnl_quote: Optional[Decimal] = None
    realized_pnl_pct: Optional[Decimal] = None
    filled_at: UtcDateTime


class OpenPositionView(BaseModel):
    """Open Spot position view with unrealized PnL metrics."""

    model_config = ConfigDict(extra="forbid")

    position_id: str
    symbol: str
    quantity: Decimal
    entry_price: Decimal
    cost_basis_quote: Decimal
    current_price: Decimal
    market_value_quote: Decimal
    unrealized_pnl_quote: Decimal
    unrealized_pnl_pct: Decimal = Decimal("0.00000000")
    stop_loss_price: Optional[Decimal] = None
    take_profit_price: Optional[Decimal] = None
    opened_at: UtcDateTime


class BalanceSnapshot(BaseModel):
    """Current Spot portfolio balance and equity summary."""

    model_config = ConfigDict(extra="forbid")

    quote_currency: str
    initial_balance_quote: Decimal
    available_quote_balance: Decimal
    allocated_quote_value: Decimal
    total_equity_quote: Decimal
    daily_start_equity_quote: Decimal
    daily_pnl_quote: Decimal
    daily_realized_pnl_quote: Optional[Decimal] = None
    daily_drawdown_pct: Decimal
    realized_pnl_quote: Decimal
    unrealized_pnl_quote: Decimal


class MarkToMarketReport(BaseModel):
    """Result of evaluating open Spot positions against current market prices."""

    model_config = ConfigDict(extra="forbid")

    closed_orders: List[ExecutionResult] = Field(default_factory=list)
    stop_loss_triggered: int = 0
    take_profit_triggered: int = 0
    kill_switch_triggered: bool = False
    balance: BalanceSnapshot
    snapshot_id: str


class ExecutionBroker(ABC):
    """Abstract broker interface (PaperBroker in Phase 2; TestnetBroker in future phases)."""

    @abstractmethod
    def submit_order(
        self, request: OrderRequest, ticker: TickerQuote
    ) -> ExecutionResult:
        """Execute a Spot order and return its persisted execution result."""

    @abstractmethod
    def get_balances(
        self, tickers: Optional[Dict[str, TickerQuote]] = None
    ) -> BalanceSnapshot:
        """Return current free quote balance, allocated value, equity, and PnL."""

    @abstractmethod
    def get_open_positions(
        self, tickers: Optional[Dict[str, TickerQuote]] = None
    ) -> List[OpenPositionView]:
        """Return currently open Spot positions with mark-to-market valuation."""

    @abstractmethod
    def evaluate_open_positions(
        self, tickers: Dict[str, TickerQuote]
    ) -> MarkToMarketReport:
        """Check open positions against SL/TP and daily drawdown, closing if triggered."""
