"""
live_bot.py — Main bot entry point. Bidirectional SMC trading (Prompts 1, 5, 11).

Supports LONG and SHORT signal execution from signal_engine.
Routes to place_long_order() or place_short_order() dynamically.
Partial TP and LONG management handled in trade_manager.
"""

import MetaTrader5 as mt5
import time
import schedule
import os
import json
from datetime import datetime, timezone, timedelta

from data.mt5_connector import MT5Connector
from data.historical_collector import HistoricalCollector
from data.normalizer import normalize_ohlcv
from data.feature_engine import compute_features
from database.db import (save_candles, load_candles, load_trades,
                          save_signal, save_trade, update_trade_exit)
from strategy.signal_engine import run_signal_check, format_signal_summary
from strategy.order_block import price_in_order_block
from risk.risk_engine import RiskEngine
from execution.order_manager import (
    place_short_order, place_long_order, close_all_bot_positions
)
from execution.trade_manager import manage_open_trades, check_closed_trades
from monitoring.logger import logger
from monitoring.telegram_alert import (alert_signal, alert_trade_opened,
                                        alert_trade_closed, send_alert)
from config import config

# ── Configuration ─────────────────────────────────────────────────────────────

MAGIC   = 20250101
SYMBOLS = [
    'EURUSDm', 'GBPUSDm', 'USDJPYm', 'AUDUSDm',
    'NZDUSDm', 'USDCADm', 'USDCHFm', 'XAUUSDm',
]

# ── Shared instances ──────────────────────────────────────────────────────────

connector   = MT5Connector()
collector   = HistoricalCollector()
risk_engine = RiskEngine(
    risk_pct                = config.RISK_PCT,
    max_daily_loss_pct      = config.MAX_DAILY_LOSS_PCT,
    max_open_trades         = config.MAX_OPEN_TRADES,
    max_per_correlation_grp = config.MAX_PER_CORR_GROUP,
    kill_switch_dd_pct      = config.KILL_SWITCH_DD_PCT,
    atr_sl_mult             = config.ATR_SL_MULT,
    rr_tp1                  = config.RR_TP1,
    rr_tp2                  = config.RR_TP2,
    magic                   = MAGIC,
)

# ── Candle-close detection (Prompt 11) ───────────────────────────────────────
# Tracks the last seen candle timestamp per symbol to detect new candle closes.
_last_candle_time: dict[str, datetime] = {}


def _has_new_candle(symbol: str, df) -> bool:
    """Returns True when the most recent candle timestamp is new."""
    if df is None or df.empty:
        return False
    latest = df.index[-1]
    prev   = _last_candle_time.get(symbol)
    if prev is None or latest > prev:
        _last_candle_time[symbol] = latest
        return True
    return False


# ── Scan cycle ─────────────────────────────────────────────────────────────────

def scan_cycle():
    """Main loop tick: manage open trades + scan each symbol for new setups."""
    if not connector.is_connected():
        logger.warning('MT5 disconnected — attempting reconnect...')
        if not connector.connect():
            return

    # 0. Check for Pause Override
    overrides = risk_engine._overrides
    if overrides.get('paused', False):
        logger.info('Bot is PAUSED via dashboard — skipping scan cycle')
        return

    # Check for Force Close Signal
    if overrides.get('close_all', False):
        logger.warning('EMERGENCY: Close All signal detected!')
        n = close_all_bot_positions(magic=MAGIC)
        send_alert(f'🚨 Dashboard Emergency: Closed {n} bot positions.')
        # Clear the flag
        overrides['close_all'] = False
        with open(risk_engine.OVERRIDES_FILE, 'w') as f:
            json.dump(overrides, f, indent=2)

    # Check for Reset Kill Signal
    if overrides.get('reset_kill', False):
        risk_engine.reset_kill_switch()
        # Clear the flag
        overrides['reset_kill'] = False
        with open(risk_engine.OVERRIDES_FILE, 'w') as f:
            json.dump(overrides, f, indent=2)

    # Check for Force Scan (handled by the schedule, but we can log it)
    last_force = overrides.get('last_force_scan')
    if last_force:
        logger.info(f'FORCE SCAN triggered from dashboard (Request time: {last_force})')
        # We don't necessarily need to clear it, just acknowledge it. 
        # But to prevent re-triggering we could clear it or track last processed.
        overrides['last_force_scan'] = None
        with open(risk_engine.OVERRIDES_FILE, 'w') as f:
            json.dump(overrides, f, indent=2)

    now = datetime.now(timezone.utc)
    logger.info(f'Scan start — {now.strftime("%H:%M UTC")} — {len(SYMBOLS)} pairs')

    # 1. Manage existing positions
    actions = manage_open_trades(
        magic          = MAGIC,
        trail_atr_mult = 1.0,
        be_trigger_rr  = 1.0,
        partial_tp_rr  = 1.5,
    )
    for a in actions:
        logger.info(f'  Managed: {a}')

    # 2. Check for closed trades
    closed = check_closed_trades(magic=MAGIC, lookback_hours=2)
    for trade in closed:
        logger.info(
            f'Trade closed: {trade["symbol"]} '
            f'{trade["status"].upper()} '
            f'{trade["pnl_pips"]:.1f} pips / '
            f'${trade["pnl_usd"]:.2f}'
        )
        alert_trade_closed(trade['symbol'], trade['pnl_usd'], trade['pnl_pips'])
        update_trade_exit(
            ticket     = trade['ticket'],
            exit_price = trade['close_price'],
            pnl_pips   = trade['pnl_pips'],
            pnl_usd    = trade['pnl_usd'],
            status     = trade['status'],
        )

    # 3. Scan each symbol for new signals (Prompt 11: only on new candle)
    scanner_results = []
    for symbol in SYMBOLS:
        try:
            res = _scan_symbol(symbol)
            if res:
                scanner_results.append(res)
        except Exception as e:
            logger.error(f'Unhandled error scanning {symbol}: {e}', exc_info=True)

    # 4. Save scanner state for dashboard
    if scanner_results:
        state_path = os.path.join('data', 'scanner_state.json')
        os.makedirs('data', exist_ok=True)
        try:
            with open(state_path, 'w') as f:
                json.dump({
                    'last_update': datetime.now(timezone.utc).isoformat(),
                    'pairs': scanner_results
                }, f, indent=2)
        except Exception as e:
            logger.error(f'Failed to save scanner state: {e}')

    logger.info('Scan complete.')


