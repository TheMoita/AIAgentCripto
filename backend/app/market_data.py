"""Market data provider (public ccxt Spot endpoints) and pure Decimal indicators."""

from decimal import Decimal, ROUND_HALF_UP
import logging
import threading
import time
from typing import Any, Collection, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

import ccxt
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import _normalize_symbol

logger = logging.getLogger(__name__)

_QUANT_8 = Decimal("0.00000001")


def _to_decimal(value: Any, field_name: str) -> Decimal:
    if value is None:
        raise ValueError(f"Missing numeric value for '{field_name}'.")
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    if not dec.is_finite():
        raise ValueError(f"Non-finite numeric value for '{field_name}'.")
    return dec


def _q8(value: Decimal) -> Decimal:
    return value.quantize(_QUANT_8, rounding=ROUND_HALF_UP)


class Candle(BaseModel):
    """OHLCV candlestick with exact Decimal prices and volume."""

    model_config = ConfigDict(extra="forbid")

    timestamp_ms: int = Field(..., ge=0)
    open: Decimal = Field(..., gt=Decimal("0"))
    high: Decimal = Field(..., gt=Decimal("0"))
    low: Decimal = Field(..., gt=Decimal("0"))
    close: Decimal = Field(..., gt=Decimal("0"))
    volume: Decimal = Field(..., ge=Decimal("0"))

    @field_validator("open", "high", "low", "close", "volume")
    @classmethod
    def check_finite(cls, value: Decimal) -> Decimal:
        if not value.is_finite():
            raise ValueError("Candle values must be finite.")
        return value


class TickerQuote(BaseModel):
    """Spot ticker quote (bid/ask/last) in Decimal."""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    bid: Decimal = Field(..., gt=Decimal("0"))
    ask: Decimal = Field(..., gt=Decimal("0"))
    last: Decimal = Field(..., gt=Decimal("0"))
    timestamp_ms: Optional[int] = Field(default=None, ge=0)

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        return _normalize_symbol(value)

    @field_validator("bid", "ask", "last")
    @classmethod
    def check_finite(cls, value: Decimal) -> Decimal:
        if not value.is_finite():
            raise ValueError("Ticker prices must be finite.")
        return value


class IndicatorSnapshot(BaseModel):
    """Deterministic technical indicator snapshot computed from OHLCV candles."""

    model_config = ConfigDict(extra="forbid")

    ema_20: Optional[Decimal] = None
    ema_50: Optional[Decimal] = None
    rsi_14: Optional[Decimal] = None
    atr_14: Optional[Decimal] = None


def calculate_ema(values: Sequence[Decimal], period: int) -> Optional[Decimal]:
    """Calculate Exponential Moving Average purely in Decimal (None if insufficient data)."""
    if period <= 0:
        raise ValueError("EMA period must be > 0.")
    if len(values) < period:
        return None

    period_dec = Decimal(period)
    multiplier = Decimal("2") / (period_dec + Decimal("1"))
    one_minus_k = Decimal("1") - multiplier

    ema = sum(values[:period], Decimal("0")) / period_dec
    for price in values[period:]:
        ema = (price * multiplier) + (ema * one_minus_k)

    return _q8(ema)


def calculate_rsi(closes: Sequence[Decimal], period: int = 14) -> Optional[Decimal]:
    """Calculate Wilder's Relative Strength Index purely in Decimal."""
    if period <= 0:
        raise ValueError("RSI period must be > 0.")
    if len(closes) < period + 1:
        return None

    gains: List[Decimal] = []
    losses: List[Decimal] = []
    for idx in range(1, len(closes)):
        delta = closes[idx] - closes[idx - 1]
        if delta > Decimal("0"):
            gains.append(delta)
            losses.append(Decimal("0"))
        elif delta < Decimal("0"):
            gains.append(Decimal("0"))
            losses.append(-delta)
        else:
            gains.append(Decimal("0"))
            losses.append(Decimal("0"))

    period_dec = Decimal(period)
    avg_gain = sum(gains[:period], Decimal("0")) / period_dec
    avg_loss = sum(losses[:period], Decimal("0")) / period_dec

    for idx in range(period, len(gains)):
        avg_gain = ((avg_gain * Decimal(period - 1)) + gains[idx]) / period_dec
        avg_loss = ((avg_loss * Decimal(period - 1)) + losses[idx]) / period_dec

    if avg_loss == Decimal("0"):
        if avg_gain == Decimal("0"):
            return _q8(Decimal("50"))
        return _q8(Decimal("100"))

    rs = avg_gain / avg_loss
    rsi = Decimal("100") - (Decimal("100") / (Decimal("1") + rs))
    return _q8(rsi)


