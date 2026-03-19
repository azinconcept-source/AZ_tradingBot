"""
backtest/backtester.py

Core walk-forward backtester for the MT5 Forex bot.
Uses strategy signals (BOS, Order Block, Rejection) to simulate trades
on historical OHLCV data and compute performance metrics.
"""

from __future__ import annotations

import math
import pandas as pd
from dataclasses import dataclass, field
from typing import List, Optional


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class TradeResult:
    entry_time: str
    entry_price: float
    sl_price: float
    tp1_price: float
    tp2_price: float
    lot_size: float
    direction: str          # 'short' | 'long'
    status: str             # 'win_tp1' | 'win_tp2' | 'loss' | 'open_at_end'
    pnl_pips: float = 0.0
    pnl_usd: float = 0.0
    signal_strength: int = 0
    exit_time: str = ""


@dataclass
class BacktestResult:
    symbol: str = ""
    timeframe: str = ""
    total_trades: int = 0
    wins: int = 0
    losses: int = 0
    win_rate: float = 0.0
    total_pips: float = 0.0
    profit_factor: float = 0.0
    max_drawdown: float = 0.0
    sharpe: float = 0.0
    trades: List[TradeResult] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _pip_value(symbol: str) -> float:
    """
    Returns the pip size for a symbol.
    Gold (XAUUSD / XAUUSDm) → 0.10 per pip.
    JPY pairs               → 0.01 per pip.
    Everything else         → 0.0001 per pip.
    """
    sym = symbol.upper()
    if 'XAU' in sym:
        return 0.10
    if 'JPY' in sym:
        return 0.01
    return 0.0001


def _lot_size(account_balance: float, risk_pct: float,
              sl_pips: float, pip_value_per_lot: float) -> float:
    """
    Calculates position size in lots.
    pip_value_per_lot is the USD value of 1 pip on 1 lot (usually 10 for FX).
    """
    if sl_pips <= 0 or pip_value_per_lot <= 0:
        return 0.01
    risk_usd = account_balance * risk_pct
    lots = risk_usd / (sl_pips * pip_value_per_lot)
    return max(round(lots, 2), 0.01)


def _signal_strength(candle, prev_candle,
                     min_wick_ratio: float = 2.0,
                     max_ob_touches: int = 2) -> int:
    """
    Returns an integer signal strength score (0-5).
    Points are awarded for:
      +1  bearish candle
      +1  upper wick ratio >= min_wick_ratio
      +1  close in lower 30% of candle range (strong close)
      +1  larger body (body > prev body)
      +1  RSI > 55 (bearish divergence region) — optional bonus
    """
    score = 0
    if not candle.get('is_bullish', True):
        score += 1

    wick_ratio = candle.get('wick_body_ratio', 0.0)
    if pd.isna(wick_ratio):
        wick_ratio = 0.0
    if wick_ratio >= min_wick_ratio:
        score += 1

    candle_range = candle['high'] - candle['low']
    if candle_range > 0:
        close_pct = (candle['close'] - candle['low']) / candle_range
        if close_pct <= 0.30:
            score += 1

    prev_body = abs(prev_candle['close'] - prev_candle['open']) if prev_candle is not None else 0
    body = candle.get('body', abs(candle['close'] - candle['open']))
    if body > prev_body:
        score += 1

    rsi = candle.get('rsi', 50)
    if not pd.isna(rsi) and rsi > 55:
        score += 1

    return score


# ---------------------------------------------------------------------------
# Main backtester
# ---------------------------------------------------------------------------

