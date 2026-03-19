import sys
import os
from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, DateTime, UniqueConstraint, Text
from sqlalchemy.orm import declarative_base, sessionmaker
import pandas as pd
from datetime import datetime, timezone

# Allow importing config when running from other directories
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import config

Base = declarative_base()


# ── ORM models ────────────────────────────────────────────────────────────────

class Candle(Base):
    __tablename__ = 'candles'
    id         = Column(Integer, primary_key=True)
    symbol     = Column(String, nullable=False)
    timeframe  = Column(String, nullable=False)
    timestamp  = Column(DateTime, nullable=False)
    open       = Column(Float)
    high       = Column(Float)
    low        = Column(Float)
    close      = Column(Float)
    tick_volume = Column(Float)
    atr         = Column(Float, nullable=True)
    is_bullish  = Column(Boolean, nullable=True)
    __table_args__ = (UniqueConstraint('symbol', 'timeframe', 'timestamp', name='_symbol_tf_ts_uc'),)


class Trade(Base):
    __tablename__ = 'trades'
    id              = Column(Integer, primary_key=True)
    symbol          = Column(String, nullable=False)
    direction       = Column(String)              # 'LONG' | 'SHORT'
    entry_time      = Column(String)              # ISO-8601 UTC
    entry_price     = Column(Float)
    sl_price        = Column(Float)
    tp_price        = Column(Float)
    lot_size        = Column(Float)
    signal_strength = Column(Integer)
    ticket          = Column(Integer, unique=True) # MT5 order ticket
    status          = Column(String, default='open')  # open|win|loss|be
    exit_price      = Column(Float, nullable=True)
    exit_time       = Column(String, nullable=True)
    pnl_pips        = Column(Float, nullable=True)
    pnl_usd         = Column(Float, nullable=True)
    # Prompt 13: lifecycle tracking
    signal_id             = Column(Integer, nullable=True)     # FK to signals.id
    session               = Column(String, nullable=True)      # session tag
    setup_type            = Column(String, nullable=True)      # copied from signal
    partial_close_time    = Column(String, nullable=True)      # ISO-8601 UTC
    partial_close_price   = Column(Float,  nullable=True)
    partial_close_volume  = Column(Float,  nullable=True)


class Signal(Base):
    __tablename__ = 'signals'
    id            = Column(Integer, primary_key=True)
    symbol        = Column(String, nullable=False)
    direction     = Column(String)
    signal_time   = Column(String)                # ISO-8601 UTC
    strength      = Column(Integer)
    setup_type    = Column(String, nullable=True)  # e.g. 'BOS+OB+REJ'
    ob_zone_high  = Column(Float, nullable=True)
    ob_zone_low   = Column(Float, nullable=True)
    session       = Column(String, nullable=True)  # Asian|London|New York (Prompt 10)


# ── Engine & schema creation ──────────────────────────────────────────────────

engine  = create_engine(f"sqlite:///{config.DB_PATH}", connect_args={"check_same_thread": False})
Session = sessionmaker(bind=engine)
Base.metadata.create_all(engine)   # creates tables if they don't exist


# ── Candle helpers ────────────────────────────────────────────────────────────

def save_candles(df, symbol, timeframe):
    session = Session()
    for index, row in df.iterrows():
        ts = index.to_pydatetime()
        exists = session.query(Candle).filter_by(symbol=symbol, timeframe=timeframe, timestamp=ts).first()
        if not exists:
            session.add(Candle(
                symbol=symbol, timeframe=timeframe, timestamp=ts,
                open=row.get('open'), high=row.get('high'),
                low=row.get('low'),  close=row.get('close'),
                tick_volume=row.get('tick_volume'),
                atr=row.get('atr') if pd.notna(row.get('atr')) else None,
                is_bullish=bool(row.get('is_bullish')) if pd.notna(row.get('is_bullish')) else None,
            ))
    session.commit()
    session.close()


