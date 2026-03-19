import pandas as pd
import numpy as np

def compute_rma(series, length):
    return series.ewm(alpha=1/length, adjust=False).mean()

def compute_atr(df, length=14):
    high_low = df['high'] - df['low']
    high_close = (df['high'] - df['close'].shift(1)).abs()
    low_close = (df['low'] - df['close'].shift(1)).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return compute_rma(tr, length)

def compute_rsi(series, length=14):
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)
    
    avg_gain = compute_rma(gain, length)
    avg_loss = compute_rma(loss, length)
    
    rs = avg_gain / avg_loss
    rsi = np.where(avg_loss == 0, 100, 100 - (100 / (1 + rs)))
    return pd.Series(rsi, index=series.index)

def compute_features(df):
    df['atr'] = compute_atr(df, length=14)
    df['rsi'] = compute_rsi(df['close'], length=14)
    
    df['swing_high'] = df['high'] == df['high'].rolling(window=5, center=True).max()
    df['swing_low'] = df['low'] == df['low'].rolling(window=5, center=True).min()
    
    df['body'] = abs(df['close'] - df['open'])
    df['upper_wick'] = df['high'] - df[['open', 'close']].max(axis=1)
    df['lower_wick'] = df[['open', 'close']].min(axis=1) - df['low']
    
    df['is_bullish'] = df['close'] > df['open']
    
    df['wick_body_ratio'] = (df['upper_wick'] / df['body']).replace([np.inf, -np.inf], 0).fillna(0)
    
    return df
