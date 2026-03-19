import MetaTrader5 as mt5
import time
from dataclasses import dataclass
from monitoring.logger import logger

# ── Defensive constant fallbacks ──────────────────────────────────────────────
# Some MetaTrader5 package versions omit these at module level.
# Values match the MQL5 specification exactly.
if not hasattr(mt5, 'SYMBOL_FILLING_FOK'):
    mt5.SYMBOL_FILLING_FOK = 1
if not hasattr(mt5, 'SYMBOL_FILLING_IOC'):
    mt5.SYMBOL_FILLING_IOC = 2
if not hasattr(mt5, 'SYMBOL_FILLING_RETURN'):
    mt5.SYMBOL_FILLING_RETURN = 4

# Trade retcode constants — also occasionally missing
if not hasattr(mt5, 'TRADE_RETCODE_DONE'):
    mt5.TRADE_RETCODE_DONE = 10009
if not hasattr(mt5, 'TRADE_RETCODE_REQUOTE'):
    mt5.TRADE_RETCODE_REQUOTE = 10004
if not hasattr(mt5, 'TRADE_RETCODE_TRADE_DISABLED'):
    mt5.TRADE_RETCODE_TRADE_DISABLED = 10018
if not hasattr(mt5, 'TRADE_RETCODE_MARKET_CLOSED'):
    mt5.TRADE_RETCODE_MARKET_CLOSED = 10018
if not hasattr(mt5, 'TRADE_RETCODE_NO_MONEY'):
    mt5.TRADE_RETCODE_NO_MONEY = 10019
if not hasattr(mt5, 'TRADE_RETCODE_INVALID_FILL'):
    mt5.TRADE_RETCODE_INVALID_FILL = 10030


MAX_SPREAD_PIPS = {
    'EURUSD': 3.0,   'EURUSDm': 3.0,
    'GBPUSD': 4.0,   'GBPUSDm': 4.0,
    'USDJPY': 3.0,   'USDJPYm': 3.0,
    'AUDUSD': 3.5,   'AUDUSDm': 3.5,
    'NZDUSD': 4.0,   'NZDUSDm': 4.0,
    'USDCAD': 4.0,   'USDCADm': 4.0,
    'USDCHF': 4.0,   'USDCHFm': 4.0,
    'GBPJPY': 6.0,   'GBPJPYm': 6.0,
    'EURJPY': 4.0,   'EURJPYm': 4.0,
    'XAUUSD': 40.0,  'XAUUSDm': 40.0,   # Gold spread in points
    'XAGUSD': 100.0, 'XAGUSDm': 100.0,
}

PIP_DIGITS = {
    'EURUSD': 4, 'EURUSDm': 4,
    'GBPUSD': 4, 'GBPUSDm': 4,
    'USDJPY': 2, 'USDJPYm': 2,
    'AUDUSD': 4, 'AUDUSDm': 4,
    'NZDUSD': 4, 'NZDUSDm': 4,
    'USDCAD': 4, 'USDCADm': 4,
    'USDCHF': 4, 'USDCHFm': 4,
    'GBPJPY': 2, 'GBPJPYm': 2,
    'EURJPY': 2, 'EURJPYm': 2,
    'XAUUSD': 1, 'XAUUSDm': 1,
}

SLIPPAGE_POINTS = 30
MAX_RETRIES     = 3
RETRY_DELAY_S   = 2.0


@dataclass
class OrderResult:
    success:     bool
    ticket:      int   = 0
    fill_price:  float = 0.0
    volume:      float = 0.0
    symbol:      str   = ''
    retcode:     int   = 0
    error:       str   = ''
    attempts:    int   = 1


