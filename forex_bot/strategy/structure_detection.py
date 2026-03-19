"""
strategy/structure_detection.py — SMC structure detection for both LONG and SHORT.

Exposes (SHORT):
    detect_resistance(df)          -> dict | None
    detect_rejection(df)           -> bool        [legacy alias]
    detect_bearish_rejection(df)   -> str | None
    detect_bos(df)                 -> dict
    detect_liquidity_sweep(df, level, threshold_pips, symbol, direction) -> bool

Exposes (LONG — mirrors):
    detect_support(df)             -> dict | None
    detect_bullish_rejection(df)   -> str | None
    detect_bos_up(df)              -> dict

Shared:
    get_pip_size(symbol)           -> float
    detect_liquidity_pool(df, tolerance_pips, symbol) -> float | None
    detect_engulfing(df, direction)-> str | None
"""

import MetaTrader5 as mt5
import pandas as pd

# ── Fallback pip-size table (used when MT5 unavailable) ─────────────────────
_PIP_FALLBACK = {
    'EURUSD': 0.0001,  'EURUSDm': 0.0001,
    'GBPUSD': 0.0001,  'GBPUSDm': 0.0001,
    'AUDUSD': 0.0001,  'AUDUSDm': 0.0001,
    'NZDUSD': 0.0001,  'NZDUSDm': 0.0001,
    'USDCAD': 0.0001,  'USDCADm': 0.0001,
    'USDCHF': 0.0001,  'USDCHFm': 0.0001,
    'USDJPY': 0.01,    'USDJPYm': 0.01,
    'GBPJPY': 0.01,    'GBPJPYm': 0.01,
    'EURJPY': 0.01,    'EURJPYm': 0.01,
    'CADJPY': 0.01,    'CADJPYm': 0.01,
    'CHFJPY': 0.01,    'CHFJPYm': 0.01,
    'AUDJPY': 0.01,    'AUDJPYm': 0.01,
    'XAUUSD': 0.10,    'XAUUSDm': 0.10,
    'XAGUSD': 0.001,   'XAGUSDm': 0.001,
}


def get_pip_size(symbol: str) -> float:
    """
    Derives pip size from MT5 symbol_info (live, instrument-aware).
    Falls back to lookup table if MT5 unavailable.

    Rules:
      - 5-digit Forex (digits=5): pip = point × 10  → 0.0001
      - 3-digit JPY (digits=3):   pip = point × 10  → 0.01
      - Gold XAUUSD (digits=2):   pip = point × 10  → 0.10
      - Silver XAGUSD (digits=3): pip = point × 10  → 0.001
    """
    try:
        info = mt5.symbol_info(symbol)
        if info is not None:
            digits = info.digits
            point  = info.point
            # Standard pip = 1 point if 2-digit JPY/XAU, else 10 points
            if digits in (2, 3):
                return round(point * 10, 10)
            else:
                return round(point * 10, 10)
    except Exception:
        pass
    return _PIP_FALLBACK.get(symbol, 0.0001)


# ══════════════════════════════════════════════════════════════════════════════
# SHORT-SIDE DETECTORS
# ══════════════════════════════════════════════════════════════════════════════

def detect_resistance(df) -> dict | None:
    """
    Finds the most recent row where `swing_high` is True.
    Returns {'price': float, 'index': timestamp} or None.
    """
    for i in range(len(df) - 1, -1, -1):
        if df['swing_high'].iloc[i]:
            return {
                'price': float(df['high'].iloc[i]),
                'index': df.index[i]
            }
    return None


