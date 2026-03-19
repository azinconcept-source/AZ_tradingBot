"""
strategy/signal_engine.py — Bidirectional signal pipeline (Prompts 1–10).

Exposes:
    run_signal_check(df, symbol, ...)  -> dict | None
    format_signal_summary(signal)      -> str

Supports both LONG and SHORT signals via mirrored SMC structure detection.
All filters (session, MTF, news, RSI, ATR, BOS strength) are configurable
via config.py and can be independently toggled.
"""

from __future__ import annotations
from datetime import datetime, timezone
import logging

from strategy.structure_detection import (
    detect_resistance, detect_support,
    detect_bearish_rejection, detect_bullish_rejection,
    detect_bos, detect_bos_up,
    detect_liquidity_sweep, detect_liquidity_pool,
    get_pip_size,
)
from strategy.order_block import find_order_block, find_demand_zone
from config import config

logger = logging.getLogger(__name__)


# ── Session helpers ───────────────────────────────────────────────────────────

def _get_session() -> str:
    """Returns the current trading session name based on UTC hour."""
    hour = datetime.now(timezone.utc).hour
    if 7 <= hour < 13:
        return 'London'
    if 13 <= hour <= 20:
        return 'New York'
    if 0 <= hour < 7:
        return 'Asian'
    return 'Off'


def _is_active_session() -> bool:
    """London + NY: 07:00–20:00 UTC."""
    hour = datetime.now(timezone.utc).hour
    return 7 <= hour <= 20


# ── MTF filter (optional import) ─────────────────────────────────────────────

def _is_htf_aligned(symbol: str, direction: str) -> bool:
    """Safe wrapper around mtf_filter.is_htf_aligned()."""
    if not getattr(config, 'MTF_FILTER_ENABLED', False):
        return True  # disabled → always aligned
    try:
        from strategy.mtf_filter import is_htf_aligned
        bias_tf     = getattr(config, 'MTF_TIMEFRAME', 'D1')
        exec_tfs    = getattr(config, 'MTF_EXEC_TIMEFRAMES', ['M15', 'M5'])
        req_all     = getattr(config, 'MTF_REQUIRE_ALL_EXEC', False)
        return is_htf_aligned(
            symbol,
            direction,
            bias_timeframe   = bias_tf,
            exec_timeframes  = exec_tfs,
            require_all_exec = req_all,
        )
    except Exception as e:
        logger.warning(f'MTF filter ({symbol}): {e}')
        return True  # fail open


# ── News filter (optional import) ────────────────────────────────────────────

def _is_news_blocked(symbol: str) -> bool:
    """Safe wrapper around news_filter.is_news_blocked()."""
    if not getattr(config, 'NEWS_FILTER_ENABLED', False):
        return False  # disabled
    try:
        from strategy.news_filter import is_news_blocked
        return is_news_blocked(symbol)
    except Exception as e:
        logger.warning(f'News filter error ({symbol}): {e}')
        return False  # fail open


# ── Core signal checkers ──────────────────────────────────────────────────────

def _check_short(
    df,
    symbol: str,
    session: str,
    min_wick_ratio: float,
    min_strength: int,
) -> dict | None:
    """Full SHORT signal pipeline. Returns signal dict or None."""

    # RSI gate (Prompt 6)
    rsi_threshold = getattr(config, 'RSI_SHORT_THRESHOLD', 60.0)
    if 'rsi' in df.columns:
        rsi_val = float(df['rsi'].iloc[-2])
        if rsi_val <= rsi_threshold:
            return None

    # Structure checks
    resistance = detect_resistance(df)
    if not resistance:
        return None

    bos_strength_mult = getattr(config, 'BOS_STRENGTH_MULT', 0.0)
    bos_result = detect_bos(df, bos_strength_mult)
    rejection  = detect_bearish_rejection(df)

    # Liquidity sweep — pool takes priority (Prompt 7)
    pool_level = detect_liquidity_pool(df, symbol=symbol)
    sweep_level = pool_level if pool_level else resistance['price']
    sweep = detect_liquidity_sweep(
        df, sweep_level, threshold_pips=5,
        symbol=symbol, direction='SHORT'
    )

    if not (bos_result['bos'] and rejection):
        return None

    # Session-specific rules (Prompt 10)
    if session == 'London' and not sweep:
        return None   # London requires liquidity sweep

    # Order block
    bos_ts = df.index[-1]
    use_body = getattr(config, 'OB_USE_BODY', True)
    ob = find_order_block(df, bos_ts, use_body=use_body)
    if ob is None:
        return None

    # Signal strength
    london_min = 2 if session == 'New York' else min_strength
    strength = sum([
        1,
        1 if sweep else 0,
        1 if pool_level else 0,
        1 if bos_result.get('broken_level') is not None else 0,
    ])
    if strength < london_min:
        return None

    # Setup type
    parts = ['BOS']
    if rejection:
        parts.append('REJ')
    if sweep:
        parts.append('LIQ')
    if pool_level:
        parts.append('EQ')
    parts.append('OB')
    setup_type = '+'.join(parts)

    atr = float(df['atr'].iloc[-2]) if 'atr' in df.columns else 0.0

    return {
        'symbol':           symbol,
        'direction':        'SHORT',
        'session':          session,
        'strength':         strength,
        'setup_type':       setup_type,
        'ob_zone_high':     ob['zone_high'],
        'ob_zone_low':      ob['zone_low'],
        'ob_atr':           atr,
        'resistance_price': resistance['price'],
        'resistance_time':  resistance['index'],
        'bos_level':        bos_result['broken_level'],
        'rejection_type':   rejection,
    }


