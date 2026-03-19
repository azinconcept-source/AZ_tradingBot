import pandas as pd

def find_order_block(df, bos_timestamp):
    """
    Searches backwards from `bos_timestamp` in the DataFrame. 
    Finds the most recent bullish candle (is_bullish is True) before that timestamp. 
    Returns a dict: 
    {'timestamp': ..., 'open': ..., 'high': ..., 'low': ..., 'close': ..., 'zone_high': candle.high, 'zone_low': candle.low}. 
    Returns None if not found.
    """
    # Filter df to only include rows strictly before bos_timestamp
    df_before_bos = df[df.index < bos_timestamp]
    
    for i in range(len(df_before_bos) - 1, -1, -1):
        candle = df_before_bos.iloc[i]
        if candle['is_bullish']:
            return {
                'timestamp': df_before_bos.index[i],
                'open': float(candle['open']),
                'high': float(candle['high']),
                'low': float(candle['low']),
                'close': float(candle['close']),
                'zone_high': float(candle['high']),
                'zone_low': float(candle['low'])
            }
    return None

def price_in_order_block(current_price, order_block):
    """
    Returns True if `current_price` is between `order_block['zone_low']` and `order_block['zone_high']`.
    """
    if order_block is None:
        return False
    return order_block['zone_low'] <= current_price <= order_block['zone_high']