def calculate_atr(candles: Sequence[Candle], period: int = 14) -> Optional[Decimal]:
    """Calculate Wilder's Average True Range purely in Decimal."""
    if period <= 0:
        raise ValueError("ATR period must be > 0.")
    if len(candles) < period + 1:
        return None

    true_ranges: List[Decimal] = []
    for idx in range(1, len(candles)):
        curr = candles[idx]
        prev_close = candles[idx - 1].close
        tr = max(
            curr.high - curr.low,
            abs(curr.high - prev_close),
            abs(curr.low - prev_close),
        )
        true_ranges.append(tr)

    period_dec = Decimal(period)
    atr = sum(true_ranges[:period], Decimal("0")) / period_dec
    for tr in true_ranges[period:]:
        atr = ((atr * Decimal(period - 1)) + tr) / period_dec

    return _q8(atr)


def compute_indicators(candles: Sequence[Candle]) -> IndicatorSnapshot:
    """Compute EMA 20, EMA 50, RSI 14, and ATR 14 from ordered OHLCV candles."""
    closes = [candle.close for candle in candles]
    return IndicatorSnapshot(
        ema_20=calculate_ema(closes, 20),
        ema_50=calculate_ema(closes, 50),
        rsi_14=calculate_rsi(closes, 14),
        atr_14=calculate_atr(candles, 14),
    )