def _detect_filling_mode(symbol: str) -> int:
    """
    Returns the correct ORDER_FILLING constant for this broker/symbol.
    Queries the symbol's supported filling modes and maps to the
    corresponding order filling constant.
    """
    # ORDER_FILLING constants — what goes in the order request
    FOK    = getattr(mt5, 'ORDER_FILLING_FOK',    0)
    IOC    = getattr(mt5, 'ORDER_FILLING_IOC',    1)
    RETURN = getattr(mt5, 'ORDER_FILLING_RETURN', 2)

    # SYMBOL_FILLING capability flags — what the symbol supports
    # These are bitmask flags
    SYM_FOK    = getattr(mt5, 'SYMBOL_FILLING_FOK',    1)
    SYM_IOC    = getattr(mt5, 'SYMBOL_FILLING_IOC',    2)

    info = mt5.symbol_info(symbol)
    if info is None:
        return IOC   # safe default

    filling_mode = info.filling_mode

    # Check symbol capabilities and map to order constants
    if filling_mode & SYM_FOK:
        return FOK
    if filling_mode & SYM_IOC:
        return IOC
    return RETURN


def _preflight(symbol: str) -> tuple[bool, str]:
    """
    Validates conditions are safe to place an order.
    Returns (ok, reason).
    """
    # Symbol must be visible and tradeable
    info = mt5.symbol_info(symbol)
    if info is None:
        return False, f'{symbol} not found in MT5'
    if not info.visible:
        mt5.symbol_select(symbol, True)
    if info.trade_mode != mt5.SYMBOL_TRADE_MODE_FULL:
        return False, f'{symbol} not in full trade mode'

    # Spread check — blocks during news spikes
    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        return False, f'No tick data for {symbol}'

    point   = info.point
    spread  = (tick.ask - tick.bid) / point
    max_sp  = MAX_SPREAD_PIPS.get(symbol, 5.0) * 10  # convert to points
    if spread > max_sp:
        return False, (f'Spread too wide: {spread:.0f} points '
                       f'(max {max_sp:.0f})')

    return True, 'ok'


def place_short_order(
    symbol:    str,
    lot_size:  float,
    sl_price:  float,
    tp_price:  float,
    comment:   str = 'forex_bot',
    magic:     int = 20250101,
) -> OrderResult:
    """
    Places a market SELL (short) order with retry logic.
    Automatically detects correct filling mode for your broker.
    """
    # Pre-flight
    ok, reason = _preflight(symbol)
    if not ok:
        logger.warning(f'Pre-flight failed for {symbol}: {reason}')
        return OrderResult(False, error=reason)

    filling = _detect_filling_mode(symbol)
    result  = None

    for attempt in range(1, MAX_RETRIES + 1):
        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            return OrderResult(False, error='Tick unavailable at order time')

        price = tick.bid  # sell at bid

        request = {
            'action':       mt5.TRADE_ACTION_DEAL,
            'symbol':       symbol,
            'volume':       float(lot_size),
            'type':         mt5.ORDER_TYPE_SELL,
            'price':        price,
            'sl':           float(sl_price),
            'tp':           float(tp_price),
            'deviation':    SLIPPAGE_POINTS,
            'magic':        magic,
            'comment':      comment,
            'type_time':    mt5.ORDER_TIME_GTC,
            'type_filling': filling,
        }

        result = mt5.order_send(request)

        if result is None:
            err = str(mt5.last_error())
            logger.error(f'{symbol} order attempt {attempt} failed: {err}')
            time.sleep(RETRY_DELAY_S)
            continue

        if result.retcode == mt5.TRADE_RETCODE_DONE:
            logger.info(
                f'ORDER FILLED: {symbol} SELL | '
                f'Ticket: {result.order} | '
                f'Price: {result.price} | '
                f'Vol: {result.volume} | '
                f'Attempt: {attempt}'
            )
            return OrderResult(
                success    = True,
                ticket     = result.order,
                fill_price = result.price,
                volume     = result.volume,
                symbol     = symbol,
                retcode    = result.retcode,
                attempts   = attempt,
            )

        # Handle specific retcodes
        if result.retcode == mt5.TRADE_RETCODE_REQUOTE:
            logger.warning(f'{symbol} requote on attempt {attempt} — retrying')
            time.sleep(RETRY_DELAY_S)
            continue

        if result.retcode in (
            mt5.TRADE_RETCODE_TRADE_DISABLED,
            mt5.TRADE_RETCODE_MARKET_CLOSED,
            mt5.TRADE_RETCODE_NO_MONEY,
        ):
            # Non-recoverable — don't retry
            break

        logger.warning(
            f'{symbol} order attempt {attempt} retcode {result.retcode}: '
            f'{result.comment}'
        )
        time.sleep(RETRY_DELAY_S)

    retcode = result.retcode if result else -1
    comment = result.comment if result else 'No response from MT5'
    return OrderResult(False, retcode=retcode, error=comment,
                       attempts=MAX_RETRIES)


