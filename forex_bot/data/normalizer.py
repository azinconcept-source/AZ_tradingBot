import pandas as pd

def normalize_ohlcv(df):
    df = df[~df.index.duplicated(keep='first')]
    df = df.sort_index(ascending=True)
    
    if df.index.tz is None:
        df.index = df.index.tz_localize('UTC')
    elif str(df.index.tz) != 'UTC':
        df.index = df.index.tz_convert('UTC')
        
    price_cols = ['open', 'high', 'low', 'close']
    if all(col in df.columns for col in price_cols):
        df[price_cols] = df[price_cols].ffill()
    
    if 'tick_volume' in df.columns:
        df['tick_volume'] = df['tick_volume'].fillna(0)
        
    return df