def _scan_symbol(symbol: str) -> dict:
    """Fetch data, run signal pipeline, route to correct order function."""
    raw = collector.fetch(symbol, config.TIMEFRAME, config.CANDLES_HISTORY)
    if raw is None or raw.empty:
        logger.warning(f'{symbol}: data fetch returned empty')
        return {'sym': symbol, 'price': '0.0', 'signal': 'none', 'sig': 'Data error', 'mtf': '?', 'news': '?'}

    df = compute_features(normalize_ohlcv(raw))
    save_candles(df, symbol, config.TIMEFRAME)

    # For the dashboard, we want the current price even if it's not a new candle
    tick = mt5.symbol_info_tick(symbol)
    price_str = f"{tick.bid:.5f}" if tick else "0.0"

    # Fetch MTF and News status for enriched dashboard view
    from strategy.mtf_filter import get_htf_trend
    from strategy.news_filter import is_news_blocked
    
    mtf_trend = get_htf_trend(symbol, config.MTF_TIMEFRAME)
    news_blocked = is_news_blocked(symbol)
    
    scan_meta = {
        'sym': symbol, 
        'price': price_str, 
        'mtf': mtf_trend, 
        'news': 'BLOCKED' if news_blocked else 'CLEAR'
    }

    # Prompt 11: only evaluate signals on new candle close
    if not _has_new_candle(symbol, df):
        return {**scan_meta, 'signal': 'none', 'sig': 'Waiting for candle close'}

    signal = run_signal_check(
        df,
        symbol          = symbol,
        enforce_session = True,
        min_wick_ratio  = config.MIN_WICK_RATIO,
        min_strength    = config.MIN_SIGNAL_STRENGTH,
    )

    if signal is None:
        return {**scan_meta, 'signal': 'none', 'sig': 'No setup'}

    logger.info(format_signal_summary(signal))
    alert_signal(signal)

    # Determine entry price side (ask for LONG, bid for SHORT)
    if tick is None:
        return {'sym': symbol, 'price': '0.0', 'signal': 'error', 'sig': 'Tick error'}

    direction     = signal['direction']
    current_price = tick.ask if direction == 'LONG' else tick.bid

    ob = {
        'zone_high': signal['ob_zone_high'],
        'zone_low':  signal['ob_zone_low'],
    }

    status = 'watching'
    detail = f"{direction} signal · {signal['strength']}/5 · {signal['setup_type']}"

    if not price_in_order_block(current_price, ob):
        logger.info(
            f'{symbol} {direction}: waiting for retrace to '
            f'{ob["zone_low"]:.5f}–{ob["zone_high"]:.5f}'
        )
        return {**scan_meta, 'signal': 'watching', 'sig': detail}

    # Risk engine approval
    atr      = float(df['atr'].iloc[-2]) if 'atr' in df.columns else 0.0
    approval = risk_engine.approve_trade(
        symbol        = symbol,
        atr           = atr,
        current_price = current_price,
        direction     = direction,
    )

    if not approval.approved:
        logger.info(f'{symbol}: risk engine blocked — {approval.reason}')
        return {**scan_meta, 'signal': 'blocked', 'sig': f"{detail} (Risk check: {approval.reason})"}

    # Place the order
    order_fn = place_long_order if direction == 'LONG' else place_short_order
    order    = order_fn(
        symbol   = symbol,
        lot_size = approval.lot_size,
        sl_price = approval.sl_price,
        tp_price = approval.tp2_price,
        comment  = f'bot_{direction[0].lower()}{signal["strength"]}',
        magic    = MAGIC,
    )

    if order.success:
        logger.info(
            f'ORDER PLACED: {symbol} {direction} | '
            f'Ticket: {order.ticket} | '
            f'Fill: {order.fill_price} | '
            f'Lot: {approval.lot_size} | '
            f'SL: {approval.sl_price} ({approval.sl_pips:.1f}p) | '
            f'TP: {approval.tp2_price} | '
            f'Risk: ${approval.risk_usd}'
        )
        alert_trade_opened(
            symbol, direction, order.fill_price,
            approval.sl_price, approval.tp2_price, approval.lot_size
        )
        save_signal(signal)
        save_trade({
            'symbol':          symbol,
            'direction':       direction,
            'entry_time':      datetime.now(timezone.utc).isoformat(),
            'entry_price':     order.fill_price,
            'sl_price':        approval.sl_price,
            'tp_price':        approval.tp2_price,
            'lot_size':        approval.lot_size,
            'signal_strength': signal['strength'],
            'ticket':          order.ticket,
            'status':          'open',
        })
        return {**scan_meta, 'signal': 'active', 'sig': f"TRADE OPENED: {direction}"}
    else:
        logger.error(
            f'{symbol}: order FAILED after {order.attempts} '
            f'attempts — {order.error} (retcode {order.retcode})'
        )
        if order.retcode in (
            mt5.TRADE_RETCODE_NO_MONEY,
            mt5.TRADE_RETCODE_TRADE_DISABLED,
        ):
            send_alert(f'⚠️ Critical order error on {symbol}: {order.error}')
        return {**scan_meta, 'signal': 'error', 'sig': f"Order Failed: {order.error}"}


