"""
test_execution.py
Run all Phase 6 verification checks in sequence.
Usage: python test_execution.py
"""
import sys
import MetaTrader5 as mt5

print("\n" + "="*52)
print("  PHASE 6 EXECUTION ENGINE — VERIFICATION SUITE")
print("="*52)

# ── Connect ────────────────────────────────────────────────────────────────────
from data.mt5_connector import MT5Connector
conn = MT5Connector()
if not conn.connect():
    print("\n  FATAL: MT5 not connected. Open your terminal first.\n")
    sys.exit(1)

SYMBOLS = ['EURUSDm','GBPUSDm','USDJPYm','XAUUSDm','AUDUSDm','NZDUSDm']
MAGIC   = 20250101
passed  = 0
total   = 7

# ── Test 1: Pre-flight ─────────────────────────────────────────────────────────
print("\n[1/7] Pre-flight checks...")
from execution.order_manager import _preflight
all_ok = True
for sym in SYMBOLS:
    ok, reason = _preflight(sym)
    tag = "OK" if ok else "FAIL"
    print(f"      {tag} {sym:<12} — {reason}")
    if not ok:
        all_ok = False
if all_ok:
    print("      PASS\n")
    passed += 1
else:
    print("      FAIL — fix symbol names or run during market hours\n")

# ── Test 2: Filling mode ───────────────────────────────────────────────────────
print("[2/7] Filling mode detection...")
from execution.order_manager import _detect_filling_mode

# ORDER_FILLING constants (what goes into the order request)
# These are different from SYMBOL_FILLING capability flags
ORDER_FILLING_FOK    = getattr(mt5, 'ORDER_FILLING_FOK',    0)
ORDER_FILLING_IOC    = getattr(mt5, 'ORDER_FILLING_IOC',    1)
ORDER_FILLING_RETURN = getattr(mt5, 'ORDER_FILLING_RETURN', 2)
ORDER_FILLING_BOC    = getattr(mt5, 'ORDER_FILLING_BOC',    3)

VALID_MODES = {
    ORDER_FILLING_FOK:    'FOK (Fill or Kill)',
    ORDER_FILLING_IOC:    'IOC (Immediate or Cancel)',
    ORDER_FILLING_RETURN: 'RETURN',
    ORDER_FILLING_BOC:    'BOC (Book or Cancel)',
}

print(f"      ORDER_FILLING_FOK    = {ORDER_FILLING_FOK}")
print(f"      ORDER_FILLING_IOC    = {ORDER_FILLING_IOC}")
print(f"      ORDER_FILLING_RETURN = {ORDER_FILLING_RETURN}")

modes_ok = True
for sym in SYMBOLS[:4]:
    mode = _detect_filling_mode(sym)
    if mode in VALID_MODES:
        print(f"      OK {sym:<12} -> mode {mode} = {VALID_MODES[mode]}")
    else:
        print(f"      FAIL {sym:<12} -> unrecognised mode {mode}")
        modes_ok = False

if modes_ok:
    print("      PASS\n")
    passed += 1
else:
    print("      FAIL\n")

# ── Test 3: Trade manager ──────────────────────────────────────────────────────
print("[3/7] Trade manager (no open positions)...")
from execution.trade_manager import manage_open_trades
try:
    actions = manage_open_trades(magic=MAGIC)
    print(f"      OK Returned {len(actions)} actions (expected 0 if no positions)")
    print("      PASS\n")
    passed += 1
except Exception as e:
    print(f"      FAIL Exception: {e}")
    print("      FAIL\n")

# ── Test 4: Position sizing ────────────────────────────────────────────────────
print("[4/7] Position sizing accuracy...")
from risk.position_sizer import calculate_lot_size, calculate_sl_tp

acct = mt5.account_info()
balance = acct.balance if acct else 10000.0

sizing_ok = True
tests = [
    ('EURUSDm', 1.08500, 0.00080, 1.5, 0.01,   (0.03, 0.20), 'EURUSD'),
    ('XAUUSDm', 2318.50, 8.50,   2.0, 0.005,   (0.01, 0.10), 'Gold'),
]
for sym, price, atr, sl_mult, risk, lot_range, label in tests:
    levels = calculate_sl_tp(price, atr, 'SHORT', sym, sl_mult, 1.5, 3.0)
    size   = calculate_lot_size(sym, balance, risk, levels['sl_dist'])
    in_range = lot_range[0] <= size.lot_size <= lot_range[1]
    tag = "OK" if (size.approved and in_range) else "FAIL"
    print(f"      {tag} {label:<10} lot={size.lot_size} "
          f"SL={levels['sl_pips']:.1f}p "
          f"risk=${size.risk_usd} "
          f"approved={size.approved}")
    if not (size.approved and in_range):
        sizing_ok = False
print("      PASS\n" if sizing_ok else "      FAIL\n")
if sizing_ok:
    passed += 1

# ── Test 5: Risk engine status ────────────────────────────────────────────────
print("[5/7] Risk engine status...")
from risk.risk_engine import RiskEngine
try:
    engine = RiskEngine(magic=MAGIC)
    status = engine.status()
    required = ['killed','paused','balance','open_trades','daily_loss_pct']
    missing  = [k for k in required if k not in status]
    if missing:
        print(f"      FAIL Missing keys: {missing}")
        print("      FAIL\n")
    elif status['killed']:
        print("      FAIL Kill switch is ACTIVE — run: python admin.py reset_kill")
        print("      FAIL\n")
    else:
        for k in required:
            print(f"      OK {k:<25} = {status[k]}")
        print("      PASS\n")
        passed += 1
except Exception as e:
    print(f"      FAIL Exception: {e}")
    print("      FAIL\n")

# ── Test 6: Admin positions ───────────────────────────────────────────────────
print("[6/7] Open positions check...")
try:
    positions = mt5.positions_get() or []
    ours = [p for p in positions if p.magic == MAGIC]
    print(f"      OK {len(ours)} open position(s) with magic {MAGIC}")
    for p in ours:
        print(f"        — {p.symbol} lot={p.volume} P&L=${p.profit:.2f}")
    print("      PASS\n")
    passed += 1
except Exception as e:
    print(f"      FAIL Exception: {e}")
    print("      FAIL\n")

# ── Test 7: Logs folder ───────────────────────────────────────────────────────
print("[7/7] Logs folder...")
import os
from datetime import datetime
os.makedirs('logs', exist_ok=True)
today_log = f'logs/bot_{datetime.now().strftime("%Y%m%d")}.log'
# Write a test entry
from monitoring.logger import logger
logger.info('Verification suite test entry')
if os.path.exists(today_log):
    size = os.path.getsize(today_log)
    print(f"      OK Log file exists: {today_log} ({size} bytes)")
    print("      PASS\n")
    passed += 1
else:
    print(f"      FAIL Log file not found at {today_log}")
    print("      FAIL\n")

# ── Summary ───────────────────────────────────────────────────────────────────
conn.disconnect()
print("="*52)
print(f"  RESULT: {passed}/{total} tests passed")
if passed == total:
    print("  ALL CHECKS PASSED — ready for Phase 7 paper trading")
else:
    print(f"  {total - passed} test(s) failed — fix before proceeding")
print("="*52 + "\n")
