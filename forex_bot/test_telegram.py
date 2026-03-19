import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from monitoring.telegram_alert import send_alert

if __name__ == "__main__":
    print("Sending test alert to Telegram...")
    send_alert("🚀 *Forex Bot Test Alert*\nConnection verified. Dashboard updated and Telegram integrated!")
    print("Done.")