def run_backtest(
    df: pd.DataFrame,
    symbol: str = 'EURUSDm',
    timeframe: str = 'H1',
    account_balance: float = 10_000.0,
    risk_pct: float = 0.01,
    rr_tp1: float = 1.5,
    rr_tp2: float = 3.0,
    atr_sl_multiplier: float = 1.5,
    min_strength: int = 3,
    min_wick_ratio: float = 2.0,
    max_ob_touches: int = 2,
    max_ob_age_candles: int = 50,
    enforce_session: bool = False,
) -> BacktestResult:
    """
    Walk-forward backtest over `df`.

    Parameters
    ----------
    df                : DataFrame with columns open/high/low/close/atr/is_bullish/wick_body_ratio
    symbol            : pair name (used for pip value calculation)
    timeframe         : string label e.g. 'H1'
    account_balance   : starting balance in USD
    risk_pct          : fraction of balance to risk per trade (0.01 = 1%)
    rr_tp1            : risk-reward ratio for partial TP
    rr_tp2            : risk-reward ratio for full TP
    atr_sl_multiplier : stop-loss = ATR × this multiplier
    min_strength      : minimum signal score to take a trade
    min_wick_ratio    : wick-to-body ratio required for rejection signal
    max_ob_touches    : max times OB zone can be entered
    max_ob_age_candles: max candle age of order block
    enforce_session   : if True, skip candles outside 07-20 UTC
    """

    result = BacktestResult(symbol=symbol, timeframe=timeframe)

    if df is None or len(df) < 60:
        return result

    pip = _pip_value(symbol)
    pip_usd_per_lot = 10.0  # standard FX; Gold is different but kept consistent

    equity = account_balance
    equity_curve: List[float] = [equity]
    peak_equity = equity

    open_trade: Optional[TradeResult] = None
    ob_zone: Optional[dict] = None
    ob_touch_count: int = 0
    ob_candle_idx: int = 0

    # Detect BOS + OB windows: we scan from bar 60 onwards
    START_IDX = 60

    for i in range(START_IDX, len(df)):
        current = df.iloc[i]
        prev    = df.iloc[i - 1]
        ts      = df.index[i]

        # Session filter (only relevant for live; skip for backtest)
        if enforce_session:
            if hasattr(ts, 'hour') and not (7 <= ts.hour <= 20):
                continue

        # Skip Sunday candles
        if hasattr(ts, 'dayofweek') and ts.dayofweek == 6:
            continue

        # --- Manage open trade ---
        if open_trade is not None:
            hi = current['high']
            lo = current['low']

            atr_val = current.get('atr', 0.0010)
            if pd.isna(atr_val) or atr_val == 0:
                atr_val = 0.0010

            if open_trade.direction == 'short':
                # Check SL hit first (worst case)
                if hi >= open_trade.sl_price:
                    pips = (open_trade.entry_price - open_trade.sl_price) / pip  # negative
                    pnl_usd = pips * pip_usd_per_lot * open_trade.lot_size
                    open_trade.pnl_pips = round(pips, 1)
                    open_trade.pnl_usd  = round(pnl_usd, 2)
                    open_trade.status   = 'loss'
                    open_trade.exit_time = str(ts)[:16]
                    result.trades.append(open_trade)
                    equity += pnl_usd
                    result.losses += 1
                    open_trade = None
                elif lo <= open_trade.tp2_price:
                    pips = (open_trade.entry_price - open_trade.tp2_price) / pip
                    pnl_usd = pips * pip_usd_per_lot * open_trade.lot_size
                    open_trade.pnl_pips = round(pips, 1)
                    open_trade.pnl_usd  = round(pnl_usd, 2)
                    open_trade.status   = 'win_tp2'
                    open_trade.exit_time = str(ts)[:16]
                    result.trades.append(open_trade)
                    equity += pnl_usd
                    result.wins += 1
                    open_trade = None
                elif lo <= open_trade.tp1_price:
                    # Partial TP1 — count as win, keep trade open conceptually
                    # Simplified: take full profit at TP1 price
                    pips = (open_trade.entry_price - open_trade.tp1_price) / pip
                    pnl_usd = pips * pip_usd_per_lot * open_trade.lot_size
                    open_trade.pnl_pips = round(pips, 1)
                    open_trade.pnl_usd  = round(pnl_usd, 2)
                    open_trade.status   = 'win_tp1'
                    open_trade.exit_time = str(ts)[:16]
                    result.trades.append(open_trade)
                    equity += pnl_usd
                    result.wins += 1
                    open_trade = None

            # Equity tracking
            equity_curve.append(round(equity, 2))
            peak_equity = max(peak_equity, equity)
            continue

        # --- Look for new trade signal ---

        # 1. Detect BOS: latest close broke below a recent swing low
        #    (look back up to 50 candles for a swing low)
        bos_detected = False
        broken_level = None
        lookback = df.iloc[max(0, i - 50): i]
        swing_lows = lookback[lookback.get('swing_low', pd.Series(dtype=bool)) == True]

        if len(swing_lows) > 0:
            recent_swing_low = swing_lows.iloc[-1]['low']
            if current['close'] < recent_swing_low:
                bos_detected = True
                broken_level = recent_swing_low

        # 2. Order block: most recent bullish candle before BOS
        if bos_detected and ob_zone is None:
            for j in range(i - 1, max(0, i - max_ob_age_candles), -1):
                cj = df.iloc[j]
                if cj.get('is_bullish', False):
                    ob_zone = {
                        'zone_high': float(cj['high']),
                        'zone_low':  float(cj['low']),
                        'born_idx':  j,
                    }
                    ob_touch_count = 0
                    ob_candle_idx  = i
                    break

        # Reset stale OB
        if ob_zone is not None and (i - ob_candle_idx) > max_ob_age_candles:
            ob_zone = None

        # 3. Rejection signal in last 3 candles
        rejection = False
        if i >= 3:
            recent_closed = df.iloc[i - 3: i]
            for _, rc in recent_closed.iterrows():
                wr = rc.get('wick_body_ratio', 0.0)
                if pd.isna(wr):
                    wr = 0.0
                if wr >= min_wick_ratio and not rc.get('is_bullish', True):
                    rejection = True
                    break

        # 4. Entry: price returns to OB zone
        if ob_zone is not None and rejection:
            price_in_ob = ob_zone['zone_low'] <= current['close'] <= ob_zone['zone_high']
            if price_in_ob and ob_touch_count < max_ob_touches:
                # Score signal
                strength = _signal_strength(
                    {**current.to_dict(), 'wick_body_ratio': current.get('wick_body_ratio', 0)},
                    prev.to_dict(),
                    min_wick_ratio=min_wick_ratio,
                )
                ob_touch_count += 1

                if strength >= min_strength:
                    # Calculate SL/TP
                    atr_val = current.get('atr', 0.0010)
                    if pd.isna(atr_val) or atr_val == 0:
                        atr_val = 0.0010

                    entry  = current['close']
                    sl     = entry + atr_val * atr_sl_multiplier
                    sl_dist = sl - entry
                    tp1    = entry - sl_dist * rr_tp1
                    tp2    = entry - sl_dist * rr_tp2

                    sl_pips = sl_dist / pip
                    lots    = _lot_size(equity, risk_pct, sl_pips, pip_usd_per_lot)

                    open_trade = TradeResult(
                        entry_time     = str(ts)[:16],
                        entry_price    = round(entry, 5),
                        sl_price       = round(sl, 5),
                        tp1_price      = round(tp1, 5),
                        tp2_price      = round(tp2, 5),
                        lot_size       = lots,
                        direction      = 'short',
                        status         = 'open',
                        signal_strength= strength,
                    )

        equity_curve.append(round(equity, 2))
        peak_equity = max(peak_equity, equity)

    # Force-close any trade still open at end of data
    if open_trade is not None:
        open_trade.status = 'open_at_end'
        result.trades.append(open_trade)

    # --- Compute metrics ---
    result.total_trades = len([t for t in result.trades if t.status != 'open_at_end'])

    closed = [t for t in result.trades if t.status != 'open_at_end']
    result.wins   = len([t for t in closed if t.status.startswith('win')])
    result.losses = len([t for t in closed if t.status == 'loss'])

    if result.total_trades > 0:
        result.win_rate = round(result.wins / result.total_trades * 100, 1)
    else:
        result.win_rate = 0.0

    result.total_pips = round(sum(t.pnl_pips for t in closed), 1)

    gross_win  = sum(t.pnl_usd for t in closed if t.pnl_usd > 0)
    gross_loss = abs(sum(t.pnl_usd for t in closed if t.pnl_usd < 0))
    result.profit_factor = round(gross_win / gross_loss, 2) if gross_loss > 0 else round(gross_win, 2)

    # Max drawdown from equity curve
    if len(equity_curve) > 1:
        eq_series = pd.Series(equity_curve)
        rolling_max = eq_series.cummax()
        dd = (eq_series - rolling_max) / rolling_max * 100
        result.max_drawdown = round(abs(dd.min()), 2)
    else:
        result.max_drawdown = 0.0

    # Sharpe (annualised) — using per-trade returns
    if len(closed) > 1:
        returns = pd.Series([t.pnl_usd for t in closed])
        mean_r  = returns.mean()
        std_r   = returns.std()
        if std_r > 0:
            # Annualise: assume ~252 trading days, 1 trade per day on average
            result.sharpe = round((mean_r / std_r) * math.sqrt(252), 2)
        else:
            result.sharpe = 0.0
    else:
        result.sharpe = 0.0

    return result


