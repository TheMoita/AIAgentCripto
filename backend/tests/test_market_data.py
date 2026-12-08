"""Offline unit tests for pure Decimal technical indicators and mocked ccxt MarketDataProvider."""

from decimal import Decimal
from typing import Any, Dict, List

import pytest

from app.market_data import (
    Candle,
    MarketDataProvider,
    calculate_atr,
    calculate_ema,
    calculate_rsi,
    compute_indicators,
)


def _make_candles(closes: List[Decimal], spread: Decimal = Decimal("2")) -> List[Candle]:
    candles: List[Candle] = []
    for idx, close in enumerate(closes):
        candles.append(
            Candle(
                timestamp_ms=1700000000000 + idx * 14400000,
                open=close - Decimal("0.5"),
                high=close + spread,
                low=close - spread,
                close=close,
                volume=Decimal("100"),
            )
        )
    return candles


def test_calculate_ema_exact_decimal_and_insufficient_data() -> None:
    assert calculate_ema([Decimal("10"), Decimal("11")], period=3) is None

    # period=3: k = 2/(3+1) = 0.5
    # seed SMA([10, 12, 14]) = 12
    # next=16 -> 16*0.5 + 12*0.5 = 14
    # next=18 -> 18*0.5 + 14*0.5 = 16
    ema = calculate_ema(
        [Decimal("10"), Decimal("12"), Decimal("14"), Decimal("16"), Decimal("18")],
        period=3,
    )
    assert ema == Decimal("16.00000000")


def test_calculate_rsi_uptrend_flat_and_mixed() -> None:
    assert calculate_rsi([Decimal("100")] * 14, period=14) is None

    # Pure uptrend -> RSI 100
    uptrend = [Decimal(100 + i) for i in range(20)]
    assert calculate_rsi(uptrend, period=14) == Decimal("100.00000000")

    # Pure downtrend -> RSI 0
    downtrend = [Decimal(200 - i) for i in range(20)]
    assert calculate_rsi(downtrend, period=14) == Decimal("0.00000000")

    # Flat prices -> RSI 50
    flat = [Decimal("100")] * 20
    assert calculate_rsi(flat, period=14) == Decimal("50.00000000")

    # Alternating +2 / -1 over period=3 -> seed gains=[2,0,2], losses=[0,1,0]
    # avg_gain = 4/3, avg_loss = 1/3 -> RS = 4 -> RSI = 100 - 100/5 = 80
    alt = [Decimal("10"), Decimal("12"), Decimal("11"), Decimal("13")]
    assert calculate_rsi(alt, period=3) == Decimal("80.00000000")


def test_calculate_atr_exact_and_insufficient_data() -> None:
    short = _make_candles([Decimal("100")] * 14)
    assert calculate_atr(short, period=14) is None

    # Constant high=close+2, low=close-2, constant close=100 -> every TR = 4
    candles = _make_candles([Decimal("100")] * 20, spread=Decimal("2"))
    assert calculate_atr(candles, period=14) == Decimal("4.00000000")


def test_compute_indicators_ema20_ema50_rsi14_atr14() -> None:
    closes = [Decimal(100 + i) for i in range(55)]
    candles = _make_candles(closes, spread=Decimal("3"))
    snapshot = compute_indicators(candles)

    assert snapshot.ema_20 is not None
    assert snapshot.ema_50 is not None
    assert snapshot.ema_20 > snapshot.ema_50
    assert snapshot.rsi_14 == Decimal("100.00000000")
    assert snapshot.atr_14 is not None
    assert snapshot.atr_14 > Decimal("0")


class _MockCcxtExchange:
    def __init__(self) -> None:
        self.ohlcv_calls: List[tuple] = []
        self.ticker_calls: List[str] = []

    def fetch_ohlcv(
        self, symbol: str, timeframe: str = "4h", limit: int = 100
    ) -> List[List[Any]]:
        self.ohlcv_calls.append((symbol, timeframe, limit))
        return [
            [1700000000000, 50000.0, 50500.5, 49800.25, 50250.75, 123.45],
            [1700014400000, 50250.75, 51000.0, 50100.0, 50900.125, 98.76],
        ]

    def fetch_ticker(self, symbol: str) -> Dict[str, Any]:
        self.ticker_calls.append(symbol)
        return {
            "symbol": symbol,
            "bid": 50890.5,
            "ask": 50910.5,
            "last": 50900.0,
            "timestamp": 1700014405000,
        }


def test_market_data_provider_offline_mock_and_whitelist_guard() -> None:
    mock_exchange = _MockCcxtExchange()
    provider = MarketDataProvider(
        exchange_id="binance",
        whitelist_symbols=["BTC/USDT", "ETH/USDT", "SOL/USDT"],
        exchange_client=mock_exchange,
    )

    candles = provider.fetch_ohlcv("btc/usdt", timeframe="4h", limit=2)
    assert len(candles) == 2
    assert isinstance(candles[0].close, Decimal)
    assert candles[0].close == Decimal("50250.75")
    assert mock_exchange.ohlcv_calls == [("BTC/USDT", "4h", 2)]

    ticker = provider.fetch_ticker("eth/usdt")
    assert ticker.symbol == "ETH/USDT"
    assert ticker.bid == Decimal("50890.5")
    assert ticker.ask == Decimal("50910.5")
    assert ticker.last == Decimal("50900.0")
    assert mock_exchange.ticker_calls == ["ETH/USDT"]

    with pytest.raises(ValueError, match="whitelist"):
        provider.fetch_ohlcv("DOGE/USDT")

    with pytest.raises(ValueError, match="whitelist"):
        provider.fetch_ticker("XRP/USDT")