def _check_long(
    df,
    symbol: str,
    session: str,
    min_wick_ratio: float,
    min_strength: int,
) -> dict | None:
    """Full LONG signal pipeline. Mirror of _check_short()."""

    # RSI gate (Prompt 6)
    rsi_threshold = getattr(config, 'RSI_LONG_THRESHOLD', 40.0)
    if 'rsi' in df.columns:
        rsi_val = float(df['rsi'].iloc[-2])
        if rsi_val >= rsi_threshold:
            return None

    # Structure checks
    support = detect_support(df)
    if not support:
        return None

    bos_strength_mult = getattr(config, 'BOS_STRENGTH_MULT', 0.0)
    bos_result = detect_bos_up(df, bos_strength_mult)
    rejection  = detect_bullish_rejection(df)

    # Liquidity sweep below support (stop hunt of longs)
    pool_level  = detect_liquidity_pool(df, symbol=symbol)
    sweep_level = pool_level if pool_level else support['price']
    sweep = detect_liquidity_sweep(
        df, sweep_level, threshold_pips=5,
        symbol=symbol, direction='LONG'
    )

    if not (bos_result['bos'] and rejection):
        return None

    # Session-specific rules
    if session == 'London' and not sweep:
        return None

    # Demand zone
    bos_ts = df.index[-1]
    use_body = getattr(config, 'OB_USE_BODY', True)
    oz = find_demand_zone(df, bos_ts, use_body=use_body)
    if oz is None:
        return None

    # Signal strength
    london_min = 2 if session == 'New York' else min_strength
    strength = sum([
        1,
        1 if sweep else 0,
        1 if pool_level else 0,
        1 if bos_result.get('broken_level') is not None else 0,
    ])
    if strength < london_min:
        return None

    parts = ['BOS']
    if rejection:
        parts.append('REJ')
    if sweep:
        parts.append('LIQ')
    if pool_level:
        parts.append('EQ')
    parts.append('DZ')
    setup_type = '+'.join(parts)

    atr = float(df['atr'].iloc[-2]) if 'atr' in df.columns else 0.0

    return {
        'symbol':           symbol,
        'direction':        'LONG',
        'session':          session,
        'strength':         strength,
        'setup_type':       setup_type,
        'ob_zone_high':     oz['zone_high'],
        'ob_zone_low':      oz['zone_low'],
        'ob_atr':           atr,
        'support_price':    support['price'],
        'support_time':     support['index'],
        'bos_level':        bos_result['broken_level'],
        'rejection_type':   rejection,
    }


# ── Public API ────────────────────────────────────────────────────────────────

def run_signal_check(
    df,
    symbol: str,
    enforce_session: bool = True,
    min_wick_ratio: float = 2.0,
    min_strength: int = 3,
) -> dict | None:
    """
    Runs the full bidirectional signal pipeline on the given DataFrame.

    Returns the strongest valid signal (SHORT or LONG) or None.
    SHORT is evaluated first; LONG only if SHORT produces no signal.

    All gates (session, MTF, news, ATR, RSI) are checked before direction logic.
    """
    if df is None or df.empty or len(df) < 20:
        return None

    # Session gate
    if enforce_session and not _is_active_session():
        return None

    # Sunday candle filter
    df = df[df.index.dayofweek != 6]
    if df.empty:
        return None

    # Volatility gate — Prompt 9
    min_atr = getattr(config, 'MIN_ATR_THRESHOLD', 0.0003)
    if 'atr' in df.columns and len(df) > 1:
        atr_val = float(df['atr'].iloc[-2])
        if atr_val < min_atr:
            return None

    session = _get_session()

    # News filter gate — Prompt 4
    if _is_news_blocked(symbol):
        logger.debug(f'{symbol}: blocked by news filter')
        return None

    # Check SHORT first — then LONG
    for direction in ('SHORT', 'LONG'):
        # MTF gate — Prompt 2
        if not _is_htf_aligned(symbol, direction):
            logger.debug(f'{symbol}: {direction} rejected by MTF filter')
            continue

        if direction == 'SHORT':
            signal = _check_short(df, symbol, session, min_wick_ratio, min_strength)
        else:
            signal = _check_long(df, symbol, session, min_wick_ratio, min_strength)

        if signal is not None:
            return signal

    return None


def format_signal_summary(signal: dict) -> str:
    """Returns a concise one-line summary for logging."""
    direction = signal['direction']
    if direction == 'SHORT':
        level_key = 'resistance_price'
    else:
        level_key = 'support_price'
    level = signal.get(level_key, signal.get('resistance_price', 0.0))

    return (
        f"SIGNAL | {signal['symbol']} {direction} [{signal.get('session','?')}] | "
        f"Strength: {signal['strength']} | "
        f"Setup: {signal['setup_type']} | "
        f"OB: {signal['ob_zone_low']:.5f}–{signal['ob_zone_high']:.5f}"
    )
