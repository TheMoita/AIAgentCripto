"""Deterministic hybrid dynamic Spot USDT scanner (zero LLM calls)."""

import logging
import threading
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Collection, Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple

from pydantic import BaseModel, ConfigDict, Field

from app.db.models import BotConfigRow
from app.market_data import Candle, IndicatorSnapshot, MarketDataProvider, compute_indicators
from app.models import _normalize_symbol

logger = logging.getLogger("uvicorn.error")

_QUANT_8 = Decimal("0.00000001")

_EXCLUDED_BASE_CURRENCIES = frozenset(
    {
        "USDT",
        "USDC",
        "FDUSD",
        "TUSD",
        "DAI",
        "USDP",
        "BUSD",
        "USDE",
        "PYUSD",
        "UST",
        "USTC",
        "USD1",
        "RLUSD",
        "XUSD",
        "SUSD",
        "GUSD",
        "FRAX",
        "LUSD",
        "EUR",
        "AEUR",
        "EURI",
        "EURC",
        "EURS",
        "TRY",
        "BRL",
        "GBP",
        "AUD",
        "CAD",
        "JPY",
        "ARS",
        "NGN",
        "UAH",
        "PLN",
        "RON",
        "ZAR",
        "MXN",
        "BIDR",
        "IDRT",
        "RUB",
        "PAXG",
    }
)
_LEVERAGED_SUFFIXES_LONG = ("UP", "DOWN", "BULL", "BEAR")
_LEVERAGED_SUFFIXES_SHORT = ("3L", "3S", "5L", "5S")
DEFAULT_SCANNER_PAIR_BLACKLIST: FrozenSet[str] = frozenset({"NVDAB/USDT", "SOXLB/USDT"})

# Explicit tokenized stocks / ETFs / RWA equities commonly listed as BASE/USDT on exchanges.
# Never use a blind endswith("B") rule so crypto assets like BNB, ARB, SHIB remain eligible.
_TOKENIZED_EQUITY_ETF_BASES: FrozenSet[str] = frozenset(
    {
        "SOXLB",
        "NVDAB",
        "TSLAB",
        "AAPLB",
        "AMZNB",
        "MSFTB",
        "METAB",
        "GOOGLB",
        "GOOGB",
        "COINB",
        "MSTRB",
        "QQQB",
        "SPYB",
        "TQQQB",
        "AMDB",
        "PLTRB",
        "NVDAX",
        "TSLAX",
        "AAPLX",
        "AMZNX",
        "MSFTX",
        "METAX",
        "GOOGLX",
        "COINX",
        "MSTRX",
        "QQQX",
        "SPYX",
        "SOXLX",
        "TQQQX",
        "AMDX",
        "PLTRX",
        "NFLXB",
        "NFLXX",
        "INTCB",
        "INTCX",
        "CRCLB",
        "CRCLX",
        "HOODB",
        "HOODX",
        "SQQQB",
        "SQQQX",
        "UVXYB",
        "GLDB",
        "GLDX",
        "SLVB",
        "SLVX",
        "IWMB",
        "IWMX",
        "ORCLB",
        "ORCLX",
        "AVGOB",
        "AVGOX",
        "ARMB",
        "ARMX",
        "UBERB",
        "BABAB",
        "BRKBB",
        "CRWDB",
        "PYPLB",
        "JPMB",
        "GSB",
        "DISB",
        "VOOB",
        "VOOX",
        "IVVB",
        "DIAB",
        "IBITB",
    }
)

_NON_CRYPTO_TAGS = frozenset(
    {
        "stock",
        "stocks",
        "equity",
        "equities",
        "etf",
        "etfs",
        "tokenized_stock",
        "tokenized_stocks",
        "tokenized_equity",
        "tokenized_equities",
        "tradfi",
        "rwa_equity",
        "leveraged",
    }
)


