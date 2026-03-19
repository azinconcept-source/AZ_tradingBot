import asyncio
import ccxt.pro as ccxt

class LiveStream:
    def __init__(self, exchange_id, symbol, timeframe, callback):
        self.exchange = getattr(ccxt, exchange_id)()
        self.symbol = symbol
        self.timeframe = timeframe
        self.callback = callback
        self.last_candle_timestamp = None

    async def watch(self):
        while True:
            try:
                candles = await self.exchange.watch_ohlcv(self.symbol, self.timeframe)
                if len(candles) > 0:
                    current_candle = candles[-1]
                    timestamp = current_candle[0]

                    if self.last_candle_timestamp is None:
                        self.last_candle_timestamp = timestamp
                    elif timestamp > self.last_candle_timestamp:
                        # New candle started, previous one closed
                        closed_candle = candles[-2] if len(candles) > 1 else current_candle
                        if closed_candle:
                            if asyncio.iscoroutinefunction(self.callback):
                                await self.callback(closed_candle)
                            else:
                                self.callback(closed_candle)
                        self.last_candle_timestamp = timestamp
            except Exception as e:
                print(f"Error watching {self.symbol} on {self.exchange.id}: {e}")
                print("Reconnecting in 5 seconds...")
                await asyncio.sleep(5)
                
    async def stop(self):
        await self.exchange.close()