def send_daily_summary():
    """Calculates and sends a PDF-style summary of the last 24h performance."""
    trades = load_trades(limit=100)
    if not trades:
        send_alert("📊 *Daily Summary*\nNo trades found in database.")
        return

    now = datetime.now(timezone.utc)
    day_ago = now - timedelta(days=1)

    daily_trades = []
    for t in trades:
        try:
            et = datetime.fromisoformat(t['entry_time'])
            if et.tzinfo is None:
                et = et.replace(tzinfo=timezone.utc)
            if et >= day_ago:
                daily_trades.append(t)
        except:
            continue

    if not daily_trades:
        send_alert("📊 *Daily Summary*\nNo trades opened in the last 24 hours.")
        return

    wins   = [t for t in daily_trades if t['status'] == 'win']
    losses = [t for t in daily_trades if t['status'] == 'loss']
    pnl    = sum(t['pnl_usd'] or 0.0 for t in daily_trades)
    pips   = sum(t['pnl_pips'] or 0.0 for t in daily_trades)

    msg = (
        f"📊 *DAILY SUMMARY*\n"
        f"Trades Opened: {len(daily_trades)}\n"
        f"Win/Loss/BE: {len(wins)}/{len(losses)}/{len(daily_trades)-len(wins)-len(losses)}\n"
        f"Total P&L: ${pnl:.2f}\n"
        f"Total Pips: {pips:.1f}\n"
    )
    send_alert(msg)


# ── Startup ────────────────────────────────────────────────────────────────────


def main():
    if not connector.connect():
        logger.critical('MT5 connection failed at startup. Exiting.')
        return

    acct = mt5.account_info()
    logger.info(
        f'Bot started | Account: {acct.login} | '
        f'Broker: {acct.company} | '
        f'Balance: ${acct.balance:,.2f} | '
        f'Pairs: {len(SYMBOLS)}'
    )
    send_alert(
        f'🟢 *Bot started*\n'
        f'Account: {acct.login}\n'
        f'Balance: ${acct.balance:,.2f}\n'
        f'Pairs: {len(SYMBOLS)}\n'
        f'MTF Bias (L1): {config.MTF_TIMEFRAME} ({"ON" if config.MTF_FILTER_ENABLED else "OFF"})\n'
        f'MTF Exec (L2/3): {", ".join(config.MTF_EXEC_TIMEFRAMES) if config.MTF_EXEC_TIMEFRAMES else "None"}\n'
        f'MTF Mode: {"Strict (All)" if config.MTF_REQUIRE_ALL_EXEC else "Relaxed (Any)"}\n'
        f'News Filter: {"ON" if config.NEWS_FILTER_ENABLED else "OFF"}'
    )

    scan_cycle()
    schedule.every(1).minutes.do(scan_cycle)
    schedule.every().day.at("23:59").do(send_daily_summary)

    try:
        while True:
            schedule.run_pending()
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info('Bot stopped by operator.')
        send_alert('🔴 *Bot stopped* — manual shutdown')
    finally:
        connector.disconnect()


if __name__ == '__main__':
    main()
