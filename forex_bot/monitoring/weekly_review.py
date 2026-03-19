"""
weekly_review.py
Generates a weekly performance report from your live trade database.
Usage: python monitoring/weekly_review.py
"""
import sqlite3
import pandas as pd
import os
from datetime import datetime, timedelta, timezone

DB_PATH = os.getenv('DB_PATH', 'forex_bot.db')


def load_trades(days_back: int = 7) -> pd.DataFrame:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days_back)
              ).isoformat()
    try:
        conn = sqlite3.connect(DB_PATH)
        df = pd.read_sql(
            "SELECT * FROM trades WHERE entry_time >= ? "
            "AND status IN ('win','loss','be') "
            "ORDER BY entry_time",
            conn, params=(cutoff,)
        )
        conn.close()
        return df
    except Exception as e:
        print(f"DB error: {e}")
        return pd.DataFrame()


def load_all_trades() -> pd.DataFrame:
    try:
        conn = sqlite3.connect(DB_PATH)
        df = pd.read_sql(
            "SELECT * FROM trades WHERE status IN ('win','loss','be') "
            "ORDER BY entry_time",
            conn
        )
        conn.close()
        return df
    except Exception as e:
        print(f"DB error: {e}")
        return pd.DataFrame()


def print_weekly_report(days_back: int = 7):
    df   = load_trades(days_back)
    all_ = load_all_trades()

    period = f'Last {days_back} days'
    print(f"\n{'='*56}")
    print(f"  WEEKLY REVIEW — {period}")
    print(f"  Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*56}")

    if df.empty:
        print("  No completed trades in this period.")
        print(f"{'='*56}\n")
        return

    wins    = df[df['status'] == 'win']
    losses  = df[df['status'] == 'loss']
    be      = df[df['status'] == 'be']
    total   = len(df)
    wr      = len(wins) / total * 100 if total > 0 else 0

    gross_profit = wins['pnl_usd'].sum()   if 'pnl_usd' in df else 0
    gross_loss   = abs(losses['pnl_usd'].sum()) if 'pnl_usd' in df else 0
    net_pnl      = gross_profit - gross_loss
    pf           = gross_profit / gross_loss if gross_loss > 0 else 0
    total_pips   = df['pnl_pips'].sum() if 'pnl_pips' in df else 0

    print(f"\n  PERIOD STATS ({period})")
    print(f"  {'Trades:':<22} {total}")
    print(f"  {'Wins:':<22} {len(wins)}")
    print(f"  {'Losses:':<22} {len(losses)}")
    print(f"  {'Break-even:':<22} {len(be)}")
    print(f"  {'Win rate:':<22} {wr:.1f}%")
    print(f"  {'Total pips:':<22} {total_pips:.1f}")
    print(f"  {'Net P&L:':<22} ${net_pnl:.2f}")
    print(f"  {'Gross profit:':<22} ${gross_profit:.2f}")
    print(f"  {'Gross loss:':<22} -${gross_loss:.2f}")
    print(f"  {'Profit factor:':<22} {pf:.2f}")

    # Per-symbol breakdown
    print(f"\n  PER-SYMBOL BREAKDOWN")
    print(f"  {'Symbol':<14} {'Trades':>6} {'WR%':>6} "
          f"{'Pips':>8} {'P&L':>9}")
    print(f"  {'-'*48}")
    for sym, grp in df.groupby('symbol'):
        sym_wins = (grp['status'] == 'win').sum()
        sym_wr   = sym_wins / len(grp) * 100
        sym_pips = grp['pnl_pips'].sum() if 'pnl_pips' in grp else 0
        sym_pnl  = grp['pnl_usd'].sum()  if 'pnl_usd'  in grp else 0
        print(f"  {sym:<14} {len(grp):>6} {sym_wr:>5.1f}% "
              f"{sym_pips:>8.1f} ${sym_pnl:>8.2f}")

    # Signal strength breakdown
    if 'signal_strength' in df.columns:
        print(f"\n  BY SIGNAL STRENGTH")
        print(f"  {'Strength':<12} {'Trades':>6} {'WR%':>6} {'Avg pips':>10}")
        print(f"  {'-'*38}")
        for s, grp in df.groupby('signal_strength'):
            s_wins = (grp['status'] == 'win').sum()
            s_wr   = s_wins / len(grp) * 100
            s_pips = grp['pnl_pips'].mean() if 'pnl_pips' in grp else 0
            print(f"  {s}/5{'':<9} {len(grp):>6} {s_wr:>5.1f}% "
                  f"{s_pips:>10.1f}")

    # Session breakdown
    if 'entry_time' in df.columns:
        df['hour'] = pd.to_datetime(df['entry_time']).dt.hour
        def session(h):
            if  7 <= h < 12: return 'London open'
            if 12 <= h < 16: return 'London/NY overlap'
            if 16 <= h < 20: return 'NY session'
            return 'Other'
        df['session'] = df['hour'].apply(session)
        print(f"\n  BY SESSION")
        print(f"  {'Session':<20} {'Trades':>6} {'WR%':>6} {'Pips':>8}")
        print(f"  {'-'*44}")
        for s, grp in df.groupby('session'):
            s_wins = (grp['status'] == 'win').sum()
            s_wr   = s_wins / len(grp) * 100
            s_pips = grp['pnl_pips'].sum() if 'pnl_pips' in grp else 0
            print(f"  {s:<20} {len(grp):>6} {s_wr:>5.1f}% {s_pips:>8.1f}")

    # Cumulative stats
    if not all_.empty:
        all_wins = (all_['status'] == 'win').sum()
        all_wr   = all_wins / len(all_) * 100
        all_pips = all_['pnl_pips'].sum() if 'pnl_pips' in all_ else 0
        print(f"\n  CUMULATIVE (all time)")
        print(f"  {'Total trades:':<22} {len(all_)}")
        print(f"  {'Win rate:':<22} {all_wr:.1f}%")
        print(f"  {'Total pips:':<22} {all_pips:.1f}")

    # Go/No-Go assessment
    print(f"\n  GO/NO-GO ASSESSMENT (min 30 trades)")
    checks = {
        'Sample size (30+)':    total >= 30,
        'Win rate (40%+)':      wr >= 40.0,
        'Profit factor (1.3+)': pf >= 1.3,
        'Net pips positive':    total_pips > 0,
    }
    for label, passed in checks.items():
        icon = 'PASS' if passed else 'FAIL'
        print(f"  [{icon}] {label}")

    all_pass = all(checks.values())
    print(f"\n  VERDICT: {'CONTINUE TO LIVE' if all_pass else 'KEEP PAPER TRADING'}")
    print(f"{'='*56}\n")


if __name__ == '__main__':
    import sys
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 7
    print_weekly_report(days_back=days)