def detect_bearish_rejection(df) -> str | None:
    """
    Looks at the last 3 closed candles.
    Returns rejection type string ('pin_bar', 'engulfing', 'momentum') or None.

    Bearish conditions:
      - pin_bar: upper wick/body ratio > 2.0 AND candle is bearish
      - engulfing: bearish engulfing (body covers prior up-candle body)
      - momentum: large bearish body > 2× prior candle body
    """
    if len(df) < 4:
        return None

    recent = df.iloc[-4:-1]

    for i in range(len(recent) - 1, -1, -1):
        candle = recent.iloc[i]
        # Pin bar (bearish)
        if candle['wick_body_ratio'] > 2.0 and not candle['is_bullish']:
            return 'pin_bar'
        # Bearish engulfing
        if i > 0:
            prev = recent.iloc[i - 1]
            if (not candle['is_bullish']
                    and prev['is_bullish']
                    and candle['body'] > prev['body']):
                return 'engulfing'
        # Strong momentum candle
        if i > 0:
            prev = recent.iloc[i - 1]
            if (not candle['is_bullish']
                    and candle['body'] > prev['body'] * 2):
                return 'momentum'

    return None


def detect_rejection(df) -> bool:
    """Legacy alias — returns True if detect_bearish_rejection() finds any pattern."""
    return detect_bearish_rejection(df) is not None


def detect_bos(df, bos_strength_mult: float = 0.0) -> dict:
    """
    Finds the most recent `swing_low` True row.
    Returns True if the latest close is below that swing low price.
    Also validates candle body strength if bos_strength_mult > 0.

    Returns {'bos': bool, 'broken_level': float | None}
    """
    for i in range(len(df) - 1, -1, -1):
        if df['swing_low'].iloc[i]:
            swing_low_price = float(df['low'].iloc[i])
            latest_close    = float(df['close'].iloc[-1])
            broke           = latest_close < swing_low_price

            # Body-strength filter
            if broke and bos_strength_mult > 0 and 'atr' in df.columns:
                break_candle = df.iloc[-1]
                body = abs(float(break_candle['close']) - float(break_candle['open']))
                atr  = float(df['atr'].iloc[-2]) if len(df) > 1 else 0.0
                if atr > 0 and body < atr * bos_strength_mult:
                    broke = False  # weak break — ignore

            return {
                'bos': broke,
                'broken_level': swing_low_price
            }

    return {'bos': False, 'broken_level': None}


def detect_liquidity_sweep(
    df,
    resistance_price: float,
    threshold_pips: float = 5,
    symbol: str | None = None,
    direction: str = 'SHORT',
) -> bool:
    """
    Detects false breakout / stop hunt.

    SHORT: candle high exceeded resistance by < threshold_pips, closes back below.
    LONG:  candle low stabbed support by < threshold_pips, closes back above.

    `symbol` enables instrument-aware pip sizing (Prompt 3 fix).
    """
    if len(df) < 5:
        return False

    pip_size = get_pip_size(symbol) if symbol else _PIP_FALLBACK.get('EURUSD', 0.0001)
    threshold_price = pip_size * threshold_pips
    recent = df.iloc[-5:]

    if direction == 'SHORT':
        for _, candle in recent.iterrows():
            if (candle['high'] > resistance_price
                    and (candle['high'] - resistance_price) <= threshold_price
                    and candle['close'] < resistance_price):
                return True
    else:  # LONG
        for _, candle in recent.iterrows():
            if (candle['low'] < resistance_price
                    and (resistance_price - candle['low']) <= threshold_price
                    and candle['close'] > resistance_price):
                return True

    return False


# ══════════════════════════════════════════════════════════════════════════════
# LONG-SIDE DETECTORS (mirrors)
# ══════════════════════════════════════════════════════════════════════════════

def detect_support(df) -> dict | None:
    """
    Mirror of detect_resistance(). Finds the most recent `swing_low` True row.
    Returns {'price': float, 'index': timestamp} or None.
    """
    for i in range(len(df) - 1, -1, -1):
        if df['swing_low'].iloc[i]:
            return {
                'price': float(df['low'].iloc[i]),
                'index': df.index[i]
            }
    return None


