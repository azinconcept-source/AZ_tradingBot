"""
main.py — MT5 Forex Bot entry point.

Sections:
  1. fetch_backtest_data() — pull 2 years of H1 history per pair
  2. main()               — live signal pipeline (signal demo)
  3. __main__ block       — fetch data, then run single + multi-pair backtests
"""

import pandas as pd
from datetime import datetime, timezone

from data.mt5_connector import MT5Connector
from data.historical_collector import HistoricalCollector
from data.normalizer import normalize_ohlcv

# Feature engine — support both API styles
try:
    from data.feature_engine import compute_features
except ImportError:
    from data.feature_engine import FeatureEngine
    def compute_features(df):
        return FeatureEngine().add_custom_features(df)

from strategy.structure_detection import detect_resistance, detect_rejection, detect_bos, detect_liquidity_sweep
from strategy.order_block import find_order_block, price_in_order_block
from database.db import save_candles, load_candles


# ===========================================================================
# Step 1 — Historical data fetcher
# ===========================================================================

def fetch_backtest_data(symbol: str, timeframe: str = 'H1', years: int = 2) -> int:
    """
    Fetches N years of historical data for a symbol, normalises it,
    computes features, and saves it to the database.

    H1 candles in N years accounting for ~5/7 market days.
    """
    candles_needed = int(years * 365 * 24 * (5 / 7))

    print(f"Fetching {candles_needed} candles for {symbol}...")
    collector = HistoricalCollector()
    raw = collector.fetch(symbol, timeframe, candles_needed)

    if raw is None or raw.empty:
        print(f"  FAILED — check symbol name and MT5 connection")
        return 0

    df = compute_features(normalize_ohlcv(raw))
    save_candles(df, symbol, timeframe)
    print(f"  OK — {len(df)} candles saved")
    return len(df)


# ===========================================================================
# Session filter (used by live pipeline only)
# ===========================================================================

def is_active_session() -> bool:
    """London + NY overlap session filter (7 <= hour <= 20 UTC)."""
    hour = datetime.now(timezone.utc).hour
    return 7 <= hour <= 20


# ===========================================================================
# Step 2 — Live signal pipeline
# ===========================================================================

def main():
    print("Connecting to MT5...")
    conn = MT5Connector()
    conn.connect()

    print("Fetching EURUSDm H1 data...")
    collector = HistoricalCollector()

    try:
        df_raw = collector.fetch('EURUSDm', 'H1', num_candles=500)
    except AttributeError:
        df_raw = collector.fetch_ohlcv('EURUSDm', 'H1', limit=500)

    if df_raw is None or df_raw.empty:
        print("Failed to fetch data.")
        return

    print("Normalizing and computing features...")
    df = compute_features(normalize_ohlcv(df_raw))

    print(f"Candles before weekend filter: {len(df)}")
    df = df[df.index.dayofweek != 6]
    print(f"Candles after weekend filter: {len(df)}")

    print("Running signal pipeline...")

    resistance = detect_resistance(df)
    bos_result = detect_bos(df)
    rejection  = detect_rejection(df)
    sweep = False
    if resistance:
        sweep = detect_liquidity_sweep(df, resistance['price'], threshold_pips=5)

    print("\n===== SIGNAL SUMMARY =====")
    if resistance:
        res_time = resistance['index'].strftime('%Y-%m-%d %H:%M')
        print(f"Resistance:    {resistance['price']:.5f} ({res_time})")
    else:
        print("Resistance:    None")

    if bos_result['bos']:
        print(f"BOS detected:  YES — broke {bos_result['broken_level']:.5f}")
    else:
        print("BOS detected:  NO")

    if rejection:
        print("Rejection:     YES")
    else:
        print("Rejection:     NO")

    if sweep:
        print("Liq. sweep:    YES")
    else:
        print("Liq. sweep:    NO")

    print("")

    order_block = None
    if bos_result['bos'] and rejection:
        bos_timestamp = df.index[-1]
        order_block = find_order_block(df, bos_timestamp)
        print("Order block zone:")
        if order_block:
            print(f"  High: {order_block['zone_high']:.5f}")
            print(f"  Low:  {order_block['zone_low']:.5f}")
            print("  Entry: wait for price to return to this zone")
        else:
            print("  Not found")
    else:
        print("Order block zone:")
        print("  N/A (Requires BOS and Rejection)")

    print("")

    short_signal_active = (
        resistance and bos_result['bos'] and rejection and sweep and order_block
    )
    print(f"Short signal active: {'YES' if short_signal_active else 'NO'}")

    if not is_active_session():
        print("(Note: Outside active session hours 7-20 UTC; signals may be unreliable)")

    print("==========================")



