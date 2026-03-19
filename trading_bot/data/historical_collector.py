import ccxt
import pandas as pd
from typing import Optional, List

class HistoricalCollector:
    def __init__(self, exchange_id: str = 'binance'):
        self.exchange = getattr(ccxt, exchange_id)({
            'enableRateLimit': True,
        })
        
    def fetch_ohlcv(self, symbol: str, timeframe: str = '1h', limit: int = 1000) -> pd.DataFrame:
        """
        Fetch historical OHLCV data for a specific symbol.
        """
        try:
            ohlcv = self.exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
            df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
            df.set_index('timestamp', inplace=True)
            return df
        except Exception as e:
            print(f"Error fetching data for {symbol}: {e}")
            return pd.DataFrame()
