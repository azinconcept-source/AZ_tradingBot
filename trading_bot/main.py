import pandas as pd
from datetime import datetime, timezone

from data.mt5_connector import MT5Connector
from data.historical_collector import HistoricalCollector
from data.normalizer import normalize_ohlcv
# assuming compute_features is defined. If previous code used FeatureEngine:
try:
    from data.feature_engine import compute_features
except ImportError:
    from data.feature_engine import FeatureEngine
    def compute_features(df):
        return FeatureEngine().add_custom_features(df)

from strategy.structure_detection import detect_resistance, detect_rejection, detect_bos, detect_liquidity_sweep
from strategy.order_block import find_order_block, price_in_order_block

def is_active_session():
    """
    London + NY overlap session filter (7 <= hour <= 20 UTC)
    """
    hour = datetime.now(timezone.utc).hour
    return 7 <= hour <= 20

def main():
    print("Connecting to MT5...")
    conn = MT5Connector()
    conn.connect()

    print("Fetching EURUSD H1 data...")
    collector = HistoricalCollector()
    
    # Try using fetch as requested, fallback to fetch_ohlcv if needed
    try:
        df_raw = collector.fetch('EURUSD', 'H1', num_candles=500)
    except AttributeError:
        # Fallback to older method if available
        df_raw = collector.fetch_ohlcv('EURUSD', 'H1', limit=500)
    
    if df_raw is None or df_raw.empty:
        print("Failed to fetch data.")
        return

    print("Normalizing and computing features...")
    df = compute_features(normalize_ohlcv(df_raw))
    
    print(f"Candles before weekend filter: {len(df)}")
    # Filter Sunday candles
    df = df[df.index.dayofweek != 6]
    print(f"Candles after weekend filter: {len(df)}")
    
    # Run the signal pipeline
    print("Running signal pipeline...")
    
    # 1. Detect Resistance
    resistance = detect_resistance(df)
    
    # 2. Detect BOS
    bos_result = detect_bos(df)
    
    # 3. Detect Rejection
    rejection = detect_rejection(df)
    
    # 4. Detect Liquidity Sweep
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
        # If possible, we would add the specific ratio, but we just print YES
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
        # Use the latest candle as the BOS timestamp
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
    
    short_signal_active = False
    if resistance and bos_result['bos'] and rejection and sweep and order_block:
        short_signal_active = True
        
    print(f"Short signal active: {'YES' if short_signal_active else 'NO'}")
    
    if not is_active_session():
        print("(Note: Outside active session hours 7-20 UTC, consider ignoring signals)")
        
    print("==========================")

if __name__ == "__main__":
    main()
