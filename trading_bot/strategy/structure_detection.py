import pandas as pd

def detect_resistance(df):
    """
    Finds the most recent row where `swing_high` is True.
    Returns a dict with 'price' (the high value) and 'index' (the timestamp).
    Returns None if no swing high found.
    """
    for i in range(len(df) - 1, -1, -1):
        if df['swing_high'].iloc[i]:
            return {
                'price': float(df['high'].iloc[i]),
                'index': df.index[i]
            }
    return None

def detect_rejection(df):
    """
    Looks at the last 3 closed candles (exclude the final forming candle).
    Returns True if any of them have `wick_body_ratio` greater than 2.0 AND `is_bullish` is False.
    This signals bearish rejection from a level.
    """
    if len(df) < 4:
        return False
        
    recent_closed = df.iloc[-4:-1]
    for _, candle in recent_closed.iterrows():
        if candle['wick_body_ratio'] > 2.0 and not candle['is_bullish']:
            return True
    return False

def detect_bos(df):
    """
    Finds the most recent `swing_low` True row. 
    Returns True if the latest close in the DataFrame is below that swing low price.
    Also returns the broken swing low price.
    Returns a dict: `{'bos': True/False, 'broken_level': float_or_None}`.
    """
    for i in range(len(df) - 1, -1, -1):
        if df['swing_low'].iloc[i]:
            swing_low_price = float(df['low'].iloc[i])
            latest_close = float(df['close'].iloc[-1])
            return {
                'bos': latest_close < swing_low_price,
                'broken_level': swing_low_price
            }
            
    return {'bos': False, 'broken_level': None}

def detect_liquidity_sweep(df, resistance_price, threshold_pips=5):
    """
    Looks at the last 5 candles. 
    Returns True if any candle's high exceeded `resistance_price` by fewer than `threshold_pips` 
    (converting pips to price: for EURUSD 1 pip = 0.0001) but the candle closed back below `resistance_price`.
    This is the false breakout stop hunt.
    """
    if len(df) < 5:
        return False
        
    recent_candles = df.iloc[-5:]
    threshold_price = threshold_pips * 0.0001
    
    for _, candle in recent_candles.iterrows():
        if candle['high'] > resistance_price and (candle['high'] - resistance_price) <= threshold_price:
            if candle['close'] < resistance_price:
                return True
                
    return False
