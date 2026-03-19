"""
admin.py — run from terminal to control the live bot without restarting it.

Usage:
  python admin.py status          — show risk engine + open positions
  python admin.py pause           — stop new trades (manage existing)
  python admin.py resume          — resume after pause
  python admin.py close_all       — emergency: close every bot position
  python admin.py reset_kill      — reset kill switch after reviewing
  python admin.py positions       — list all open bot positions
"""

import sys
import MetaTrader5 as mt5
from data.mt5_connector import MT5Connector
from risk.risk_engine import RiskEngine
from execution.order_manager import close_all_bot_positions
from monitoring.telegram_alert import send_alert

MAGIC = 20250101


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return

    cmd = sys.argv[1]

    conn = MT5Connector()
    if not conn.connect():
        print('MT5 connection failed.')
        return

    engine = RiskEngine(magic=MAGIC)

    if cmd == 'status':
        s = engine.status()
        print('\n===== BOT STATUS =====')
        for k, v in s.items():
            flag = ''
            if k == 'killed'   and v:  flag = '  ← KILL SWITCH ACTIVE'
            if k == 'paused'   and v:  flag = '  ← BOT PAUSED'
            print(f'  {k:<25} {v}{flag}')
        print('======================\n')

    elif cmd == 'pause':
        engine.pause()
        print('Bot PAUSED — no new trades will open.')
        send_alert("⏸️ *Bot PAUSED* — no new trades will be opened.")

    elif cmd == 'resume':
        engine.resume()
        print('Bot RESUMED.')
        send_alert("▶️ *Bot RESUMED* — normal operation.")

    elif cmd == 'close_all':
        confirm = input('Close ALL open positions? Type YES to confirm: ')
        if confirm.strip() == 'YES':
            n = close_all_bot_positions(magic=MAGIC)
            print(f'Closed {n} positions.')
            send_alert(f"🚨 *EMERGENCY*: Closed {n} bot positions.")
        else:
            print('Aborted.')

    elif cmd == 'reset_kill':
        confirm = input('Reset kill switch? Type YES to confirm: ')
        if confirm.strip() == 'YES':
            engine.reset_kill_switch()
            print('Kill switch reset. Monitor closely.')
            send_alert("♻️ *Kill Switch Reset* — bot is active again. MONITOR CLOSELY.")
        else:
            print('Aborted.')

    elif cmd == 'positions':
        positions = mt5.positions_get() or []
        ours = [p for p in positions if p.magic == MAGIC]
        if not ours:
            print('No open positions.')
        else:
            print(f'\n{"Symbol":<12} {"Ticket":>10} {"Lot":>6}'
                  f' {"Entry":>10} {"SL":>10} {"TP":>10}'
                  f' {"P&L":>8}')
            print('-' * 72)
            for p in ours:
                direction = 'SELL' if p.type == 1 else 'BUY'
                print(f'{p.symbol:<12} {p.ticket:>10} {p.volume:>6.2f}'
                      f' {p.price_open:>10.5f} {p.sl:>10.5f}'
                      f' {p.tp:>10.5f} {p.profit:>7.2f}$')
            total = sum(p.profit for p in ours)
            print(f'\n  Open P&L: ${total:.2f}')

    else:
        print(f'Unknown command: {cmd}')
        print(__doc__)

    conn.disconnect()


if __name__ == '__main__':
    main()