def place_long_order(
    symbol:    str,
    lot_size:  float,
    sl_price:  float,
    tp_price:  float,
    comment:   str = 'forex_bot',
    magic:     int = 20250101,
) -> OrderResult:
    """
    Places a market BUY (long) order with retry logic.
    Mirror of place_short_order() — SL is BELOW entry, TP is ABOVE entry.
    """
    ok, reason = _preflight(symbol)
    if not ok:
        logger.warning(f'Pre-flight failed for {symbol}: {reason}')
        return OrderResult(False, error=reason)

    filling = _detect_filling_mode(symbol)
    result  = None

    for attempt in range(1, MAX_RETRIES + 1):
        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            return OrderResult(False, error='Tick unavailable at order time')

        price = tick.ask  # buy at ask

        request = {
            'action':       mt5.TRADE_ACTION_DEAL,
            'symbol':       symbol,
            'volume':       float(lot_size),
            'type':         mt5.ORDER_TYPE_BUY,
            'price':        price,
            'sl':           float(sl_price),
            'tp':           float(tp_price),
            'deviation':    SLIPPAGE_POINTS,
            'magic':        magic,
            'comment':      comment,
            'type_time':    mt5.ORDER_TIME_GTC,
            'type_filling': filling,
        }

        result = mt5.order_send(request)

        if result is None:
            err = str(mt5.last_error())
            logger.error(f'{symbol} BUY attempt {attempt} failed: {err}')
            time.sleep(RETRY_DELAY_S)
            continue

        if result.retcode == mt5.TRADE_RETCODE_DONE:
            logger.info(
                f'ORDER FILLED: {symbol} BUY | '
                f'Ticket: {result.order} | '
                f'Price: {result.price} | '
                f'Vol: {result.volume} | '
                f'Attempt: {attempt}'
            )
            return OrderResult(
                success    = True,
                ticket     = result.order,
                fill_price = result.price,
                volume     = result.volume,
                symbol     = symbol,
                retcode    = result.retcode,
                attempts   = attempt,
            )

        if result.retcode == mt5.TRADE_RETCODE_REQUOTE:
            logger.warning(f'{symbol} BUY requote on attempt {attempt} — retrying')
            time.sleep(RETRY_DELAY_S)
            continue

        if result.retcode in (
            mt5.TRADE_RETCODE_TRADE_DISABLED,
            mt5.TRADE_RETCODE_MARKET_CLOSED,
            mt5.TRADE_RETCODE_NO_MONEY,
        ):
            break

        logger.warning(
            f'{symbol} BUY attempt {attempt} retcode {result.retcode}: '
            f'{result.comment}'
        )
        time.sleep(RETRY_DELAY_S)

    retcode = result.retcode if result else -1
    comment = result.comment if result else 'No response from MT5'
    return OrderResult(False, retcode=retcode, error=comment,
                       attempts=MAX_RETRIES)


