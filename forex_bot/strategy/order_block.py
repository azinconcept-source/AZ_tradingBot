"""
strategy/order_block.py — Order block and demand zone detection.

SHORT side:
    find_order_block(df, bos_timestamp, use_body)  -> dict | None
    price_in_order_block(price, ob)                -> bool

LONG side (Prompt 1):
    find_demand_zone(df, bos_timestamp, use_body)  -> dict | None
"""

import pandas as pd


def _build_zone(candle_row, idx, use_body: bool) -> dict:
    """Build zone dict from a candle row. If use_body=True, use open/close."""
    o = float(candle_row['open'])
    h = float(candle_row['high'])
    l = float(candle_row['low'])
    c = float(candle_row['close'])

    if use_body:
        zone_high = max(o, c)
        zone_low  = min(o, c)
    else:
        zone_high = h
        zone_low  = l

    return {
        'timestamp': idx,
        'open':       o,
        'high':       h,
        'low':        l,
        'close':      c,
        'zone_high':  zone_high,
        'zone_low':   zone_low,
    }


def find_order_block(df, bos_timestamp, use_body: bool = True) -> dict | None:
    """
    SHORT order block: searches backwards from bos_timestamp.
    Finds the most recent BULLISH candle (last up-move before the sell-off).

    use_body=True → zone = max/min(open, close)  [Prompt 14 enhancement]
    use_body=False → zone = high / low             [legacy]
    """
    df_before = df[df.index < bos_timestamp]

    for i in range(len(df_before) - 1, -1, -1):
        candle = df_before.iloc[i]
        if candle['is_bullish']:
            return _build_zone(candle, df_before.index[i], use_body)

    return None


def find_demand_zone(df, bos_timestamp, use_body: bool = True) -> dict | None:
    """
    LONG demand zone: mirror of find_order_block().
    Searches backwards from bos_timestamp.
    Finds the most recent BEARISH candle (last down-move before the rally).

    use_body=True → zone = max/min(open, close)
    """
    df_before = df[df.index < bos_timestamp]

    for i in range(len(df_before) - 1, -1, -1):
        candle = df_before.iloc[i]
        if not candle['is_bullish']:
            return _build_zone(candle, df_before.index[i], use_body)

    return None


def price_in_order_block(current_price: float, order_block: dict | None) -> bool:
    """
    Returns True if current_price is within order_block zone.
    Works for both supply (SHORT OB) and demand (LONG OB) zones.
    """
    if order_block is None:
        return False
    return order_block['zone_low'] <= current_price <= order_block['zone_high']
