import logging
from forex_bot.config import config
from forex_bot.monitoring.telegram_alert import send_alert

logging.basicConfig(level=logging.INFO)

def test_telegram():
    print("--- Telegram Integration Test ---")
    print(f"Token: {config.TELEGRAM_TOKEN[:10]}... (len: {len(config.TELEGRAM_TOKEN)})")
    print(f"Chat ID: {config.TELEGRAM_CHAT_ID}")
    
    if not config.TELEGRAM_TOKEN or "AAGOW" not in config.TELEGRAM_TOKEN: # Basic check for default/placeholder
        print("WARNING: You seem to be using the default token or it's missing.")
    
    test_msg = "🔔 *Telegram Integration Test*\nIf you see this, your bot is correctly configured!"
    print("\nSending test message...")
    send_alert(test_msg)
    print("Check your Telegram chat.")

if __name__ == "__main__":
    test_telegram()
