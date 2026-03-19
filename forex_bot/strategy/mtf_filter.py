"""
strategy/mtf_filter.py — Multi-Timeframe (HTF) trend bias + execution TF filter.

Institutional 3-layer MTF approach:
  Layer 1 (Bias):      D1/H4  → determine overall trend direction
  Layer 2 (Execution): M15    → confirm pullback/momentum in direction
  Layer 3 (Entry):     M5     → fine-tune entry timing (optional)

All timeframes are configurable via config.py.

Exposes:
    get_htf_trend(symbol, timeframe)               -> 'bullish' | 'bearish' | 'neutral'
    get_exec_tf_trend(symbol, timeframe)           -> 'bullish' | 'bearish' | 'neutral'
    is_htf_aligned(symbol, direction, ...)         -> bool
    invalidate_cache(symbol)                       -> None

Cache: each (symbol, timeframe) entry expires after HTF_CACHE_SECONDS.
"""

import MetaTrader5 as mt5
import pandas as pd
from datetime import datetime, timezone
from data.normalizer import normalize_ohlcv
from data.feature_engine import compute_features

# ── Cache ─────────────────────────────────────────────────────────────────────
# { (symbol, timeframe_str): {'trend': str, 'fetched_at': datetime} }
_HTF_CACHE: dict = {}

# Cache TTLs — lower timeframes refresh faster
_CACHE_TTL = {
    'm5':  5  * 60,        # 5 min
    'm15': 15 * 60,        # 15 min
    'h1':  60 * 60,        # 1 hour
    'h4':  2  * 60 * 60,   # 2 hours
    'd1':  4  * 60 * 60,   # 4 hours
    'w1':  8  * 60 * 60,   # 8 hours
}
_DEFAULT_TTL = 60 * 60  # 1 hour fallback

TIMEFRAME_MAP = {
    'm5':  mt5.TIMEFRAME_M5,
    'm15': mt5.TIMEFRAME_M15,
    'h1':  mt5.TIMEFRAME_H1,
    'h4':  mt5.TIMEFRAME_H4,
    'd1':  mt5.TIMEFRAME_D1,
    'w1':  mt5.TIMEFRAME_W1,
}

# Candle counts per timeframe for sufficient swing detection
_CANDLE_COUNT = {
    'm5':  200,
    'm15': 150,
    'h1':  100,
    'h4':  80,
    'd1':  60,
    'w1':  40,
}


# ── Internal: trend from any timeframe ────────────────────────────────────────

def _fetch_trend(symbol: str, tf_key: str) -> str:
    """
    Fetches OHLCV for the given timeframe, computes swing highs/lows,
    and classifies trend as 'bullish', 'bearish', or 'neutral'.

    Bullish: last swing_high > prior swing_high AND last swing_low > prior swing_low (HH + HL)
    Bearish: last swing_high < prior swing_high AND last swing_low < prior swing_low (LH + LL)
    Neutral: mixed or insufficient swing data
    """
    mt5_tf      = TIMEFRAME_MAP.get(tf_key, mt5.TIMEFRAME_H1)
    candle_count = _CANDLE_COUNT.get(tf_key, 100)

    rates = mt5.copy_rates_from_pos(symbol, mt5_tf, 0, candle_count)
    if rates is None or len(rates) < 20:
        return 'neutral'

    df = pd.DataFrame(rates)
    df['time'] = pd.to_datetime(df['time'], unit='s', utc=True)
    df.set_index('time', inplace=True)
    df = df[['open', 'high', 'low', 'close', 'tick_volume']]

    try:
        df = compute_features(normalize_ohlcv(df))
    except Exception:
        return 'neutral'

    # Extract swing pivot prices in chronological order
    sh_prices = [float(df['high'].iloc[i])
                 for i in range(len(df)) if df['swing_high'].iloc[i]]
    sl_prices = [float(df['low'].iloc[i])
                 for i in range(len(df)) if df['swing_low'].iloc[i]]

    if len(sh_prices) < 2 or len(sl_prices) < 2:
        return 'neutral'

    hh = sh_prices[-1] > sh_prices[-2]   # higher high
    hl = sl_prices[-1] > sl_prices[-2]   # higher low
    lh = sh_prices[-1] < sh_prices[-2]   # lower high
    ll = sl_prices[-1] < sl_prices[-2]   # lower low

    if hh and hl:
        return 'bullish'
    if lh and ll:
        return 'bearish'
    return 'neutral'


def _get_cached_trend(symbol: str, tf_key: str) -> str:
    """Returns cached trend or freshly fetches if expired."""
    cache_key = (symbol, tf_key)
    now       = datetime.now(timezone.utc)
    ttl       = _CACHE_TTL.get(tf_key, _DEFAULT_TTL)

    cached = _HTF_CACHE.get(cache_key)
    if cached:
        age = (now - cached['fetched_at']).total_seconds()
        if age < ttl:
            return cached['trend']

    trend = _fetch_trend(symbol, tf_key)
    _HTF_CACHE[cache_key] = {'trend': trend, 'fetched_at': now}
    return trend