def partial_close(
    ticket: int,
    symbol: str,
    volume: float,
    magic:  int = 20250101,
) -> bool:
    """
    Partially closes `volume` lots of an open position by ticket.
    Used by trade_manager for Partial TP (Prompt 5).
    The position must still have sufficient remaining volume.
    """
    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        logger.error(f'partial_close: no tick for {symbol}')
        return False

    positions = mt5.positions_get(ticket=ticket)
    if not positions:
        logger.warning(f'partial_close: position {ticket} not found')
        return False

    pos        = positions[0]
    filling    = _detect_filling_mode(symbol)
    is_sell    = pos.type == mt5.POSITION_TYPE_SELL
    close_type = mt5.ORDER_TYPE_BUY if is_sell else mt5.ORDER_TYPE_SELL
    price      = tick.ask if is_sell else tick.bid

    # Clamp to available volume
    close_vol = min(round(volume, 2), round(pos.volume, 2))
    if close_vol <= 0:
        logger.warning(f'partial_close: zero volume requested for {ticket}')
        return False

    request = {
        'action':       mt5.TRADE_ACTION_DEAL,
        'symbol':       symbol,
        'volume':       close_vol,
        'type':         close_type,
        'position':     ticket,
        'price':        price,
        'deviation':    SLIPPAGE_POINTS,
        'magic':        magic,
        'comment':      'partial_tp',
        'type_time':    mt5.ORDER_TIME_GTC,
        'type_filling': filling,
    }

    result = mt5.order_send(request)
    if result and result.retcode == mt5.TRADE_RETCODE_DONE:
        logger.info(
            f'Partial close: ticket {ticket} {symbol} '
            f'{close_vol} lots at {result.price}'
        )
        return True

    err = result.comment if result else str(mt5.last_error())
    logger.error(f'Partial close failed on {ticket}: {err}')
    return False


def close_position(ticket: int, symbol: str,
                   volume: float, magic: int = 20250101) -> bool:
    """
    Closes a specific open position by ticket number.
    Used by kill switch and manual close-all.
    """
    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        return False

    positions = mt5.positions_get(ticket=ticket)
    if not positions:
        logger.warning(f'Position {ticket} not found for close')
        return False

    pos      = positions[0]
    filling  = _detect_filling_mode(symbol)
    is_sell  = pos.type == mt5.POSITION_TYPE_SELL
    close_type = mt5.ORDER_TYPE_BUY if is_sell else mt5.ORDER_TYPE_SELL
    price    = tick.ask if is_sell else tick.bid

    request = {
        'action':       mt5.TRADE_ACTION_DEAL,
        'symbol':       symbol,
        'volume':       volume,
        'type':         close_type,
        'position':     ticket,
        'price':        price,
        'deviation':    SLIPPAGE_POINTS,
        'magic':        magic,
        'type_time':    mt5.ORDER_TIME_GTC,
        'type_filling': filling,
    }

    result = mt5.order_send(request)
    if result and result.retcode == mt5.TRADE_RETCODE_DONE:
        logger.info(f'Position {ticket} {symbol} closed at {result.price}')
        return True

    err = result.comment if result else str(mt5.last_error())
    logger.error(f'Failed to close {ticket}: {err}')
    return False


def modify_sl_tp(ticket: int, symbol: str,
                  new_sl: float, new_tp: float = 0.0) -> bool:
    """
    Modifies stop loss and/or take profit on an open position.
    Used by trade manager for break-even and trailing stop logic.
    """
    request = {
        'action':   mt5.TRADE_ACTION_SLTP,
        'symbol':   symbol,
        'position': ticket,
        'sl':       float(new_sl),
        'tp':       float(new_tp) if new_tp else 0.0,
    }
    result = mt5.order_send(request)
    if result and result.retcode == mt5.TRADE_RETCODE_DONE:
        return True
    err = result.comment if result else str(mt5.last_error())
    logger.error(f'SL/TP modify failed on {ticket}: {err}')
    return False


def close_all_bot_positions(magic: int = 20250101) -> int:
    """
    Emergency function — closes every position opened by this bot.
    Called by kill switch and admin.py.
    Returns number of positions closed.
    """
    positions = mt5.positions_get() or []
    our_pos   = [p for p in positions if p.magic == magic]
    closed    = 0

    for pos in our_pos:
        ok = close_position(pos.ticket, pos.symbol,
                             pos.volume, magic)
        if ok:
            closed += 1
        time.sleep(0.2)   # small delay between closes

    logger.info(f'Close-all complete: {closed}/{len(our_pos)} positions closed')
    return closed
