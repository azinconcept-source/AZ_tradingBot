import MetaTrader5 as mt5
from dataclasses import dataclass


# pip size per symbol — critical for correct sizing
PIP_SIZE = {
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
    'XAUUSD': 0.10,    'XAUUSDm': 0.10,  # Gold: 1 pip = $0.10
    'XAGUSD': 0.001,   'XAGUSDm': 0.001, # Silver
}

# USD value per pip per 1.0 standard lot
PIP_VALUE_PER_LOT = {
    'EURUSD': 10.0,  'EURUSDm': 10.0,
    'GBPUSD': 10.0,  'GBPUSDm': 10.0,
    'AUDUSD': 10.0,  'AUDUSDm': 10.0,
    'NZDUSD': 10.0,  'NZDUSDm': 10.0,
    'USDCAD': 7.30,  'USDCADm': 7.30,  # varies with USDCAD rate
    'USDCHF': 11.20, 'USDCHFm': 11.20, # varies with USDCHF rate
    'USDJPY': 9.10,  'USDJPYm': 9.10,  # varies with USDJPY rate
    'GBPJPY': 9.10,  'GBPJPYm': 9.10,
    'EURJPY': 9.10,  'EURJPYm': 9.10,
    'CADJPY': 9.10,  'CADJPYm': 9.10,
    'CHFJPY': 9.10,  'CHFJPYm': 9.10,
    'AUDJPY': 9.10,  'AUDJPYm': 9.10,
    'XAUUSD': 10.0,  'XAUUSDm': 10.0,  # Gold: $10 per pip per lot
    'XAGUSD': 50.0,  'XAGUSDm': 50.0,
}


@dataclass
class SizeResult:
    lot_size:       float
    risk_usd:       float
    sl_pips:        float
    pip_value:      float
    balance_used:   float
    approved:       bool
    reason:         str = ''


def calculate_lot_size(
    symbol: str,
    account_balance: float,
    risk_pct: float,
    sl_distance_price: float,
    min_sl_pips: float = 5.0,
    max_sl_pips: float = 350.0,
) -> SizeResult:
    """
    Calculates position size based on fixed-risk model.

    risk_usd = account_balance × risk_pct
    lot_size = risk_usd / (sl_pips × pip_value_per_lot)

    Validates against broker min/max lot and reasonable SL range.
    Gold uses wider SL limits by default (handled via max_sl_pips).
    """
    pip      = PIP_SIZE.get(symbol, 0.0001)
    pip_val  = PIP_VALUE_PER_LOT.get(symbol, 10.0)

    # Try to get live pip value from MT5 (more accurate for cross pairs)
    info = mt5.symbol_info(symbol)
    if info and hasattr(info, 'trade_tick_value') and info.trade_tick_value > 0:
        tick_size = info.point
        ticks_per_pip = pip / tick_size if tick_size > 0 else 1
        pip_val = info.trade_tick_value * ticks_per_pip

    sl_pips = sl_distance_price / pip

    # Gold and Silver use points worth $0.10 each — their "pip" count
    # is naturally 10–20× higher than Forex. Auto-raise the ceiling.
    WIDE_SL_SYMBOLS = {'XAUUSD','XAUUSDm','XAGUSD','XAGUSDm','XPTUSD','XPTUSDm'}
    if symbol in WIDE_SL_SYMBOLS:
        max_sl_pips = max(max_sl_pips, 500.0)

    # Validate SL is within sane range
    if sl_pips < min_sl_pips:
        return SizeResult(0.01, 0, sl_pips, pip_val,
                          account_balance, False,
                          f'SL too tight: {sl_pips:.1f} pips (min {min_sl_pips})')

    if sl_pips > max_sl_pips:
        return SizeResult(0.01, 0, sl_pips, pip_val,
                          account_balance, False,
                          f'SL too wide: {sl_pips:.1f} pips (max {max_sl_pips})')

    risk_usd = account_balance * risk_pct
    raw_lots = risk_usd / (sl_pips * pip_val)

    # Clamp to broker constraints
    vol_min  = info.volume_min  if info else 0.01
    vol_max  = info.volume_max  if info else 100.0
    vol_step = info.volume_step if info else 0.01

    clamped = max(vol_min, min(raw_lots, vol_max))
    # Round to broker's step size
    stepped = round(round(clamped / vol_step) * vol_step, 2)
    final   = max(vol_min, stepped)

    return SizeResult(
        lot_size     = final,
        risk_usd     = round(final * sl_pips * pip_val, 2),
        sl_pips      = round(sl_pips, 1),
        pip_value    = round(pip_val, 4),
        balance_used = account_balance,
        approved     = True,
    )


def calculate_sl_tp(
    entry_price: float,
    atr: float,
    direction: str,
    symbol: str,
    atr_sl_mult: float = 1.5,
    rr_tp1: float = 1.5,
    rr_tp2: float = 3.0,
) -> dict:
    """
    Computes SL and both TP levels from ATR.
    Returns prices rounded to symbol's decimal precision.
    """
    pip = PIP_SIZE.get(symbol, 0.0001)
    # Minimum SL = 10 pips regardless of ATR
    sl_dist = max(atr * atr_sl_mult, pip * 10)

    if direction == 'SHORT':
        sl  = round(entry_price + sl_dist, 5)
        tp1 = round(entry_price - sl_dist * rr_tp1, 5)
        tp2 = round(entry_price - sl_dist * rr_tp2, 5)
    else:  # LONG
        sl  = round(entry_price - sl_dist, 5)
        tp1 = round(entry_price + sl_dist * rr_tp1, 5)
        tp2 = round(entry_price + sl_dist * rr_tp2, 5)

    return {
        'sl':       sl,
        'tp1':      tp1,
        'tp2':      tp2,
        'sl_dist':  round(sl_dist, 5),
        'sl_pips':  round(sl_dist / pip, 1),
    }