def _iter_tag_values(container: Any) -> Iterable[str]:
    if not isinstance(container, dict):
        return
    for key in ("type", "category", "assetClass", "asset_class", "instrumentType"):
        val = container.get(key)
        if isinstance(val, str) and val.strip():
            yield val.strip().lower()
    for key in ("tags", "permissions"):
        val = container.get(key)
        if isinstance(val, (list, tuple, set)):
            for item in val:
                if isinstance(item, str) and item.strip():
                    yield item.strip().lower()
    info = container.get("info")
    if isinstance(info, dict):
        for key in ("type", "category", "assetClass", "asset_class", "instrumentType"):
            val = info.get(key)
            if isinstance(val, str) and val.strip():
                yield val.strip().lower()
        for key in ("tags", "permissions"):
            val = info.get(key)
            if isinstance(val, (list, tuple, set)):
                for item in val:
                    if isinstance(item, str) and item.strip():
                        yield item.strip().lower()


def _has_non_crypto_market_metadata(
    ticker_data: Any = None,
    market_meta: Optional[Dict[str, Any]] = None,
) -> bool:
    for meta in (ticker_data, market_meta):
        if meta is None:
            continue
        for token in _iter_tag_values(meta):
            if token in _NON_CRYPTO_TAGS or "stock" in token or "equity" in token or token == "etf":
                return True
    return False


def _q8(value: Decimal) -> Decimal:
    return value.quantize(_QUANT_8, rounding=ROUND_HALF_UP)


def _normalize_blacklist(pair_blacklist: Optional[Collection[str]]) -> FrozenSet[str]:
    source = DEFAULT_SCANNER_PAIR_BLACKLIST if pair_blacklist is None else pair_blacklist
    normalized = set()
    for raw in source:
        cleaned = str(raw).strip().upper()
        if not cleaned:
            continue
        normalized.add(_normalize_symbol(cleaned) if "/" in cleaned else cleaned)
    return frozenset(normalized)


def is_eligible_spot_usdt_symbol(
    symbol: str,
    pair_blacklist: Optional[Collection[str]] = None,
    ticker_data: Any = None,
    market_meta: Optional[Dict[str, Any]] = None,
) -> bool:
    """Return True if symbol is a non-stablecoin, non-leveraged, non-tokenized-equity Spot BASE/USDT pair."""
    raw = str(symbol).strip().upper()
    if ":" in raw or "/" not in raw:
        return False
    parts = raw.split("/")
    if len(parts) != 2:
        return False
    base, quote = parts[0].strip(), parts[1].strip()
    if quote != "USDT" or not base:
        return False
    normalized_pair = f"{base}/{quote}"
    effective_blacklist = _normalize_blacklist(pair_blacklist)
    if normalized_pair in effective_blacklist or base in effective_blacklist:
        return False
    if base in _EXCLUDED_BASE_CURRENCIES or base in _TOKENIZED_EQUITY_ETF_BASES:
        return False
    if _has_non_crypto_market_metadata(ticker_data=ticker_data, market_meta=market_meta):
        return False
    if len(base) >= 5 and base.endswith(_LEVERAGED_SUFFIXES_LONG):
        return False
    if len(base) >= 4 and base.endswith(_LEVERAGED_SUFFIXES_SHORT):
        return False
    return True


def _extract_quote_volume(ticker_data: Any) -> Optional[Decimal]:
    if not isinstance(ticker_data, dict):
        return None
    raw_qvol = ticker_data.get("quoteVolume")
    if raw_qvol is None:
        info = ticker_data.get("info")
        if isinstance(info, dict):
            raw_qvol = info.get("quoteVolume")
    if raw_qvol is None:
        return None
    try:
        dec = Decimal(str(raw_qvol))
        return dec if dec.is_finite() and dec >= Decimal("0") else None
    except Exception:
        return None