def load_candles(symbol, timeframe, limit=500):
    session = Session()
    rows = (session.query(Candle)
            .filter_by(symbol=symbol, timeframe=timeframe)
            .order_by(Candle.timestamp.desc())
            .limit(limit).all())
    session.close()
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame([{
        'timestamp': r.timestamp, 'open': r.open, 'high': r.high,
        'low': r.low, 'close': r.close, 'tick_volume': r.tick_volume,
        'atr': r.atr, 'is_bullish': r.is_bullish,
    } for r in rows])
    df.set_index('timestamp', inplace=True)
    return df.sort_index(ascending=True)


# ── Trade helpers ─────────────────────────────────────────────────────────────

def save_trade(t: dict) -> None:
    """
    Insert a new trade row. Keys match the Trade model fields.
    Silently skips if ticket already exists (duplicate guard).
    """
    session = Session()
    try:
        if t.get('ticket') and session.query(Trade).filter_by(ticket=t['ticket']).first():
            session.close()
            return
        session.add(Trade(
            symbol          = t.get('symbol'),
            direction       = t.get('direction'),
            entry_time      = t.get('entry_time'),
            entry_price     = t.get('entry_price'),
            sl_price        = t.get('sl_price'),
            tp_price        = t.get('tp_price'),
            lot_size        = t.get('lot_size'),
            signal_strength = t.get('signal_strength'),
            ticket          = t.get('ticket'),
            status          = t.get('status', 'open'),
            exit_price      = t.get('exit_price'),
            exit_time       = t.get('exit_time'),
            pnl_pips        = t.get('pnl_pips'),
            pnl_usd         = t.get('pnl_usd'),
            signal_id       = t.get('signal_id'),
            session         = t.get('session'),
            setup_type      = t.get('setup_type'),
        ))
        session.commit()
    except Exception as e:
        session.rollback()
        raise
    finally:
        session.close()


def load_trades(limit: int = 50) -> list:
    """Returns list of dicts, newest first."""
    session = Session()
    rows = (session.query(Trade)
            .order_by(Trade.id.desc())
            .limit(limit).all())
    session.close()
    return [
        {
            'id': r.id, 'symbol': r.symbol, 'direction': r.direction,
            'entry_time': r.entry_time, 'entry_price': r.entry_price,
            'sl_price': r.sl_price, 'tp_price': r.tp_price,
            'lot_size': r.lot_size, 'signal_strength': r.signal_strength,
            'ticket': r.ticket, 'status': r.status,
            'exit_price': r.exit_price, 'pnl_pips': r.pnl_pips,
            'pnl_usd': r.pnl_usd,
        }
        for r in rows
    ]


def update_trade_exit(ticket: int, exit_price: float, pnl_pips: float,
                      pnl_usd: float, status: str) -> None:
    """Update an existing trade row when it closes."""
    session = Session()
    try:
        trade = session.query(Trade).filter_by(ticket=ticket).first()
        if trade:
            trade.exit_price = exit_price
            trade.pnl_pips   = pnl_pips
            trade.pnl_usd    = pnl_usd
            trade.status     = status
            trade.exit_time  = datetime.now(timezone.utc).isoformat()
            session.commit()
    except Exception:
        session.rollback()
    finally:
        session.close()


# ── Signal helpers ────────────────────────────────────────────────────────────

def save_signal(s: dict) -> None:
    session = Session()
    try:
        session.add(Signal(
            symbol       = s.get('symbol'),
            direction    = s.get('direction'),
            signal_time  = s.get('signal_time', datetime.now(timezone.utc).isoformat()),
            strength     = s.get('strength'),
            setup_type   = s.get('setup_type'),
            ob_zone_high = s.get('ob_zone_high'),
            ob_zone_low  = s.get('ob_zone_low'),
            session      = s.get('session'),     # Prompt 10
        ))
        session.commit()
    except Exception:
        session.rollback()
    finally:
        session.close()


def load_signals(limit: int = 30) -> list:
    """Returns list of dicts, newest first."""
    session = Session()
    rows = (session.query(Signal)
            .order_by(Signal.id.desc())
            .limit(limit).all())
    session.close()
    return [
        {
            'symbol': r.symbol, 'direction': r.direction,
            'signal_time': r.signal_time, 'strength': r.strength,
            'setup_type': r.setup_type,
            'ob_zone_high': r.ob_zone_high, 'ob_zone_low': r.ob_zone_low,
        }
        for r in rows
    ]
