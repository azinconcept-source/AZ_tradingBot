from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, UniqueConstraint
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.dialects.sqlite import insert
import pandas as pd

from config import config

Base = declarative_base()

class Candle(Base):
    __tablename__ = 'candles'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String, nullable=False)
    timeframe = Column(String, nullable=False)
    timestamp = Column(DateTime, nullable=False)
    open = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    low = Column(Float, nullable=False)
    close = Column(Float, nullable=False)
    volume = Column(Float, nullable=False)
    
    __table_args__ = (
        UniqueConstraint('symbol', 'timeframe', 'timestamp', name='uix_symbol_timeframe_timestamp'),
    )

engine = create_engine(f"sqlite:///{config.DB_PATH}")
Base.metadata.create_all(engine)
SessionLocal = sessionmaker(bind=engine)

def save_candles(df: pd.DataFrame, symbol: str, timeframe: str):
    if df.empty:
        return
        
    records = df.copy()
    records['symbol'] = symbol
    records['timeframe'] = timeframe
    
    if pd.api.types.is_datetime64_any_dtype(records['timestamp']):
        # SQLite doesn't store timezone info well, strip it for storage
        records['timestamp'] = records['timestamp'].dt.tz_localize(None)
        
    data = records[['symbol', 'timeframe', 'timestamp', 'open', 'high', 'low', 'close', 'volume']].to_dict(orient='records')
    
    with SessionLocal() as session:
        stmt = insert(Candle).values(data)
        
        # UPSERT logic for SQLite
        stmt = stmt.on_conflict_do_update(
            index_elements=['symbol', 'timeframe', 'timestamp'],
            set_={
                'open': stmt.excluded.open,
                'high': stmt.excluded.high,
                'low': stmt.excluded.low,
                'close': stmt.excluded.close,
                'volume': stmt.excluded.volume,
            }
        )
        session.execute(stmt)
        session.commit()

def load_candles(symbol: str, timeframe: str, limit: int = 500) -> pd.DataFrame:
    with SessionLocal() as session:
        query = session.query(Candle).filter(
            Candle.symbol == symbol,
            Candle.timeframe == timeframe
        ).order_by(Candle.timestamp.desc()).limit(limit)
        
        df = pd.read_sql(query.statement, session.bind)
        
        if not df.empty:
            df = df.sort_values('timestamp').reset_index(drop=True)
            df['timestamp'] = pd.to_datetime(df['timestamp']).dt.tz_localize('UTC')
            
        return df