def score_candidate_candles(
    candles: Sequence[Candle], indicators: IndicatorSnapshot
) -> Decimal:
    """Deterministically score Spot OHLCV technical setup in Decimal (higher = more interesting)."""
    if not candles:
        return Decimal("0")

    score = Decimal("0")

    # 1. EMA20/EMA50 crossover proximity + bullish alignment bias
    if (
        indicators.ema_20 is not None
        and indicators.ema_50 is not None
        and indicators.ema_50 > Decimal("0")
    ):
        rel_diff = abs(indicators.ema_20 - indicators.ema_50) / indicators.ema_50
        proximity = Decimal("1") - min(rel_diff / Decimal("0.05"), Decimal("1"))
        score += max(Decimal("0"), Decimal("30") * proximity)
        if indicators.ema_20 >= indicators.ema_50:
            score += Decimal("10")

    # 2. RSI outside neutral 42-58 zone
    if indicators.rsi_14 is not None:
        if indicators.rsi_14 < Decimal("42"):
            score += min(
                Decimal("35"), (Decimal("42") - indicators.rsi_14) * Decimal("1.5")
            )
        elif indicators.rsi_14 > Decimal("58"):
            score += min(
                Decimal("35"), (indicators.rsi_14 - Decimal("58")) * Decimal("1.5")
            )

    # 3. Volume expansion (last candle vs trailing mean up to 20 candles)
    if len(candles) >= 5:
        lookback = candles[-21:-1] if len(candles) > 21 else candles[:-1]
        if lookback:
            avg_vol = sum((c.volume for c in lookback), Decimal("0")) / Decimal(
                len(lookback)
            )
            if avg_vol > Decimal("0"):
                vol_ratio = candles[-1].volume / avg_vol
                if vol_ratio > Decimal("1"):
                    score += min(
                        Decimal("20"),
                        (vol_ratio - Decimal("1")) * Decimal("15"),
                    )

    # 4. Volatility / ATR% expansion
    last_close = candles[-1].close
    if indicators.atr_14 is not None and last_close > Decimal("0"):
        atr_pct = indicators.atr_14 / last_close
        score += min(Decimal("15"), atr_pct * Decimal("300"))

    return _q8(score)


class ScannerCandidateScore(BaseModel):
    """Deterministic score summary for one screened Spot USDT candidate."""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    quote_volume_usdt: Decimal
    score: Decimal


class ScannerSelectionResult(BaseModel):
    """Selected universe for an analysis cycle (candidates + open positions)."""

    model_config = ConfigDict(extra="forbid")

    mode: str
    symbols: List[str] = Field(default_factory=list)
    scored_candidates: List[ScannerCandidateScore] = Field(default_factory=list)
    fallback_used: bool = False