# ===========================================================================
# Step 2b — Risk engine isolation test
# ===========================================================================

def run_risk_engine_test():
    """
    Tests position sizing independently of live trading.
    Run this after connecting to MT5 to verify the risk engine is working.
    """
    from risk.risk_engine import RiskEngine
    from risk.position_sizer import calculate_lot_size, calculate_sl_tp

    print('\n===== RISK ENGINE TEST =====')

    engine = RiskEngine(
        risk_pct           = 0.01,
        max_daily_loss_pct = 0.03,
        max_open_trades    = 3,
        kill_switch_dd_pct = 0.10,
    )

    status = engine.status()
    print('\nEngine status:')
    for k, v in status.items():
        print(f'  {k:<25} {v}')

    # --- EURUSD sizing test ---
    print('\n--- EURUSDm sizing test ---')
    levels_eur = calculate_sl_tp(
        entry_price = 1.08500,
        atr         = 0.00080,
        direction   = 'SHORT',
        symbol      = 'EURUSDm',
        atr_sl_mult = 1.5,
        rr_tp1      = 1.5,
        rr_tp2      = 3.0,
    )
    size_eur = calculate_lot_size(
        symbol            = 'EURUSDm',
        account_balance   = 10000.0,
        risk_pct          = 0.01,
        sl_distance_price = levels_eur['sl_dist'],
    )
    print(f'  Entry:        1.08500')
    print(f'  SL:           {levels_eur["sl"]} ({levels_eur["sl_pips"]} pips)')
    print(f'  TP1:          {levels_eur["tp1"]}')
    print(f'  TP2:          {levels_eur["tp2"]}')
    print(f'  Lot size:     {size_eur.lot_size}')
    print(f'  Risk USD:     ${size_eur.risk_usd}')
    print(f'  Approved:     {size_eur.approved}')

    # --- Gold sizing test ---
    print('\n--- XAUUSDm sizing test ---')
    levels_gold = calculate_sl_tp(
        entry_price = 2318.50,
        atr         = 8.50,
        direction   = 'SHORT',
        symbol      = 'XAUUSDm',
        atr_sl_mult = 2.0,
        rr_tp1      = 1.5,
        rr_tp2      = 2.5,
    )
    size_gold = calculate_lot_size(
        symbol            = 'XAUUSDm',
        account_balance   = 10000.0,
        risk_pct          = 0.005,
        sl_distance_price = levels_gold['sl_dist'],
        max_sl_pips       = 300.0,
    )
    print(f'  Entry:        2318.50')
    print(f'  SL:           {levels_gold["sl"]} ({levels_gold["sl_pips"]} pips)')
    print(f'  TP1:          {levels_gold["tp1"]}')
    print(f'  TP2:          {levels_gold["tp2"]}')
    print(f'  Lot size:     {size_gold.lot_size}')
    print(f'  Risk USD:     ${size_gold.risk_usd}')
    print(f'  Approved:     {size_gold.approved}')

    print('\n===== END RISK ENGINE TEST =====\n')


# ===========================================================================
# Step 3 — Backtest entry point
# ===========================================================================

