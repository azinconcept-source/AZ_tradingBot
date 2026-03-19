import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    EXCHANGE = os.getenv('EXCHANGE', 'binance')
    SYMBOL = os.getenv('SYMBOL', 'BTC/USDT')
    TIMEFRAME = os.getenv('TIMEFRAME', '1h')
    DB_PATH = os.getenv('DB_PATH', 'trading_bot.db')

config = Config()