def detect_bullish_rejection(df) -> str | None:
    """
    Mirror of detect_bearish_rejection() for LONG side.
    Returns rejection type ('pin_bar', 'engulfing', 'momentum') or None.

    Bullish conditions:
      - pin_bar: lower wick large AND candle is bullish
      - engulfing: bullish engulfing (body covers prior down-candle body)
      - momentum: large bullish body > 2× prior candle body
    """
    if len(df) < 4:
        return None

    recent = df.iloc[-4:-1]

    for i in range(len(recent) - 1, -1, -1):
        candle = recent.iloc[i]
        # Bullish pin bar: lower wick dominant
        lower_wick = float(candle.get('lower_wick', 0))
        body       = float(candle['body']) if float(candle['body']) > 0 else 1e-10
        lower_ratio = lower_wick / body
        if lower_ratio > 2.0 and candle['is_bullish']:
            return 'pin_bar'
        # Bullish engulfing
        if i > 0:
            prev = recent.iloc[i - 1]
            if (candle['is_bullish']
                    and not prev['is_bullish']
                    and candle['body'] > prev['body']):
                return 'engulfing'
        # Strong bullish momentum
        if i > 0:
            prev = recent.iloc[i - 1]
            if (candle['is_bullish']
                    and candle['body'] > prev['body'] * 2):
                return 'momentum'

    return None


def detect_bos_up(df, bos_strength_mult: float = 0.0) -> dict:
    """
    Mirror of detect_bos() for LONG side.
    Finds the most recent swing_high; returns True if latest close > that price.

    Returns {'bos': bool, 'broken_level': float | None}
    """
    for i in range(len(df) - 1, -1, -1):
        if df['swing_high'].iloc[i]:
            swing_high_price = float(df['high'].iloc[i])
            latest_close     = float(df['close'].iloc[-1])
            broke            = latest_close > swing_high_price

            # Body-strength filter
            if broke and bos_strength_mult > 0 and 'atr' in df.columns:
                break_candle = df.iloc[-1]
                body = abs(float(break_candle['close']) - float(break_candle['open']))
                atr  = float(df['atr'].iloc[-2]) if len(df) > 1 else 0.0
                if atr > 0 and body < atr * bos_strength_mult:
                    broke = False

            return {
                'bos': broke,
                'broken_level': swing_high_price
            }

    return {'bos': False, 'broken_level': None}


# ══════════════════════════════════════════════════════════════════════════════
# SHARED / ENHANCED DETECTORS
# ══════════════════════════════════════════════════════════════════════════════

def detect_liquidity_pool(
    df,
    tolerance_pips: float = 3,
    symbol: str | None = None,
) -> float | None:
    """
    Detects equal highs or equal lows (consolidation liquidity pool).

    Returns the price level of the cluster if found, else None.
    Equal highs/lows are more significant than single swing points.
    """
    pip_size  = get_pip_size(symbol) if symbol else 0.0001
    tolerance = pip_size * tolerance_pips

    # Collect all swing highs
    swing_highs = [
        float(df['high'].iloc[i])
        for i in range(len(df))
        if df['swing_high'].iloc[i]
    ]

    # Check for equal highs (at least 2 within tolerance)
    for i in range(len(swing_highs)):
        for j in range(i + 1, len(swing_highs)):
            if abs(swing_highs[i] - swing_highs[j]) <= tolerance:
                return (swing_highs[i] + swing_highs[j]) / 2  # midpoint

    # Collect all swing lows
    swing_lows = [
        float(df['low'].iloc[i])
        for i in range(len(df))
        if df['swing_low'].iloc[i]
    ]

    for i in range(len(swing_lows)):
        for j in range(i + 1, len(swing_lows)):
            if abs(swing_lows[i] - swing_lows[j]) <= tolerance:
                return (swing_lows[i] + swing_lows[j]) / 2

    return None


def detect_engulfing(df, direction: str = 'SHORT') -> str | None:
    """
    Detects bearish or bullish engulfing on the last 2 closed candles.
    Returns 'engulfing' or None.
    """
    if len(df) < 3:
        return None

    curr = df.iloc[-2]
    prev = df.iloc[-3]

    if direction == 'SHORT':
        if (not curr['is_bullish']
                and prev['is_bullish']
                and curr['body'] > prev['body']):
            return 'engulfing'
    else:
        if (curr['is_bullish']
                and not prev['is_bullish']
                and curr['body'] > prev['body']):
            return 'engulfing'

    return None
