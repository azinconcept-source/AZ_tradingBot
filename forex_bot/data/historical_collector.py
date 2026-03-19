import MetaTrader5 as mt5
import pandas as pd

TIMEFRAME_MAP = {
    'm1':  mt5.TIMEFRAME_M1,
    'm5':  mt5.TIMEFRAME_M5,
    'm15': mt5.TIMEFRAME_M15,
    'm30': mt5.TIMEFRAME_M30,
    'h1':  mt5.TIMEFRAME_H1,
    'h4':  mt5.TIMEFRAME_H4,
    'd1':  mt5.TIMEFRAME_D1,
    'w1':  mt5.TIMEFRAME_W1,
}

class HistoricalCollector:
    def fetch(self, symbol, timeframe_str, num_candles):
        timeframe = TIMEFRAME_MAP.get(timeframe_str.lower())
        if timeframe is None:
            print(f"Invalid timeframe: {timeframe_str}")
            return None

        # Add symbol to Market Watch if not already present
        if not mt5.symbol_select(symbol, True):
            print(f"Failed to select symbol {symbol}: {mt5.last_error()}")
            return None

        rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, num_candles)
        if rates is None:
            print(f"Failed to fetch historical data: {mt5.last_error()}")
            return None

        df = pd.DataFrame(rates)
        df['time'] = pd.to_datetime(df['time'], unit='s', utc=True)
        df.set_index('time', inplace=True)
        # Rename lower case to make sure it strictly matches requirements
        df.rename(columns={
            'open': 'open',
            'high': 'high',
            'low': 'low',
            'close': 'close',
            'tick_volume': 'tick_volume'
        }, inplace=True)
        
        return df[['open', 'high', 'low', 'close', 'tick_volume']]
