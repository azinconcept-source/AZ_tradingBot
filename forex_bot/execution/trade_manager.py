"""
execution/trade_manager.py — Open trade management (Prompts 1, 5).

Manages ALL open bot positions (both SHORT and LONG).

Features:
  - Break-even: move SL to entry+buffer when profit ≥ 1×SL distance
  - Partial TP: close 50% at 1.5R, move SL to break-even (no duplicate)
  - Trailing stop: follow price after break-even is set
  - Closed-trade detection: query MT5 history and return closed deals

LONG vs SHORT logic is symmetric:
  SHORT: profit = entry - current_bid (price moving down)
  LONG:  profit = current_ask - entry  (price moving up)
"""

import MetaTrader5 as mt5
import pandas as pd
from datetime import datetime, timezone
from execution.order_manager import modify_sl_tp, close_position, partial_close
from monitoring.logger import logger

# ── Defensive constant fallbacks ──────────────────────────────────────────────
if not hasattr(mt5, 'DEAL_ENTRY_OUT'):
    mt5.DEAL_ENTRY_OUT = 1
if not hasattr(mt5, 'POSITION_TYPE_SELL'):
    mt5.POSITION_TYPE_SELL = 1
if not hasattr(mt5, 'POSITION_TYPE_BUY'):
    mt5.POSITION_TYPE_BUY = 0
if not hasattr(mt5, 'TIMEFRAME_H1'):
    mt5.TIMEFRAME_H1 = 16385


PIP_SIZE = {
    'EURUSD': 0.0001,  'EURUSDm': 0.0001,
    'GBPUSD': 0.0001,  'GBPUSDm': 0.0001,
    'USDJPY': 0.01,    'USDJPYm': 0.01,
    'AUDUSD': 0.0001,  'AUDUSDm': 0.0001,
    'NZDUSD': 0.0001,  'NZDUSDm': 0.0001,
    'USDCAD': 0.0001,  'USDCADm': 0.0001,
    'USDCHF': 0.0001,  'USDCHFm': 0.0001,
    'GBPJPY': 0.01,    'GBPJPYm': 0.01,
    'EURJPY': 0.01,    'EURJPYm': 0.01,
    'XAUUSD': 0.10,    'XAUUSDm': 0.10,
}

# ── Partial TP state tracker ────────────────────────────────────────────────
# Persists in memory for the lifetime of the process.
# Tickets here have already received a partial close — do not repeat.
_partial_tp_done: set[int] = set()


def _get_atr(symbol: str, timeframe=mt5.TIMEFRAME_H1, period: int = 14) -> float:
    """Fetch live ATR directly from MT5 rates — no pandas needed."""
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, period + 5)
    if rates is None or len(rates) < period:
        return PIP_SIZE.get(symbol, 0.0001) * 15  # fallback: 15 pips

    true_ranges = []
    for i in range(1, len(rates)):
        high       = rates[i]['high']
        low        = rates[i]['low']
        prev_close = rates[i - 1]['close']
        tr = max(high - low,
                 abs(high - prev_close),
                 abs(low  - prev_close))
        true_ranges.append(tr)

    return sum(true_ranges[-period:]) / period