class DynamicMarketScanner:
    """Selects Spot USDT pairs via configured whitelist or deterministic liquidity + TA scanner."""

    def __init__(
        self,
        market_data: MarketDataProvider,
        top_liquid_limit: int = 20,
        pair_blacklist: Optional[Collection[str]] = None,
    ) -> None:
        self._market_data = market_data
        self._top_liquid_limit = top_liquid_limit
        self._pair_blacklist = _normalize_blacklist(pair_blacklist)
        self._cache_lock = threading.Lock()
        self._cached_candidates: List[str] = []

    def get_cached_candidates(self) -> List[str]:
        """Return a snapshot of the latest cached dynamic scanner candidates."""
        with self._cache_lock:
            return list(self._cached_candidates)

    def set_cached_candidates(self, symbols: Iterable[str]) -> None:
        """Update cached scanner candidates safely without running an exchange scan."""
        normalized = self._dedupe(symbols)
        with self._cache_lock:
            self._cached_candidates = normalized

    @staticmethod
    def _dedupe(symbols: Iterable[str]) -> List[str]:
        seen: Dict[str, None] = {}
        for item in symbols:
            norm = _normalize_symbol(item)
            if norm not in seen:
                seen[norm] = None
        return list(seen.keys())

    def select_universe(
        self,
        bot_config: BotConfigRow,
        open_position_symbols: Sequence[str],
        timeframe: str = "4h",
    ) -> ScannerSelectionResult:
        """Select cycle symbols; always includes open positions and falls back to whitelist on error."""
        whitelist = self._dedupe(bot_config.pair_whitelist)
        open_syms = self._dedupe(open_position_symbols)

        if bot_config.universe_mode != "DYNAMIC_SCANNER":
            return ScannerSelectionResult(
                mode="WHITELIST",
                symbols=self._dedupe([*whitelist, *open_syms]),
                fallback_used=False,
            )

        min_volume = Decimal(bot_config.scanner_min_volume_usdt)
        max_candidates = max(1, int(bot_config.scanner_max_candidates))

        try:
            tickers_map = self._market_data.fetch_tickers()
            if not isinstance(tickers_map, dict) or not tickers_map:
                raise ValueError("Empty tickers map returned by exchange.")

            exchange_obj = getattr(self._market_data, "_exchange", None)
            loaded_markets = getattr(exchange_obj, "markets", None)
            markets_map = loaded_markets if isinstance(loaded_markets, dict) else {}

            liquid_pairs: List[Tuple[str, Decimal]] = []
            for raw_symbol, raw_ticker in tickers_map.items():
                market_meta = markets_map.get(raw_symbol)
                if not is_eligible_spot_usdt_symbol(
                    raw_symbol,
                    pair_blacklist=self._pair_blacklist,
                    ticker_data=raw_ticker,
                    market_meta=market_meta if isinstance(market_meta, dict) else None,
                ):
                    continue
                if isinstance(raw_ticker, dict) and raw_ticker.get("active") is False:
                    continue
                qvol = _extract_quote_volume(raw_ticker)
                if qvol is None or qvol < min_volume:
                    continue
                liquid_pairs.append((_normalize_symbol(raw_symbol), qvol))

            if not liquid_pairs:
                raise ValueError("No Spot USDT candidates met scanner_min_volume_usdt.")

            liquid_pairs.sort(key=lambda item: (-item[1], item[0]))
            top_liquid = liquid_pairs[: self._top_liquid_limit]

            scored: List[ScannerCandidateScore] = []
            for sym, qvol in top_liquid:
                try:
                    candles = self._market_data.fetch_ohlcv(
                        sym,
                        timeframe=timeframe,
                        limit=100,
                        allow_dynamic=True,
                    )
                    if not candles:
                        continue
                    indicators = compute_indicators(candles)
                    ta_score = score_candidate_candles(candles, indicators)
                    scored.append(
                        ScannerCandidateScore(
                            symbol=sym,
                            quote_volume_usdt=qvol,
                            score=ta_score,
                        )
                    )
                except Exception as exc:
                    logger.warning(
                        "Dynamic scanner skipped candidate '%s' due to OHLCV error: %s",
                        sym,
                        exc,
                    )

            if not scored:
                raise ValueError("Dynamic scanner could not score any OHLCV candidates.")

            scored.sort(
                key=lambda item: (-item.score, -item.quote_volume_usdt, item.symbol)
            )
            chosen = [item.symbol for item in scored[:max_candidates]]
            self.set_cached_candidates(chosen)
            final_symbols = self._dedupe([*chosen, *open_syms])
            logger.info(
                "DynamicMarketScanner selected %d candidates (%s) + open=%s -> final=%s",
                len(chosen),
                chosen,
                open_syms,
                final_symbols,
            )
            return ScannerSelectionResult(
                mode="DYNAMIC_SCANNER",
                symbols=final_symbols,
                scored_candidates=scored,
                fallback_used=False,
            )
        except Exception as exc:
            logger.warning(
                "DynamicMarketScanner falling back to whitelist due to error: %s",
                exc,
            )
            return ScannerSelectionResult(
                mode="DYNAMIC_SCANNER",
                symbols=self._dedupe([*whitelist, *open_syms]),
                fallback_used=True,
            )