# ---------------------------------------------------------------------------
# Multi-pair runner
# ---------------------------------------------------------------------------

def run_multi_pair_backtest(
    symbols: list,
    timeframe: str = 'H1',
    account_balance: float = 10_000.0,
    **kwargs
) -> dict:
    """
    Runs the backtest across multiple pairs and returns a combined
    results dictionary keyed by symbol.
    """
    from database.db import load_candles

    all_results = {}
    for symbol in symbols:
        print(f"\nBacktesting {symbol}...")
        df = load_candles(symbol, timeframe, limit=15000)
        if df is None or len(df) < 200:
            count = len(df) if df is not None else 0
            print(f"  Skipped — insufficient data ({count} candles)")
            continue
        result = run_backtest(df, symbol=symbol, timeframe=timeframe,
                              account_balance=account_balance, **kwargs)
        all_results[symbol] = result
        print(f"  Trades: {result.total_trades} | "
              f"WR: {result.win_rate:.1f}% | "
              f"PF: {result.profit_factor}")
    return all_results


def get_equity_curve(result: BacktestResult) -> list:
    """Reconstruct running equity from trade list for charting."""
    equity = [10_000.0]
    running = 10_000.0
    for trade in sorted(result.trades, key=lambda t: t.entry_time):
        running += trade.pnl_usd
        equity.append(round(running, 2))
    return equity