# ── Public API ────────────────────────────────────────────────────────────────

def get_htf_trend(symbol: str, timeframe: str = 'D1') -> str:
    """
    Returns the structural trend on the HTF bias timeframe (Layer 1).

    timeframe: 'D1' (default), 'H4', 'H1', etc. (case-insensitive)
    Returns: 'bullish' | 'bearish' | 'neutral'
    """
    return _get_cached_trend(symbol, timeframe.lower())


def get_exec_tf_trend(symbol: str, timeframe: str = 'M15') -> str:
    """
    Returns the structural trend on an execution timeframe (Layer 2/3).
    Designed for M15 and M5 — shorter TTL cache to stay fresh.

    timeframe: 'M15' (default), 'M5', 'H1' (case-insensitive)
    Returns: 'bullish' | 'bearish' | 'neutral'
    """
    return _get_cached_trend(symbol, timeframe.lower())


def is_htf_aligned(
    symbol:          str,
    direction:       str,
    bias_timeframe:  str = 'D1',
    exec_timeframes: list[str] | None = None,
    require_all_exec: bool = False,
) -> bool:
    """
    Checks alignment across multiple timeframe layers.

    Layer 1 (bias_timeframe): MUST align — e.g. D1 must be bullish for LONG.
    Layer 2 (exec_timeframes): M15/M5 — checked for entry-level confluence.

    exec_timeframes:    List of execution TFs to check, e.g. ['M15', 'M5'].
                        If None → reads from config.MTF_EXEC_TIMEFRAMES.
    require_all_exec:   If True, ALL exec TFs must align.
                        If False, AT LEAST ONE must align (default).

    Returns False only when:
      - Bias TF is opposite direction
      - (require_all_exec=True) AND any exec TF is opposite direction
      - (require_all_exec=False) AND all exec TFs are opposite (no confluence)
    """
    # ── Layer 1: D1 bias must not contradict ─────────────────────────────────
    bias_trend = get_htf_trend(symbol, bias_timeframe)

    if direction == 'SHORT' and bias_trend == 'bullish':
        return False   # strongly wrong direction
    if direction == 'LONG' and bias_trend == 'bearish':
        return False

    # If no execution TFs configured, bias check alone is sufficient
    if exec_timeframes is None:
        try:
            from config import config
            exec_timeframes = getattr(config, 'MTF_EXEC_TIMEFRAMES', [])
        except Exception:
            exec_timeframes = []

    if not exec_timeframes:
        # No exec TFs configured; bias aligned (not contradicting) = OK
        return bias_trend in ('bullish' if direction == 'LONG' else ('bearish',), 'neutral')

    # ── Layer 2: Execution TF confluence ─────────────────────────────────────
    exec_trends = {tf: get_exec_tf_trend(symbol, tf) for tf in exec_timeframes}
    aligned_count = 0

    for tf, trend in exec_trends.items():
        if direction == 'LONG':
            aligned = trend in ('bullish', 'neutral')
        else:
            aligned = trend in ('bearish', 'neutral')

        if aligned:
            aligned_count += 1
        elif require_all_exec:
            return False  # strict mode: one misalignment = fail

    if require_all_exec:
        return True  # all passed
    # Relaxed mode: at least one exec TF must be aligned
    return aligned_count > 0


def get_full_mtf_summary(symbol: str,
                          bias_timeframe: str = 'D1',
                          exec_timeframes: list[str] | None = None) -> dict:
    """
    Returns a full summary of all MTF layer trends for a symbol.
    Useful for dashboard display and Telegram alerts.

    Returns:
        {
          'D1':  'bullish',
          'M15': 'bearish',
          'M5':  'neutral',
        }
    """
    if exec_timeframes is None:
        try:
            from config import config
            exec_timeframes = getattr(config, 'MTF_EXEC_TIMEFRAMES', ['M15', 'M5'])
        except Exception:
            exec_timeframes = ['M15', 'M5']

    summary = {bias_timeframe.upper(): get_htf_trend(symbol, bias_timeframe)}
    for tf in exec_timeframes:
        summary[tf.upper()] = get_exec_tf_trend(symbol, tf)
    return summary


def invalidate_cache(symbol: str | None = None) -> None:
    """Force cache invalidation — call after config changes or symbol changes."""
    if symbol is None:
        _HTF_CACHE.clear()
    else:
        keys_to_remove = [k for k in _HTF_CACHE if k[0] == symbol]
        for k in keys_to_remove:
            del _HTF_CACHE[k]