class MarketDataProvider:
    """Public Spot market data fetcher backed by ccxt (no API keys, whitelist-enforced)."""

    def __init__(
        self,
        exchange_id: str = "binance",
        whitelist_symbols: Iterable[str] = ("BTC/USDT", "ETH/USDT", "SOL/USDT"),
        exchange_client: Optional[Any] = None,
        timeout_ms: int = 10000,
    ) -> None:
        self.exchange_id = exchange_id.strip().lower()
        normalized_whitelist: FrozenSet[str] = frozenset(
            _normalize_symbol(symbol) for symbol in whitelist_symbols
        )
        if not normalized_whitelist:
            raise ValueError("whitelist_symbols must contain at least one symbol.")
        self.whitelist_symbols = normalized_whitelist
        self._exchange = exchange_client
        self._timeout_ms = timeout_ms
        self._ticker_cache_lock = threading.Lock()
        self._ticker_cache: Dict[str, Tuple[float, TickerQuote]] = {}

    def update_ticker_cache(
        self,
        tickers: Mapping[str, TickerQuote],
        now_monotonic: Optional[float] = None,
    ) -> None:
        """Record latest fetched/monitor TickerQuotes in the in-memory cache."""
        if not tickers:
            return
        ts = time.monotonic() if now_monotonic is None else float(now_monotonic)
        with self._ticker_cache_lock:
            for raw_symbol, quote in tickers.items():
                norm = _normalize_symbol(raw_symbol)
                self._ticker_cache[norm] = (ts, quote)

    def get_cached_tickers(
        self,
        symbols: Collection[str],
        max_age_seconds: Optional[float] = None,
        now_monotonic: Optional[float] = None,
    ) -> Dict[str, TickerQuote]:
        """Return cached TickerQuotes for requested symbols (optionally bounded by max age)."""
        if not symbols:
            return {}
        now_ts = time.monotonic() if now_monotonic is None else float(now_monotonic)
        out: Dict[str, TickerQuote] = {}
        with self._ticker_cache_lock:
            for raw_symbol in symbols:
                norm = _normalize_symbol(raw_symbol)
                entry = self._ticker_cache.get(norm)
                if entry is None:
                    continue
                cached_ts, quote = entry
                if max_age_seconds is None or (now_ts - cached_ts) <= max_age_seconds:
                    out[norm] = quote
        return out

    def get_latest_tickers_for_symbols(
        self,
        symbols: Collection[str],
        allow_dynamic_symbols: Optional[Collection[str]] = None,
        max_age_seconds: float = 8.0,
        force_refresh: bool = False,
    ) -> Dict[str, TickerQuote]:
        """Fetch tickers via one batch call with short TTL cache and stale-cache fallback."""
        normalized_symbols: List[str] = []
        seen: Set[str] = set()
        for raw_symbol in symbols:
            norm = _normalize_symbol(raw_symbol)
            if norm not in seen:
                seen.add(norm)
                normalized_symbols.append(norm)

        if not normalized_symbols:
            return {}

        if force_refresh:
            fresh: Dict[str, TickerQuote] = {}
            to_fetch = normalized_symbols
        else:
            fresh = self.get_cached_tickers(
                normalized_symbols, max_age_seconds=max_age_seconds
            )
            to_fetch = [sym for sym in normalized_symbols if sym not in fresh]
            if not to_fetch:
                return fresh

        fetched: Dict[str, TickerQuote] = {}
        try:
            fetched = self.fetch_tickers_for_symbols(
                to_fetch,
                allow_dynamic_symbols=allow_dynamic_symbols,
            )
        except Exception:
            logger.warning(
                "Batch ticker refresh failed for %s; falling back to cached prices.",
                to_fetch,
                exc_info=True,
            )

        merged: Dict[str, TickerQuote] = dict(fresh)
        merged.update(fetched)

        missing = [sym for sym in normalized_symbols if sym not in merged]
        if missing:
            stale = self.get_cached_tickers(missing, max_age_seconds=None)
            merged.update(stale)

        return merged

    def _get_exchange(self) -> Any:
        if self._exchange is not None:
            return self._exchange
        exchange_cls = getattr(ccxt, self.exchange_id, None)
        if exchange_cls is None:
            raise ValueError(f"Unsupported ccxt exchange '{self.exchange_id}'.")
        self._exchange = exchange_cls(
            {
                "enableRateLimit": True,
                "timeout": self._timeout_ms,
                "options": {"defaultType": "spot"},
            }
        )
        return self._exchange

    def update_whitelist(self, whitelist_symbols: Iterable[str]) -> None:
        """Update the enforced Spot whitelist at runtime after config edits."""
        normalized_whitelist: FrozenSet[str] = frozenset(
            _normalize_symbol(symbol) for symbol in whitelist_symbols
        )
        if not normalized_whitelist:
            raise ValueError("whitelist_symbols must contain at least one symbol.")
        self.whitelist_symbols = normalized_whitelist

    def _require_valid_spot_symbol(
        self, symbol: str, allow_dynamic: bool = False
    ) -> str:
        normalized = _normalize_symbol(symbol)
        if ":" in normalized:
            raise ValueError(
                f"Symbol '{normalized}' is not a Spot pair (settlement suffix ':' forbidden)."
            )
        if not allow_dynamic and normalized not in self.whitelist_symbols:
            raise ValueError(
                f"Symbol '{normalized}' is not in MarketDataProvider whitelist."
            )
        return normalized

    def fetch_tickers(self) -> Any:
        """Fetch public Spot tickers map from ccxt."""
        exchange = self._get_exchange()
        return exchange.fetch_tickers()

    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str = "4h",
        limit: int = 100,
        allow_dynamic: bool = False,
    ) -> List[Candle]:
        """Fetch Spot OHLCV candles for a whitelisted or approved dynamic symbol."""
        normalized = self._require_valid_spot_symbol(
            symbol, allow_dynamic=allow_dynamic
        )
        exchange = self._get_exchange()
        raw_candles = exchange.fetch_ohlcv(normalized, timeframe=timeframe, limit=limit)
        candles: List[Candle] = []
        for entry in raw_candles:
            candles.append(
                Candle(
                    timestamp_ms=int(entry[0]),
                    open=_to_decimal(entry[1], "open"),
                    high=_to_decimal(entry[2], "high"),
                    low=_to_decimal(entry[3], "low"),
                    close=_to_decimal(entry[4], "close"),
                    volume=_to_decimal(entry[5], "volume"),
                )
            )
        return candles

    def _parse_ticker_quote(
        self, symbol: str, raw: Mapping[str, Any]
    ) -> TickerQuote:
        """Convert a raw ccxt ticker payload into a validated TickerQuote."""
        last_raw = raw.get("last") or raw.get("close") or raw.get("bid") or raw.get("ask")
        bid_raw = raw.get("bid") or last_raw
        ask_raw = raw.get("ask") or last_raw
        timestamp_raw = raw.get("timestamp")
        return TickerQuote(
            symbol=symbol,
            bid=_to_decimal(bid_raw, "bid"),
            ask=_to_decimal(ask_raw, "ask"),
            last=_to_decimal(last_raw, "last"),
            timestamp_ms=int(timestamp_raw) if timestamp_raw is not None else None,
        )

    def fetch_ticker(
        self, symbol: str, allow_dynamic: bool = False
    ) -> TickerQuote:
        """Fetch Spot ticker (bid/ask/last) for a whitelisted or approved dynamic symbol."""
        normalized = self._require_valid_spot_symbol(
            symbol, allow_dynamic=allow_dynamic
        )
        exchange = self._get_exchange()
        raw = exchange.fetch_ticker(normalized)
        quote = self._parse_ticker_quote(normalized, raw)
        self.update_ticker_cache({normalized: quote})
        return quote

    def fetch_tickers_for_symbols(
        self,
        symbols: Collection[str],
        allow_dynamic_symbols: Optional[Collection[str]] = None,
    ) -> Dict[str, TickerQuote]:
        """Fetch tickers for a symbol set via one lightweight batch call with per-symbol fallback."""
        dynamic_set = {_normalize_symbol(item) for item in (allow_dynamic_symbols or ())}
        normalized_symbols: List[str] = []
        seen: Set[str] = set()
        for sym in symbols:
            norm = self._require_valid_spot_symbol(
                sym, allow_dynamic=(_normalize_symbol(sym) in dynamic_set)
            )
            if norm not in seen:
                seen.add(norm)
                normalized_symbols.append(norm)

        if not normalized_symbols:
            return {}

        results: Dict[str, TickerQuote] = {}
        exchange = self._get_exchange()
        raw_map: Any = None
        if hasattr(exchange, "fetch_tickers"):
            try:
                raw_map = exchange.fetch_tickers(normalized_symbols)
            except TypeError:
                try:
                    raw_map = exchange.fetch_tickers()
                except Exception:
                    logger.warning(
                        "Batch fetch_tickers() failed; falling back to per-symbol fetch_ticker.",
                        exc_info=True,
                    )
            except Exception:
                logger.warning(
                    "Batch fetch_tickers(symbols) failed; falling back to per-symbol fetch_ticker.",
                    exc_info=True,
                )

        if isinstance(raw_map, Mapping):
            for norm in normalized_symbols:
                raw_entry = raw_map.get(norm)
                if isinstance(raw_entry, Mapping):
                    try:
                        results[norm] = self._parse_ticker_quote(norm, raw_entry)
                    except Exception:
                        logger.warning(
                            "Invalid batch ticker payload for '%s'; will try single fetch.",
                            norm,
                            exc_info=True,
                        )

        for norm in normalized_symbols:
            if norm in results:
                continue
            try:
                results[norm] = self.fetch_ticker(
                    norm, allow_dynamic=(norm in dynamic_set)
                )
            except Exception:
                logger.warning(
                    "Fallback fetch_ticker failed for '%s'; skipping symbol.",
                    norm,
                    exc_info=True,
                )

        if results:
            self.update_ticker_cache(results)
        return results