def manage_open_trades(
    magic:            int   = 20250101,
    trail_atr_mult:   float = 1.0,
    be_trigger_rr:    float = 1.0,   # move to BE when profit = 1× SL distance
    partial_tp_rr:    float = 1.5,   # close 50% when profit = 1.5× SL distance
) -> list[dict]:
    """
    Called every candle close. Iterates all bot positions and applies:
      1. Partial TP:   close 50% at partial_tp_rr × SL dist → move SL to BE
      2. Break-even:   move SL to entry when profit ≥ be_trigger_rr × SL dist
      3. Trailing:     keep SL a fixed ATR distance behind price

    Handles both LONG (POSITION_TYPE_BUY) and SHORT (POSITION_TYPE_SELL).
    Returns list of management actions taken (for logging/alerting).
    """
    positions = mt5.positions_get() or []
    our_pos   = [p for p in positions if p.magic == magic]
    actions   = []

    for pos in our_pos:
        is_short = pos.type == mt5.POSITION_TYPE_SELL
        is_long  = pos.type == mt5.POSITION_TYPE_BUY

        if not (is_short or is_long):
            continue

        tick = mt5.symbol_info_tick(pos.symbol)
        if tick is None:
            continue

        entry      = pos.price_open
        current_sl = pos.sl
        current_tp = pos.tp
        pip        = PIP_SIZE.get(pos.symbol, 0.0001)
        atr        = _get_atr(pos.symbol)

        if current_sl == 0:
            continue  # no SL set — skip management

        sl_dist = abs(entry - current_sl)  # original SL distance

        if is_short:
            current_price = tick.bid
            profit_dist   = entry - current_price          # positive when winning
            # ── Partial TP ──────────────────────────────────────────────────
            if (pos.ticket not in _partial_tp_done
                    and profit_dist >= sl_dist * partial_tp_rr):
                half_vol = round(pos.volume / 2, 2)
                ok = partial_close(pos.ticket, pos.symbol, half_vol, magic)
                if ok:
                    # Move SL to break-even + 2 pip buffer
                    be_sl = round(entry + pip * 2, 5)
                    modify_sl_tp(pos.ticket, pos.symbol, be_sl, current_tp)
                    _partial_tp_done.add(pos.ticket)
                    msg = (f'Partial TP: {pos.symbol} SHORT ticket {pos.ticket} '
                           f'closed {half_vol} lots @ BE+2pip')
                    logger.info(msg)
                    actions.append({'action': 'partial_tp', 'symbol': pos.symbol,
                                    'ticket': pos.ticket, 'volume': half_vol})
                    current_sl = be_sl  # update for trailing check below

            # ── Break-even ──────────────────────────────────────────────────
            if (profit_dist >= sl_dist * be_trigger_rr
                    and current_sl > entry):
                new_sl = round(entry + pip * 2, 5)
                ok = modify_sl_tp(pos.ticket, pos.symbol, new_sl, current_tp)
                if ok:
                    msg = (f'Break-even: {pos.symbol} SHORT ticket {pos.ticket} '
                           f'SL → {new_sl} (was {current_sl:.5f})')
                    logger.info(msg)
                    actions.append({'action': 'breakeven', 'symbol': pos.symbol,
                                    'ticket': pos.ticket, 'new_sl': new_sl})
                    current_sl = new_sl

            # ── Trailing stop ────────────────────────────────────────────────
            trail_sl = round(current_price + atr * trail_atr_mult, 5)
            if trail_sl < current_sl:
                ok = modify_sl_tp(pos.ticket, pos.symbol, trail_sl, current_tp)
                if ok:
                    pips_moved = round((current_sl - trail_sl) / pip, 1)
                    msg = (f'Trail SHORT: {pos.symbol} ticket {pos.ticket} '
                           f'SL {current_sl:.5f} → {trail_sl:.5f} ({pips_moved}p)')
                    logger.info(msg)
                    actions.append({'action': 'trail', 'symbol': pos.symbol,
                                    'ticket': pos.ticket, 'new_sl': trail_sl})

        elif is_long:
            current_price = tick.ask
            profit_dist   = current_price - entry

            # ── Partial TP ──────────────────────────────────────────────────
            if (pos.ticket not in _partial_tp_done
                    and profit_dist >= sl_dist * partial_tp_rr):
                half_vol = round(pos.volume / 2, 2)
                ok = partial_close(pos.ticket, pos.symbol, half_vol, magic)
                if ok:
                    # Move SL to break-even - 2 pip buffer
                    be_sl = round(entry - pip * 2, 5)
                    modify_sl_tp(pos.ticket, pos.symbol, be_sl, current_tp)
                    _partial_tp_done.add(pos.ticket)
                    msg = (f'Partial TP: {pos.symbol} LONG ticket {pos.ticket} '
                           f'closed {half_vol} lots @ BE-2pip')
                    logger.info(msg)
                    actions.append({'action': 'partial_tp', 'symbol': pos.symbol,
                                    'ticket': pos.ticket, 'volume': half_vol})
                    current_sl = be_sl

            # ── Break-even ──────────────────────────────────────────────────
            if (profit_dist >= sl_dist * be_trigger_rr
                    and current_sl < entry):
                new_sl = round(entry - pip * 2, 5)
                ok = modify_sl_tp(pos.ticket, pos.symbol, new_sl, current_tp)
                if ok:
                    msg = (f'Break-even: {pos.symbol} LONG ticket {pos.ticket} '
                           f'SL → {new_sl} (was {current_sl:.5f})')
                    logger.info(msg)
                    actions.append({'action': 'breakeven', 'symbol': pos.symbol,
                                    'ticket': pos.ticket, 'new_sl': new_sl})
                    current_sl = new_sl

            # ── Trailing stop ────────────────────────────────────────────────
            trail_sl = round(current_price - atr * trail_atr_mult, 5)
            if trail_sl > current_sl:   # trail UP for LONG
                ok = modify_sl_tp(pos.ticket, pos.symbol, trail_sl, current_tp)
                if ok:
                    pips_moved = round((trail_sl - current_sl) / pip, 1)
                    msg = (f'Trail LONG: {pos.symbol} ticket {pos.ticket} '
                           f'SL {current_sl:.5f} → {trail_sl:.5f} ({pips_moved}p)')
                    logger.info(msg)
                    actions.append({'action': 'trail', 'symbol': pos.symbol,
                                    'ticket': pos.ticket, 'new_sl': trail_sl})

    return actions


def check_closed_trades(
    magic:          int = 20250101,
    lookback_hours: int = 24,
) -> list[dict]:
    """
    Checks MT5 deal history for recently closed positions.
    Returns list of closed trade dicts for DB update and Telegram alerts.

    Call this every candle close alongside manage_open_trades().
    """
    from_ts = int(
        (datetime.now(timezone.utc).timestamp()) - lookback_hours * 3600
    )

    deals = mt5.history_deals_get(from_ts, int(datetime.now().timestamp()))
    if deals is None:
        return []

    closed = []
    for deal in deals:
        if deal.magic != magic:
            continue
        if deal.entry != mt5.DEAL_ENTRY_OUT:   # only closing deals
            continue

        # Clean up partial TP tracker when position is fully closed
        if deal.position_id in _partial_tp_done:
            _partial_tp_done.discard(deal.position_id)

        pip      = PIP_SIZE.get(deal.symbol, 0.0001)
        pnl_pips = round(deal.profit / (deal.volume * 10) / pip * 0.1, 1) \
                   if deal.volume > 0 else 0.0

        closed.append({
            'ticket':      deal.position_id,
            'symbol':      deal.symbol,
            'close_time':  datetime.fromtimestamp(deal.time,
                           tz=timezone.utc).isoformat(),
            'close_price': deal.price,
            'pnl_usd':     round(deal.profit, 2),
            'pnl_pips':    pnl_pips,
            'status':      'win' if deal.profit > 0 else 'loss',
            'volume':      deal.volume,
        })

    return closed
