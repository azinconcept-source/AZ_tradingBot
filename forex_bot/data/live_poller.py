import schedule
import time
import MetaTrader5 as mt5
import pandas as pd
from data.historical_collector import TIMEFRAME_MAP

class LivePoller:
    def __init__(self):
        self.last_seen_timestamps = {}

    def check_new_candle(self, symbol, timeframe_str, callback):
        timeframe = TIMEFRAME_MAP.get(timeframe_str.lower())
        if timeframe is None:
            return
            
        rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, 2)
        if rates is None or len(rates) < 2:
            return
            
        df = pd.DataFrame(rates)
        last_closed = df.iloc[-2].copy()
        latest_timestamp = last_closed['time']
        
        key = (symbol, timeframe_str)
        if key not in self.last_seen_timestamps or latest_timestamp > self.last_seen_timestamps[key]:
            self.last_seen_timestamps[key] = latest_timestamp
            
            # Convert timestamp to proper localized pandas datetime
            last_closed['time'] = pd.to_datetime(last_closed['time'], unit='s', utc=True)
            callback(last_closed)

    def start(self, symbol, timeframe_str, callback, interval_seconds=60):
        schedule.every(interval_seconds).seconds.do(
            self.check_new_candle, symbol=symbol, timeframe_str=timeframe_str, callback=callback
        )
        while True:
            schedule.run_pending()
            time.sleep(1)
