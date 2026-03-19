import pandas as pd
import ta

class FeatureEngine:
    def __init__(self):
        pass

    def add_all_features(self, df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df
        try:
            df = ta.add_all_ta_features(
                df, open="open", high="high", low="low", close="close", volume="volume", fillna=True
            )
        except Exception as e:
            print(f"Error calculating ta features: {e}")
        return df

    def add_custom_features(self, df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df
            
        # RSI
        df['rsi_14'] = ta.momentum.RSIIndicator(close=df['close'], window=14).rsi()
        
        # MACD
        macd = ta.trend.MACD(close=df['close'])
        df['macd'] = macd.macd()
        df['macd_signal'] = macd.macd_signal()
        df['macd_diff'] = macd.macd_diff()
        
        # Bollinger Bands
        bb = ta.volatility.BollingerBands(close=df['close'], window=20, window_dev=2)
        df['bb_hband'] = bb.bollinger_hband()
        df['bb_lband'] = bb.bollinger_lband()
        
        return df