if __name__ == '__main__':
    from backtest.backtester import run_backtest, run_multi_pair_backtest
    from backtest.report import print_report, print_multi_pair_summary

    # -----------------------------------------------------------------------
    # Fetch 2 years of historical data for all pairs
    # -----------------------------------------------------------------------
    print("\n========== FETCHING HISTORICAL DATA ==========")
    conn = MT5Connector()
    conn.connect()

    pairs = ['EURUSDm', 'GBPUSDm', 'USDJPYm', 'XAUUSDm']
    for pair in pairs:
        fetch_backtest_data(pair, 'H1', years=2)

    # -----------------------------------------------------------------------
    # Single pair backtest — EURUSDm
    # -----------------------------------------------------------------------
    print("\n--- Single pair backtest: EURUSDm ---")
    df_eur = load_candles('EURUSDm', 'H1', limit=15000)

    if df_eur is not None and len(df_eur) >= 200:
        result_eur = run_backtest(
            df_eur,
            symbol='EURUSDm',
            timeframe='H1',
            account_balance=10_000.0,
            risk_pct=0.01,
            rr_tp1=1.5,
            rr_tp2=3.0,
            atr_sl_multiplier=1.5,
            min_strength=3,
            enforce_session=False,   # must be False for historical data
        )
        print_report(result_eur, verbose=True)

        # --- Out-of-sample (train/test) split ---
        split_idx    = int(len(df_eur) * 0.7)
        df_train     = df_eur.iloc[:split_idx]
        df_test      = df_eur.iloc[split_idx:]

        result_train = run_backtest(df_train, symbol='EURUSDm', timeframe='H1',
                                    account_balance=10_000.0, risk_pct=0.01,
                                    rr_tp1=1.5, rr_tp2=3.0, atr_sl_multiplier=1.5,
                                    min_strength=3, enforce_session=False)
        result_test  = run_backtest(df_test,  symbol='EURUSDm', timeframe='H1',
                                    account_balance=10_000.0, risk_pct=0.01,
                                    rr_tp1=1.5, rr_tp2=3.0, atr_sl_multiplier=1.5,
                                    min_strength=3, enforce_session=False)

        print("TRAINING SET (70%):")
        print_report(result_train, verbose=False)
        print("TEST SET — out of sample (30%):")
        print_report(result_test, verbose=False)

        wr_delta = abs(result_test.win_rate - result_train.win_rate)
        if wr_delta <= 10:
            print(f"  Strategy generalises — WR delta = {wr_delta:.1f}pp (within 10pp threshold)")
        else:
            print(f"  WARNING: WR delta = {wr_delta:.1f}pp — possible overfitting, tune parameters")
    else:
        print("  Not enough EURUSDm data — skipping single-pair backtest")

    # -----------------------------------------------------------------------
    # Gold with its own conservative parameter set
    # -----------------------------------------------------------------------
    print("\n--- Gold (XAUUSDm) specific backtest ---")
    df_gold = load_candles('XAUUSDm', 'H1', limit=15000)

    if df_gold is not None and len(df_gold) >= 200:
        result_gold = run_backtest(
            df_gold,
            symbol='XAUUSDm',
            timeframe='H1',
            account_balance=10_000.0,
            risk_pct=0.005,           # half size — Gold is volatile
            rr_tp1=1.5,
            rr_tp2=2.5,               # slightly closer TP — Gold reverses faster
            atr_sl_multiplier=2.0,    # wider SL — Gold is noisy
            min_strength=4,           # require stronger signals on Gold
            enforce_session=False,
        )
        print_report(result_gold, verbose=True)
    else:
        print("  Not enough XAUUSDm data — skipping Gold-specific backtest")

    # -----------------------------------------------------------------------
    # Multi-pair backtest
    # -----------------------------------------------------------------------
    print("\n--- Multi-pair backtest ---")
    all_results = run_multi_pair_backtest(
        symbols=pairs,
        timeframe='H1',
        account_balance=10_000.0,
        risk_pct=0.01,
        rr_tp1=1.5,
        rr_tp2=3.0,
        atr_sl_multiplier=1.5,
        min_strength=3,
        enforce_session=False,
    )
    print_multi_pair_summary(all_results)

    print("\nDashboard: run  →  streamlit run monitoring/dashboard.py")


# ── TEST 3: Trade manager ─────────────────────────────────────────────────────────
if __name__ == '__main__':
    from data.mt5_connector import MT5Connector
    from execution.trade_manager import manage_open_trades

    conn = MT5Connector()
    if not conn.connect():
        print("MT5 not connected")
    else:
        print("\n===== TEST 3: TRADE MANAGER =====")
        actions = manage_open_trades(magic=20250101)
        if actions == []:
            print("  PASS \u2014 no open positions, nothing to manage")
        else:
            print(f"  Actions taken on existing positions: {actions}")
        conn.disconnect()
