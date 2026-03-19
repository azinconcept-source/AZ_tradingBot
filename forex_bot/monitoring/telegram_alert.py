import logging
import requests
from config import config

logger = logging.getLogger("telegram_alert")

def send_alert(message: str):
    """Sends a generic markdown message to Telegram."""
    if not config.TELEGRAM_TOKEN or not config.TELEGRAM_CHAT_ID:
        logger.warning("Telegram credentials missing, skipping alert.")
        return

    url = f"https://api.telegram.org/bot{config.TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": config.TELEGRAM_CHAT_ID,
        "text": message,
        "parse_mode": "Markdown"
    }
    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        logger.info(f"Telegram alert sent: {message[:50]}...")
    except Exception as e:
        logger.error(f"Failed to send Telegram alert: {e}")

def alert_signal(signal: dict):
    msg = (
        f"🎯 *NEW SIGNAL: {signal['symbol']}*\n"
        f"Direction: {signal['direction']}\n"
        f"Strength: {signal['strength']}/5\n"
        f"Setup: {signal['setup_type']}\n"
        f"OB Zone: {signal['ob_zone_low']:.5f} - {signal['ob_zone_high']:.5f}"
    )
    send_alert(msg)

def alert_trade_opened(symbol, direction, price, sl, tp, lot):
    msg = (
        f"🚀 *TRADE OPENED*\n"
        f"Symbol: {symbol}\n"
        f"Direction: {direction}\n"
        f"Entry: {price:.5f}\n"
        f"Lot: {lot}\n"
        f"SL/TP: {sl:.5f} / {tp:.5f}"
    )
    send_alert(msg)

def alert_trade_closed(symbol, pnl_usd, pnl_pips):
    icon = "✅" if pnl_usd >= 0 else "❌"
    msg = (
        f"{icon} *TRADE CLOSED*\n"
        f"Symbol: {symbol}\n"
        f"P&L: ${pnl_usd:.2f} ({pnl_pips:.1f} pips)"
    )
    send_alert(msg)
