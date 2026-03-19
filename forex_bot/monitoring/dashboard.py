"""
MT5 Forex Bot — Dashboard
Rich HTML/CSS/JS dashboard rendered inside Streamlit via components.html.
Live data (account info, positions, trades, signals) is fetched from MT5
and the local SQLite database, then serialised to JSON and injected into
the page so the JavaScript can use it directly.
"""

import streamlit as st
import streamlit.components.v1 as components
import sqlite3, os, sys, json
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import MetaTrader5 as mt5
    _MT5_AVAILABLE = True
except ImportError:
    _MT5_AVAILABLE = False

from config import config

# Settings Override Path
OVERRIDE_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "settings_override.json")

def load_overrides():
    if os.path.exists(OVERRIDE_PATH):
        try:
            with open(OVERRIDE_PATH, "r") as f:
                return json.load(f)
        except: pass
    return {}

def save_overrides(ov):
    with open(OVERRIDE_PATH, "w") as f:
        json.dump(ov, f, indent=2)

# ─────────────────────────────────────────────────────────────────────────────
# Streamlit page config
# ─────────────────────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="MT5 Forex Bot — Monitor",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# CSS Variables for Dark/Light Mode
def get_theme_css(theme):
    if theme == "light":
        return """
        :root {
            --color-background-primary: #f5f6f8;
            --color-background-secondary: #ffffff;
            --color-background-tertiary: #eceef2;
            --color-background-success: rgba(29, 158, 117, 0.1);
            --color-background-danger: rgba(226, 75, 74, 0.1);
            --color-background-warning: rgba(239, 159, 39, 0.1);
            --color-background-info: rgba(80, 130, 255, 0.1);
            --color-text-primary: #1a1d27;
            --color-text-secondary: #5f6368;
            --color-text-tertiary: #9aa0a6;
            --color-text-success: #137356;
            --color-text-danger: #c53929;
            --color-text-warning: #b06000;
            --color-text-info: #1a73e8;
            --color-border-primary: #dadce0;
            --color-border-secondary: #bdc1c6;
            --color-border-tertiary: #dee2e6;
        }
        """
    else:
        return """
        :root {
            --color-background-primary: #0f1117;
            --color-background-secondary: #1a1d27;
            --color-background-tertiary: #22263a;
            --color-background-success: rgba(29, 158, 117, 0.15);
            --color-background-danger: rgba(226, 75, 74, 0.15);
            --color-background-warning: rgba(239, 159, 39, 0.15);
            --color-background-info: rgba(80, 130, 255, 0.15);
            --color-text-primary: #e8e7e3;
            --color-text-secondary: #888780;
            --color-text-tertiary: #555450;
            --color-text-success: #1D9E75;
            --color-text-danger: #e24b4a;
            --color-text-warning: #EF9F27;
            --color-text-info: #5082ff;
            --color-border-primary: #2a2d3e;
            --color-border-secondary: #333650;
            --color-border-tertiary: #2a2d3e;
        }
        """

# Theme State
if "theme" not in st.session_state:
    st.session_state.theme = "dark"

# Apply Global CSS Variables & Streamlit Overrides
st.markdown(f"""
    <style>
        {get_theme_css(st.session_state.theme)}
        
        /* Global block container styling - Centered with max-width */
        .block-container {{
            max-width: 1100px !important;
            padding: 1rem 10px !important;
            margin: 0 auto !important;
            background-color: var(--color-background-primary) !important;
        }}
        
        /* Apply background to the entire Streamlit app */
        .stApp {{
            background-color: var(--color-background-primary) !important;
            color: var(--color-text-primary) !important;
        }}

        /* Force 2-columns on mobile for settings */
        @media (max-width: 640px) {{
            [data-testid="stHorizontalBlock"] {{
                flex-direction: row !important;
                display: flex !important;
                gap: 0.5rem !important;
            }}
            [data-testid="column"] {{
                width: calc(50% - 0.25rem) !important;
                flex: 1 1 auto !important;
                min-width: 0 !important;
            }}
        }}

        /* Hide the default Streamlit chrome */
        #MainMenu, footer, header {{visibility: hidden;}}
        iframe {{border: none !important;}}

        /* Style Expander to match .section (10px padding) */
        .stExpander {{
            background-color: var(--color-background-secondary) !important;
            border: 1px solid var(--color-border-tertiary) !important;
            border-radius: 6px !important;
            padding: 0 !important;
            margin-bottom: 8px !important;
        }}
        .stExpander > div:first-child {{
            border: none !important;
            padding: 0 10px !important; /* Title side padding */
        }}
        .stExpander summary {{
            font-size: 10px !important;
            font-weight: 600 !important;
            color: var(--color-text-primary) !important;
            text-transform: uppercase !important;
            letter-spacing: .05em !important;
            padding-top: 8px !important;
            padding-bottom: 8px !important;
        }}
        /* Reduce internal content padding/margin */
        .stExpander [data-testid="stExpanderDetails"] {{
            padding: 0 8px 8px 8px !important;
        }}
        .stExpander [data-testid="stVerticalBlock"] {{
            gap: 0.25rem !important; /* Tighter vertical spacing */
        }}

        /* Style Buttons to match .btn */
        div.stButton > button {{
            background-color: var(--color-background-tertiary) !important;
            color: var(--color-text-primary) !important;
            border: 1px solid var(--color-border-tertiary) !important;
            border-radius: 5px !important;
            padding: 4px 10px !important;
            font-size: 10px !important;
            font-weight: 500 !important;
            transition: all 0.1s !important;
            height: auto !important;
            min-height: 28px !important;
            letter-spacing: .01em !important;
        }}
        div.stButton > button:hover {{
            background-color: var(--color-background-secondary) !important;
            border-color: var(--color-border-secondary) !important;
        }}
        /* Primary buttons should be red for EMERGENCIES like CLOSE ALL */
        div.stButton > button[kind="primary"] {{
            background-color: var(--color-background-danger) !important;
            border: 1px solid var(--color-text-danger) !important;
            color: var(--color-text-danger) !important;
        }}
        div.stButton > button[kind="primary"]:hover {{
            background-color: rgba(226,75,74,0.25) !important;
            color: #ff5e5d !important;
        }}
        /* Secondary buttons/inputs logic alignment */
        div.stButton > button[kind="secondary"]:hover {{
            color: var(--color-text-info) !important;
            border-color: var(--color-text-info) !important;
        }}

        /* Style Inputs and Labels */
        .stSlider label, .stNumberInput label, .stRadio label {{
            font-size: 9px !important;
            color: var(--color-text-secondary) !important;
            font-weight: 600 !important;
            text-transform: uppercase !important;
            letter-spacing: .05em !important;
            margin-bottom: 4px !important;
        }}
        .stNumberInput input {{
            background-color: var(--color-background-primary) !important;
            border: 1px solid var(--color-border-tertiary) !important;
            color: var(--color-text-primary) !important;
            font-size: 10px !important;
            padding: 2px 6px !important;
            font-family: inherit !important;
        }}
        
        /* Typography */
        h1, h2, h3, .stSubheader {{
            font-family: inherit !important;
            letter-spacing: -0.01em !important;
        }}
        .stSubheader {{
            font-size: 8.5px !important;
            font-weight: 600 !important;
            color: var(--color-text-secondary) !important;
            text-transform: uppercase !important;
            letter-spacing: .05em !important;
            margin-bottom: 6px !important;
            border-bottom: 1px solid var(--color-border-tertiary) !important;
            padding-bottom: 2px !important;
        }}
    </style>
    """,
    unsafe_allow_html=True,
)

# ─────────────────────────────────────────────────────────────────────────────
# Data helpers
# ─────────────────────────────────────────────────────────────────────────────

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "forex_bot.db")

def _conn():
    return sqlite3.connect(DB_PATH)

def load_trades(limit=50):
    try:
        import pandas as pd
        c = _conn()
        df = pd.read_sql(
            f"SELECT * FROM trades ORDER BY entry_time DESC LIMIT {limit}", c
        )
        c.close()
        return df.to_dict("records")
    except Exception:
        return []

def load_signals(limit=20):
    try:
        import pandas as pd
        c = _conn()
        df = pd.read_sql(
            f"SELECT * FROM signals ORDER BY signal_time DESC LIMIT {limit}", c
        )
        c.close()
        return df.to_dict("records")
    except Exception:
        return []

def get_account_info():
    if not _MT5_AVAILABLE:
        return None
    try:
        # Ensure MT5 is initialized for the dashboard process
        if not mt5.initialize():
            return None
        info = mt5.account_info()
        if info:
            return {
                "balance": round(info.balance, 2),
                "equity": round(info.equity, 2),
                "profit": round(info.profit, 2),
                "margin_free": round(info.margin_free, 2),
                "server": info.server,
                "login": info.login,
            }
    except Exception:
        pass
    return None

def get_open_positions():
    if not _MT5_AVAILABLE:
        return []
    try:
        if not mt5.initialize():
            return []
        positions = mt5.positions_get()
        if positions:
            return [
                {
                    "symbol": p.symbol,
                    "direction": "SELL" if p.type == 1 else "BUY",
                    "lot": p.volume,
                    "entry": round(p.price_open, 5),
                    "sl": round(p.sl, 5),
                    "tp": round(p.tp, 5),
                    "profit": round(p.profit, 2),
                    "ticket": p.ticket,
                    "time": datetime.fromtimestamp(p.time).strftime("%H:%M"),
                }
                for p in positions
            ]
    except Exception:
        pass
    return []

def mt5_connected():
    if not _MT5_AVAILABLE:
        return False
    try:
        if not mt5.initialize():
            return False
        return mt5.terminal_info() is not None
    except Exception:
        return False

# ─────────────────────────────────────────────────────────────────────────────
# Collect live data
# ─────────────────────────────────────────────────────────────────────────────

connected = mt5_connected()
acct = get_account_info()
open_positions = get_open_positions()
db_trades = load_trades(50)
db_signals = load_signals(30)

def load_scanner_state():
    state_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'scanner_state.json')
    if os.path.exists(state_path):
        try:
            with open(state_path, 'r') as f:
                return json.load(f)
        except: pass
    return {"pairs": []}

scanner_state = load_scanner_state()
live_pairs = scanner_state.get("pairs", [])
last_update = scanner_state.get("last_update", "Unknown")

# Derive simple stats from DB trades
def _compute_stats(trades):
    wins   = sum(1 for t in trades if t.get("status") == "win")
    losses = sum(1 for t in trades if t.get("status") == "loss")
    total  = wins + losses
    wr     = round(wins / total * 100) if total > 0 else 0
    gross_profit = sum(t.get("pnl_pips", 0) for t in trades if (t.get("pnl_pips") or 0) > 0)
    gross_loss   = abs(sum(t.get("pnl_pips", 0) for t in trades if (t.get("pnl_pips") or 0) < 0))
    pf = round(gross_profit / gross_loss, 2) if gross_loss > 0 else 0
    return {"wins": wins, "losses": losses, "total": total, "winrate": wr, "pf": pf}

stats = _compute_stats(db_trades)

# Build daily pips array (last 14 days from DB or placeholder)
PLACEHOLDER_PIPS = [12, -8, 24, 18, -15, 32, 8, 28, -12, 44, 20, 16, -6, 38]
PLACEHOLDER_EQ   = [10000,9980,9995,10020,10060,10040,10090,10130,10115,10160,10200,10180,10220,10247]

balance = acct["balance"] if acct else 0
equity  = acct["equity"]  if acct else 0
profit  = acct["profit"]  if acct else 0

# Pair scanner data (static + signal enrichment can be wired later)
PAIRS = [
    {"sym": "EURUSDm", "price": "1.08432", "signal": "active",   "sig": "SHORT signal · OB zone"},
    {"sym": "GBPUSDm", "price": "1.27814", "signal": "watching", "sig": "BOS confirmed · waiting OB"},
    {"sym": "USDJPYm", "price": "149.220", "signal": "none",     "sig": "No setup"},
    {"sym": "XAUUSDm", "price": "2314.50", "signal": "active",   "sig": "SHORT signal · OB zone"},
    {"sym": "AUDUSDm", "price": "0.65441", "signal": "none",     "sig": "No setup"},
    {"sym": "NZDUSDm", "price": "0.60112", "signal": "none",     "sig": "No setup"},
    {"sym": "USDCADm", "price": "1.36540", "signal": "watching", "sig": "Resistance tagged"},
    {"sym": "USDCHFm", "price": "0.89821", "signal": "none",     "sig": "No setup"},
    {"sym": "EURGBPm", "price": "0.84762", "signal": "none",     "sig": "No setup"},
    {"sym": "GBPJPYm", "price": "190.421", "signal": "watching", "sig": "Liq sweep detected"},
    {"sym": "EURJPYm", "price": "161.890", "signal": "none",     "sig": "No setup"},
    {"sym": "AUDJPYm", "price": "97.340",  "signal": "none",     "sig": "No setup"},
]

# Fallback demo trades if DB is empty
DEMO_TRADES = [
    {"sym": "EURUSDm", "dir": "SHORT", "entry": "1.08512", "sl": "1.08810", "tp": "1.07820", "lot": "0.05", "pips": "+38", "status": "open",  "str": 4},
    {"sym": "XAUUSDm", "dir": "SHORT", "entry": "2318.40", "sl": "2328.10", "tp": "2295.20", "lot": "0.01", "pips": "+15", "status": "open",  "str": 5},
    {"sym": "GBPUSDm", "dir": "SHORT", "entry": "1.28210", "sl": "1.28560", "tp": "1.27160", "lot": "0.04", "pips": "+63", "status": "win",   "str": 4},
    {"sym": "USDJPYm", "dir": "SHORT", "entry": "149.810", "sl": "150.410", "tp": "148.010", "lot": "0.05", "pips": "-42", "status": "loss",  "str": 3},
]

DEMO_SIGNALS = [
    {"time": "09:14", "sym": "EURUSDm", "msg": "SHORT signal · strength 4/5 · OB zone 1.08980–1.09120", "type": "signal"},
    {"time": "08:02", "sym": "XAUUSDm", "msg": "SHORT signal · strength 5/5 · OB zone 2314.20–2320.50", "type": "signal"},
]

# Normalise DB signals into the same shape as demo signals
def _norm_signals(raw):
    out = []
    for s in raw:
        t = s.get("signal_time", "")
        hm = t[11:16] if len(t) >= 16 else t[:5]
        out.append({
            "time": hm,
            "sym": s.get("symbol", ""),
            "msg": f"{s.get('direction','')} signal · strength {s.get('strength','?')}/5 · {s.get('setup_type','')}",
            "type": "signal",
        })
    return out

# Normalise DB trades into the same shape as demo trades
def _norm_trades(raw):
    out = []
    for t in raw:
        pips = t.get("pnl_pips", 0) or 0
        pips_str = (f"+{int(pips)}" if pips > 0 else str(int(pips)))
        out.append({
            "sym":    t.get("symbol", ""),
            "dir":    t.get("direction", ""),
            "entry":  str(t.get("entry_price", "")),
            "sl":     str(t.get("sl", "")),
            "tp":     str(t.get("tp", "")),
            "lot":    str(t.get("lot_size", "")),
            "pips":   pips_str,
            "status": t.get("status", ""),
            "str":    t.get("signal_strength", 3),
        })
    return out

trades_data  = _norm_trades(db_trades)  if db_trades  else DEMO_TRADES
signals_data = _norm_signals(db_signals) if db_signals else DEMO_SIGNALS

open_count = len(open_positions)
slot_free  = max(0, 3 - open_count)

# Serialise everything for JS injection
page_data = json.dumps({
    "connected":   connected,
    "balance":     balance,
    "equity":      equity,
    "profit":      profit,
    "winrate":     stats["winrate"] if stats["total"] > 0 else 54,
    "pf":          stats["pf"]      if stats["total"] > 0 else 1.82,
    "open_count":  open_count,
    "slot_free":   slot_free,
    "pairs":       live_pairs if live_pairs else PAIRS,
    "trades":      trades_data,
    "signals":     signals_data,
    "eq_curve":    PLACEHOLDER_EQ,
    "daily_pips":  PLACEHOLDER_PIPS,
    "last_update": last_update,
    "theme":       st.session_state.theme.lower(),
}, default=str)

# ─────────────────────────────────────────────────────────────────────────────
# HTML payload
# ─────────────────────────────────────────────────────────────────────────────

HTML = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AZ_Trading Bot — Monitor</title>
<style>
{get_theme_css(st.session_state.theme)}
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{background:var(--color-background-primary);color:var(--color-text-primary);font-family:var(--font-sans);font-size:12px;overflow-x:hidden}}
.db{{padding:0 10px;max-width:1100px;margin:0 auto}}
.topbar{{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;flex-wrap:wrap;gap:4px}}
.topbar h2{{font-size:13px;font-weight:600;color:var(--color-text-primary);letter-spacing:-.01em}}
.pill{{padding:2px 7px;border-radius:12px;font-size:9px;font-weight:600;letter-spacing:.01em}}
.pill.live{{background:var(--color-background-success);color:var(--color-text-success);border:1px solid var(--color-text-success);box-shadow: 0 0 6px var(--color-text-success);}}
.pill.off{{background:var(--color-background-danger);color:var(--color-text-danger);border:1px solid var(--color-text-danger)}}
.pill.paper{{background:var(--color-background-warning);color:var(--color-text-warning);border:1px solid var(--color-text-warning)}}
.pill.disconnected{{background:var(--color-background-danger);color:var(--color-text-danger);border:1px solid var(--color-text-danger)}}
@keyframes glow {{
  0% {{ box-shadow: 0 0 2px var(--color-text-success); }}
  50% {{ box-shadow: 0 0 8px var(--color-text-success); }}
  100% {{ box-shadow: 0 0 2px var(--color-text-success); }}
}}
.glowing {{
  animation: glow 2s infinite ease-in-out;
}}
.metrics{{display:grid;grid-template-columns:repeat(6,1fr);gap:6px;margin-bottom:8px}}
@media(max-width:768px){{.metrics{{grid-template-columns:repeat(3,1fr)}}}}
.card{{background:var(--color-background-secondary);border:1px solid var(--color-border-tertiary);border-radius:6px;padding:8px 10px;transition:border-color .2s}}
.card:hover{{border-color:var(--color-border-secondary)}}
.card .label{{font-size:9px;color:var(--color-text-secondary);margin-bottom:2px;font-weight:500;text-transform:uppercase;letter-spacing:.02em}}
.card .val{{font-size:14px;font-weight:600;color:var(--color-text-primary);line-height:1}}
.card .sub{{font-size:9px;margin-top:1px;font-weight:500}}
.green{{color:var(--color-text-success)}}
.red{{color:var(--color-text-danger)}}
.amber{{color:var(--color-text-warning)}}
.gray{{color:var(--color-text-tertiary)}}
.row2{{display:grid;grid-template-columns:1fr 1.3fr;gap:8px;margin-bottom:8px}}
@media(max-width:850px){{.row2{{grid-template-columns:1fr}}}}
.section{{background:var(--color-background-secondary);border:1px solid var(--color-border-tertiary);border-radius:6px;padding:10px}}
.section h3{{font-size:9px;font-weight:600;color:var(--color-text-secondary);text-transform:uppercase;letter-spacing:.05em;margin-bottom:8px;display:flex;justify-content:space-between;align-items:center}}
.equity-toggle-btn{{padding:2px 6px;border-radius:4px;font-size:8px;font-weight:600;background:var(--color-background-info);color:var(--color-text-info);border:1px solid var(--color-border-info);cursor:pointer;transition:all .1s}}
.equity-toggle-btn:hover{{opacity:.8;transform:translateY(-1px)}}
canvas{{width:100%!important;display:block}}
table{{width:100%;border-collapse:collapse;font-size:10px}}
th{{text-align:left;font-weight:600;font-size:8px;color:var(--color-text-secondary);text-transform:uppercase;letter-spacing:.03em;padding:4px 6px;border-bottom:1px solid var(--color-border-tertiary)}}
td{{padding:5px 6px;border-bottom:1px solid var(--color-border-tertiary);color:var(--color-text-primary);vertical-align:middle}}
tr:last-child td{{border-bottom:none}}
tr:hover td{{background:rgba(128,128,128,.04)}}
.badge{{display:inline-block;padding:1px 5px;border-radius:3px;font-size:8px;font-weight:600;letter-spacing:.01em}}
.badge.win{{background:var(--color-background-success);color:var(--color-text-success)}}
.badge.loss{{background:var(--color-background-danger);color:var(--color-text-danger)}}
.badge.open{{background:var(--color-background-info);color:var(--color-text-info)}}
.badge.be{{background:var(--color-background-warning);color:var(--color-text-warning)}}
.sig-dot{{display:inline-block;width:5px;height:5px;border-radius:50%;flex-shrink:0}}
.sig-dot.active{{background:#1D9E75;box-shadow:0 0 4px #1D9E7599}}
.sig-dot.watching{{background:#EF9F27;box-shadow:0 0 4px #EF9F2799}}
.sig-dot.none{{background:var(--color-border-secondary)}}
.tabs{{display:flex;gap:4px;margin-bottom:8px;flex-wrap:wrap}}
.tab{{padding:3px 8px;border-radius:5px;font-size:10px;font-weight:500;border:1px solid var(--color-border-tertiary);background:transparent;color:var(--color-text-secondary);cursor:pointer;transition:all .1s}}
.tab:hover{{background:var(--color-background-tertiary);color:var(--color-text-primary)}}
.tab.active{{background:var(--color-background-info);color:var(--color-text-info);border-color:var(--color-border-info)}}
.log-row{{font-size:9px;font-family:var(--font-mono);padding:3px 6px;border-radius:3px;margin-bottom:2px;background:var(--color-background-primary);line-height:1.3}}
.log-row.signal{{color:var(--color-text-info)}}
.log-row.trade{{color:var(--color-text-success)}}
.log-row.warn{{color:var(--color-text-warning)}}
.log-row.err{{color:var(--color-text-danger)}}
.log-row.info{{color:var(--color-text-secondary)}}
.ctrl-row{{display:flex;gap:5px;flex-wrap:wrap;margin-top:8px}}
.btn{{padding:5px 10px;border-radius:5px;font-size:10px;font-weight:500;border:1px solid var(--color-border-secondary);background:transparent;color:var(--color-text-primary);cursor:pointer;transition:all .1s}}
.btn:hover{{background:var(--color-background-tertiary)}}
.btn.danger{{border-color:var(--color-border-danger);color:var(--color-text-danger)}}
.btn.danger:hover{{background:var(--color-background-danger)}}
.btn.primary{{background:var(--color-background-info);border-color:var(--color-border-info);color:var(--color-text-info)}}
.btn.primary:hover{{opacity:.85}}
.mode-row{{display:flex;align-items:center;gap:5px;margin-bottom:10px;flex-wrap:wrap}}
.mode-btn{{padding:3px 10px;border-radius:12px;font-size:9px;font-weight:600;border:1px solid var(--color-border-tertiary);background:transparent;color:var(--color-text-secondary);cursor:pointer;transition:all .1s}}
.mode-btn:hover{{background:var(--color-background-tertiary)}}
.mode-btn.active{{background:var(--color-background-info);color:var(--color-text-info);border-color:var(--color-border-info)}}
.stars{{color:var(--color-text-warning);letter-spacing:.5px;font-size:9px}}

/* Modal Overlay */
.modal-overlay{{
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  background: rgba(0,0,0,0.85);
  backdrop-filter: blur(4px);
  z-index: 1000;
  display: none;
  align-items: center;
  justify-content: center;
  padding: 20px;
}}
.modal-content{{
  background: var(--color-background-secondary);
  border: 1px solid var(--color-border-primary);
  border-radius: 8px;
  width: 100%;
  max-width: 1000px;
  max-height: 85vh;
  position: relative;
  box-shadow: 0 10px 40px rgba(0,0,0,0.6);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  animation: modalPop 0.25s ease-out;
}}
@keyframes modalPop {{
  from {{ opacity: 0; transform: scale(0.95); }}
  to {{ opacity: 1; transform: scale(1); }}
}}
.modal-header{{
  padding: 12px 16px;
  border-bottom: 1px solid var(--color-border-tertiary);
  display: flex;
  justify-content: space-between;
  align-items: center;
  background: var(--color-background-tertiary);
}}
.modal-header h3{{
  font-size: 11px;
  text-transform: uppercase;
  color: var(--color-text-primary);
  margin: 0;
  letter-spacing: .05em;
}}
.modal-body{{
  padding: 16px;
  overflow-y: auto;
  flex: 1;
}}
.close-btn{{
  font-size: 20px;
  color: var(--color-text-secondary);
  cursor: pointer;
  line-height: 1;
  transition: color 0.1s;
}}
.close-btn:hover{{ color: var(--color-text-primary); }}
</style>
</head>
<body>
<div class="db">
  <div class="topbar">
    <h2>AZ_Trading Bot — Monitor</h2>
    <div style="display:flex;gap:8px;align-items:center">
      <span id="mode-pill" class="pill live glowing">LIVE TRADING</span>
      <span id="conn-pill" class="pill"></span>
    </div>
  </div>

  <!-- Mode selector -->
  <div class="mode-row">
    <button class="mode-btn" onclick="setMode('backtest',this)">Backtest</button>
    <button class="mode-btn" onclick="setMode('paper',this)">Paper trade</button>
    <button class="mode-btn active" onclick="setMode('live',this)">Live</button>
    <span style="font-size:11px;color:var(--color-text-tertiary)">Switch view — feeds real-time data when Live</span>
  </div>

  <!-- Metrics row -->
  <div class="metrics">
    <div class="card">
      <div class="label">Balance</div>
      <div class="val" id="balance">—</div>
      <div class="sub" id="balance-sub">—</div>
    </div>
    <div class="card">
      <div class="label">Equity</div>
      <div class="val" id="equity">—</div>
      <div class="sub" id="equity-sub">—</div>
    </div>
    <div class="card">
      <div class="label">Win rate</div>
      <div class="val green" id="winrate">—</div>
      <div class="sub gray" id="winrate-sub">—</div>
    </div>
    <div class="card">
      <div class="label">Profit factor</div>
      <div class="val green" id="pf">—</div>
      <div class="sub gray">last 30</div>
    </div>
    <div class="card">
      <div class="label">Max DD</div>
      <div class="val amber" id="dd">0.0%</div>
      <div class="sub gray">limit OK</div>
    </div>
    <div class="card">
      <div class="label">Open trades</div>
      <div class="val" id="opentrades">—</div>
      <div class="sub gray" id="opentrades-sub">—</div>
    </div>
  </div>

  <!-- Main Grid -->
  <div class="row2">
    <!-- Left: Daily P&L OR Equity Curve -->
    <div class="section" id="left-slot">
      <h3>
        <span id="left-header-text">Daily P&amp;L (pips)</span>
        <button class="equity-toggle-btn" id="left-toggle-btn" onclick="toggleLeftSlot()">Show Equity</button>
      </h3>
      
      <!-- Pips View -->
      <div id="pips-view">
        <canvas id="pipsChart" height="110"></canvas>
      </div>

      <!-- Equity Curve View (Hidden) -->
      <div id="equity-view" style="display:none;">
        <canvas id="eqChart" height="110"></canvas>
      </div>
    </div>
    
    <!-- Right: Detailed Status -->
    <div class="section" id="right-slot">
      <h3>Live Pair Status</h3>
      
      <!-- Detailed Table View -->
      <div id="status-view" style="overflow-x:auto;">
        <table id="pairStatusTable">
          <thead>
            <tr>
              <th>Symbol</th>
              <th>Price</th>
              <th>Trend</th>
              <th>News</th>
              <th>Signal</th>
              <th>Strength</th>
            </tr>
          </thead>
          <tbody id="pairStatusBody"></tbody>
        </table>
      </div>
    </div>
  </div>

  <!-- Tabs -->
  <div class="tabs">
    <button class="tab" onclick="showTab('trades',this)">Trade log</button>
    <button class="tab" onclick="showTab('signals',this)">Signal log</button>
    <button class="tab" onclick="showTab('controls',this)">Controls</button>
    <button class="tab" onclick="showTab('help',this)">How to Use</button>
  </div>

  <!-- Modal Overlay -->
  <div id="modal-overlay" class="modal-overlay" onclick="if(event.target===this) closeModal()">
    <div class="modal-content">
      <div class="modal-header">
        <h3 id="modal-title">Log / Settings</h3>
        <span class="close-btn" onclick="closeModal()">&times;</span>
      </div>
      <div class="modal-body">
        <!-- Trades tab -->
        <div id="tab-trades" style="display:none">
          <h3>Trade log</h3>
          <table>
            <tr><th>Symbol</th><th>Dir</th><th>Entry</th><th>SL</th><th>TP</th><th>Lot</th><th>P&amp;L pips</th><th>Status</th><th>Strength</th></tr>
            <tbody id="tradeBody"></tbody>
          </table>
        </div>

        <!-- Signal log tab -->
        <div id="tab-signals" style="display:none">
          <h3>Signal log</h3>
          <div id="signalLog"></div>
        </div>

        <!-- Controls tab -->
        <div id="tab-controls" style="display:none">
          <h3>Bot controls</h3>
          <table style="margin-bottom:14px">
            <tr><th>Parameter</th><th>Current value</th><th>Description</th></tr>
            <tr><td>Risk per trade</td><td><span class="green">1.0%</span></td><td style="color:var(--color-text-secondary)">of account balance</td></tr>
            <tr><td>Max daily loss</td><td><span class="amber">3.0%</span></td><td style="color:var(--color-text-secondary)">kill switch triggers</td></tr>
            <tr><td>Max open trades</td><td>3</td><td style="color:var(--color-text-secondary)">concurrent positions</td></tr>
            <tr><td>Min signal strength</td><td>3 / 5</td><td style="color:var(--color-text-secondary)">BOS + OB + rejection</td></tr>
            <tr><td>Session filter</td><td><span class="green">ON</span></td><td style="color:var(--color-text-secondary)">07:00–20:00 UTC only</td></tr>
            <tr><td>ATR SL multiplier</td><td>1.5×</td><td style="color:var(--color-text-secondary)">stop loss distance</td></tr>
            <tr><td>TP2 reward:risk</td><td>3.0×</td><td style="color:var(--color-text-secondary)">main take profit</td></tr>
            <tr><td>Kill switch</td><td><span class="green">ARMED</span></td><td style="color:var(--color-text-secondary)">triggers at 10% drawdown</td></tr>
          </table>
          <div class="ctrl-row">
            <button class="btn primary" onclick="ctrlAction('scan')">Force scan now</button>
            <button class="btn" onclick="ctrlAction('close')">Close all positions</button>
            <button class="btn" onclick="ctrlAction('pause')">Pause bot</button>
            <button class="btn danger" onclick="ctrlAction('kill')">Trigger kill switch</button>
          </div>
          <div id="ctrlMsg" style="margin-top:12px;font-size:12px;color:var(--color-text-secondary)"></div>
        </div>

        <!-- Help tab (How to Use & FAQ) -->
        <div id="tab-help" style="display:none">
          <div class="faq-box" style="border:1px solid var(--color-border-tertiary);padding:8px;border-radius:6px;background:var(--color-background-primary);margin-bottom:8px">
            <h4 style="font-size:10px;margin-bottom:6px">How to Use the Bot</h4>
            <p style="opacity:.7;line-height:1.4">1. Ensure MT5 is connected and the Live/Paper pill is glowing.<br>
               2. Monitor Live Pair Status for high-strength signals (4-5 stars).<br>
               3. Use settings for manual overrides.</p>
          </div>
          <div class="faq-box" style="border:1px solid var(--color-border-tertiary);padding:8px;border-radius:6px;background:var(--color-background-primary)">
            <h4 style="font-size:10px;margin-bottom:6px">FAQ</h4>
            <p style="opacity:.7;line-height:1.4"><b>Q: Why is my pair BLOCKED?</b><br>
               A: High-impact economic news.<br><br>
               <b>Q: What are the dots?</b><br>
               A: Green=Active, Amber=Watching.</p>
          </div>
        </div>
      </div>
    </div>
  </div>

  </div>
</div>

<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<script>
// ── injected server data ──────────────────────────────────────────────────────
const D = {page_data};
if(D.theme === 'light') document.body.classList.add('light-theme');
else if(D.theme === 'dark') document.body.classList.add('dark-theme');

// ── populate metrics ──────────────────────────────────────────────────────────
function fmt(n){{return '$'+Number(n).toLocaleString(undefined,{{minimumFractionDigits:2,maximumFractionDigits:2}})}}
document.getElementById('balance').textContent = fmt(D.balance);
const pSign = D.profit >= 0 ? '+' : '';
document.getElementById('balance-sub').innerHTML =
  `<span class="${{D.profit>=0?'green':'red'}}">${{pSign}}${{Math.round(D.profit)}} open P&L</span>`;
document.getElementById('equity').textContent = fmt(D.equity);
document.getElementById('equity-sub').innerHTML =
  `<span class="${{D.profit>=0?'green':'red'}}">${{pSign}}${{Math.round(D.profit)}} P&L</span>`;
document.getElementById('winrate').textContent = D.winrate + '%';
document.getElementById('winrate-sub').textContent =
  (D.trades ? D.trades.length : 0) + ' trades';
document.getElementById('pf').textContent = D.pf;
document.getElementById('opentrades').textContent = D.open_count + ' / 3';
document.getElementById('opentrades-sub').textContent =
  D.slot_free + ' slot' + (D.slot_free!==1?'s':'') + ' free';

// ── connection pill ───────────────────────────────────────────────────────────
const cp = document.getElementById('conn-pill');
if(D.connected){{
    cp.className='pill live glowing';
    cp.textContent='MT5 ONLINE';
}}
else{{
    cp.className='pill disconnected';
    cp.textContent='MT5 OFFLINE';
}}

// ── controls ──────────────────────────────────────────────────────────────────
function ctrlAction(act){{
  const msg = document.getElementById('ctrlMsg');
  if(act==='scan') msg.textContent = 'Force scan command sent...';
  if(act==='close') msg.textContent = 'Close all command sent...';
  if(act==='pause') msg.textContent = 'Pause/Resume command sent...';
  if(act==='kill') msg.textContent = 'Kill switch reset command sent...';
}}

// ── Left Slot Toggle ──────────────────────────────────────────────────────────
function toggleLeftSlot(){{
  const pv = document.getElementById('pips-view');
  const ev = document.getElementById('equity-view');
  const hdr = document.getElementById('left-header-text');
  const btn = document.getElementById('left-toggle-btn');
  
  if(pv.style.display==='none'){{
    pv.style.display='block';
    ev.style.display='none';
    hdr.textContent='Daily P&L (pips)';
    btn.textContent='Show Equity';
  }} else {{
    pv.style.display='none';
    ev.style.display='block';
    hdr.textContent='Equity Curve';
    btn.textContent='Show Pips';
  }}
}}

// ── Pair Status Table ─────────────────────────────────────────────────────────
function buildPairStatusTable(){{
  const tb = document.getElementById('pairStatusBody');
  tb.innerHTML = '';

  D.pairs.forEach(p => {{
    const row = document.createElement('tr');
    const dot = p.signal==='active'?'active':p.signal==='watching'?'watching':'none';
    const priceCol = p.signal==='active'?'var(--color-text-success)':
                     p.signal==='watching'?'var(--color-text-warning)':'var(--color-text-primary)';
    
    const trend = p.mtf || 'N/A';
    const trendCol = trend.includes('UP') ? 'green' : trend.includes('DOWN') ? 'red' : 'gray';
    
    const news = p.news || 'CLEAR';
    const newsCol = news === 'BLOCKED' ? 'red' : 'green';

    const stars = parseInt(p.str) || (p.sig?.includes('strength') ? parseInt(p.sig.split('strength ')[1]) : 0);

    row.innerHTML = `
      <td style="font-weight:600;">${{p.sym.replace('m','')}}</td>
      <td style="color:${{priceCol}}; font-family:var(--font-mono); font-size:10px;">${{p.price}}</td>
      <td class="${{trendCol}}">${{trend}}</td>
      <td class="${{newsCol}}" style="font-size:9px; font-weight:700;">${{news}}</td>
      <td><span class="sig-dot ${{dot}}" style="margin-right:4px;"></span>${{p.sig.split(' · ')[0]}}</td>
      <td class="stars">${{stars > 0 ? '★'.repeat(stars) : '—'}}</td>
    `;
    tb.appendChild(row);
  }});
}}

// tab switching ─────────────────────────────────────────────────────────────
const TABS=['trades','signals','controls','help'];
function showTab(name,btn){{
  const overlay = document.getElementById('modal-overlay');
  const title = document.getElementById('modal-title');
  
  TABS.forEach(t=>{{
    document.getElementById('tab-'+t).style.display=t===name?'block':'none';
  }});
  
  if(name==='trades') title.textContent = 'Recent Trade Activity';
  else if(name==='signals') title.textContent = 'Strategy Signal Log';
  else if(name==='controls') title.textContent = 'Bot Operation Controls';
  else if(name==='help') title.textContent = 'Help & FAQ';
  
  overlay.style.display = 'flex';
  document.body.style.overflow = 'hidden'; // prevent background scroll
}}

function closeModal(){{
  document.getElementById('modal-overlay').style.display='none';
  document.body.style.overflow = '';
}}

// ── mode ──────────────────────────────────────────────────────────────────────
function setMode(m,btn){{
  document.querySelectorAll('.mode-btn').forEach(b=>b.classList.remove('active'));
  if(btn)btn.classList.add('active');
  const pill=document.getElementById('mode-pill');
  if(m==='live'){{
    pill.className='pill live glowing';
    pill.textContent='LIVE TRADING';
  }}
  else if(m==='paper'){{
    pill.className='pill paper';
    pill.textContent='PAPER TRADING';
  }}
  else{{
    pill.className='pill off';
    pill.textContent='BACKTEST MODE';
  }}
  // If user clicks live, we would ideally reload to ensure live data
  if(m==='live'){{
    // Small delay to show button active then trigger refresh via Streamlit if desired
    // For now we just keep the UI feedback snappy
  }}
}}

// ── charts ────────────────────────────────────────────────────────────────────
function initCharts(){{
  const isLight = document.body.classList.contains('light-theme');
  const tc=isLight?'#5F5E5A':'#888780';
  const gc=isLight?'rgba(0,0,0,0.05)':'rgba(255,255,255,0.05)';
  const eq=D.eq_curve;
  new Chart(document.getElementById('eqChart'),{{
    type:'line',
    data:{{labels:eq.map((_,i)=>'D'+(i+1)),datasets:[{{
      data:eq,borderColor:'#1D9E75',borderWidth:1.5,pointRadius:0,fill:true,
      backgroundColor:!isLight?'rgba(29,158,117,0.07)':'rgba(29,158,117,0.05)',tension:0.4
    }}]}},
    options:{{responsive:true,maintainAspectRatio:false,animation:false,plugins:{{legend:{{display:false}}}},
      scales:{{
        x:{{ticks:{{color:tc,font:{{size:9}}}},grid:{{color:gc}}}},
        y:{{ticks:{{color:tc,font:{{size:9}},callback:v=>'$'+v.toLocaleString()}},grid:{{color:gc}}}}
      }}
    }}
  }});
}}

buildPairStatusTable();
buildTrades();
buildSignals();
setTimeout(initCharts,120);
</script>
</body>
</html>"""

# ─────────────────────────────────────────────────────────────────────────────
# Render
# ─────────────────────────────────────────────────────────────────────────────

# Instead of one big component, we split the UI to allow Streamlit native controls
# The "Monitor" (Charts, Metrics, Logs) stays in the custom HTML
# The "Settings" (Toggles, Inputs) moves to Streamlit native widgets

# Removed redundant st.title since the topbar handles it.
# st.title("AZ_Trading Bot — Dashboard")

# Top Metrics (Custom HTML) - Enable scrolling to prevent mobile overlap
components.html(HTML.replace('height=1400', 'height=800'), height=580, scrolling=True)

# Settings & Control Panel (Native Streamlit)
with st.expander("⚙️ Bot Settings", expanded=False):
    ov = load_overrides()
    
    # Grid layout for settings
    c1, c2 = st.columns(2)

    with c1:
        st.subheader("🛡️ Risk Controls")
        r_mode = st.radio("Risk Mode", ["🤖 AI", "✍️ Manual"], 
                          index=0 if ov.get("risk_limits", {}).get("mode") != "manual" else 1,
                          key="r_mode_toggle", horizontal=True)
        is_r_manual = (r_mode == "✍️ Manual")
        
        current_risk = st.number_input("Risk/Trade (%)", 0.05, 5.0, 
                                       value=float(ov.get("risk_limits", {}).get("risk_pct", config.RISK_PCT)) * 100.0,
                                       step=0.05, disabled=not is_r_manual)
        
        current_max_loss = st.number_input("Max Day Loss (%)", 1.0, 15.0, 
                                           value=float(ov.get("risk_limits", {}).get("max_daily_loss_pct", config.MAX_DAILY_LOSS_PCT)) * 100.0,
                                           step=0.5, disabled=not is_r_manual)
        
        current_max_trades = st.number_input("Max Open Trades", 1, 10, 
                                             value=int(ov.get("risk_limits", {}).get("max_open_trades", config.MAX_OPEN_TRADES)),
                                             disabled=not is_r_manual)

    with c2:
        st.subheader("🎯 Strategy Controls")
        s_mode = st.radio("Strat Mode", ["🤖 AI", "✍️ Manual"], 
                          index=0 if ov.get("strategy_targets", {}).get("mode") != "manual" else 1,
                          key="s_mode_toggle", horizontal=True)
        is_s_manual = (s_mode == "✍️ Manual")
        
        current_atr = st.number_input("ATR SL Mult", 1.0, 5.0, 
                                      value=float(ov.get("strategy_targets", {}).get("atr_sl_mult", config.ATR_SL_MULT)),
                                      step=0.1, disabled=not is_s_manual)
        
        current_tp2 = st.number_input("TP2 R:R", 2.0, 10.0, 
                                      value=float(ov.get("strategy_targets", {}).get("rr_tp2", config.RR_TP2)),
                                      step=0.5, disabled=not is_s_manual)

    # Full-width Slider for Signal Strength
    st.divider()
    current_min_str = st.slider("Min Signal Strength", 1, 5, 
                                value=int(ov.get("strategy_targets", {}).get("min_signal_strength", config.MIN_SIGNAL_STRENGTH)),
                                disabled=not is_s_manual)

    # Hidden/Legacy but needed for the script logic to not break
    current_tp1 = ov.get("strategy_targets", {}).get("rr_tp1", config.RR_TP1)

# Prepare initial new_ov from inputs
new_ov = {
    "risk_limits": {
        "mode": "manual" if is_r_manual else "ai",
        "risk_pct": current_risk / 100.0,
        "max_daily_loss_pct": current_max_loss / 100.0,
        "max_open_trades": current_max_trades
    },
    "strategy_targets": {
        "mode": "manual" if is_s_manual else "ai",
        "atr_sl_mult": current_atr,
        "rr_tp1": current_tp1,
        "rr_tp2": current_tp2,
        "min_signal_strength": current_min_str
    },
    "paused": ov.get("paused", False),
    "last_force_scan": ov.get("last_force_scan"),
    "reset_kill": ov.get("reset_kill", False),
    "close_all": ov.get("close_all", False)
}

# Action Buttons
st.subheader("🚀 Operational Actions")
bcol1, bcol2, bcol3, bcol4 = st.columns(4)

with bcol1:
    if st.button("🔄 Force Market Scan", use_container_width=True):
        new_ov["last_force_scan"] = datetime.now(timezone.utc).isoformat()
        save_overrides(new_ov)
        st.info("Scan signal sent.")

with bcol2:
    if st.button("▶️ Resume Bot" if new_ov["paused"] else "⏸️ Pause Bot", use_container_width=True):
         new_ov["paused"] = not new_ov["paused"]
         save_overrides(new_ov)
         st.rerun()

with bcol3:
    if st.button("♻️ Reset Kill Switch", use_container_width=True):
        new_ov["reset_kill"] = True
        save_overrides(new_ov)
        st.success("Kill switch reset signal sent.")

with bcol4:
    if st.button("🚨 CLOSE ALL", type="primary", use_container_width=True):
        new_ov["close_all"] = True
        save_overrides(new_ov)
        st.error("EMERGENCY: Close all signal sent.")

# Settings saved toast logic
if new_ov != ov:
    save_overrides(new_ov)
    st.toast("Settings saved!", icon="💾")

# Footer (Separated for positioning)
FOOTER_HTML = f"""
<!DOCTYPE html>
<html>
<head>
<style>
:root{{
  --color-background-primary:#0f1117;
  --color-background-secondary:#1a1d27;
  --color-text-primary:#e8e7e3;
  --color-text-secondary:#888780;
  --color-text-info:#5082ff;
  --color-border-tertiary:#2a2d3e;
  --color-border-info:rgba(80,130,255,0.15);
  --color-background-info:rgba(80,130,255,0.15);
}}
body {{
  background: var(--color-background-primary);
  color: var(--color-text-secondary);
  font-family: sans-serif;
  padding-bottom: 20px;
}}
.footer{{
  padding: 15px 10px;
  border-top: 1px solid var(--color-border-tertiary);
  text-align: center;
  font-size: 10px;
  max-width: 1100px;
  margin: 0 auto;
}}
.footer-grid{{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 15px;
  text-align: left;
  margin-bottom: 10px;
}}
.footer-col h4{{
  font-size: 9px;
  text-transform: uppercase;
  color: var(--color-text-primary);
  margin-bottom: 6px;
  letter-spacing: .05em;
}}
.footer-col a{{
  color: var(--color-text-secondary);
  text-decoration: none;
  display: block;
  margin-bottom: 3px;
}}
.contact-form{{
  display: flex;
  flex-direction: column;
  gap: 5px;
}}
.contact-form input, .contact-form textarea{{
  background: var(--color-background-primary);
  border: 1px solid var(--color-border-tertiary);
  border-radius: 4px;
  padding: 4px 6px;
  color: var(--color-text-primary);
  font-size: 10px;
  outline: none;
}}
.contact-form textarea{{
  height: 40px;
  resize: none;
}}
.contact-form button{{
  background: var(--color-background-info);
  color: var(--color-text-info);
  border: 1px solid var(--color-border-info);
  padding: 4px;
  border-radius: 4px;
  cursor: pointer;
  font-size: 9px;
  font-weight: 600;
}}
.copyright{{
  opacity: .5;
  font-size: 9px;
  margin-top: 10px;
}}
</style>
</head>
<body>
  <footer class="footer">
    <div class="footer-grid">
      <div class="footer-col">
        <h4>About</h4>
        <p>AZ_Trading Bot Premium Suite designed for algorithmic efficiency and risk-managed execution.</p>
        <p class="copyright">© AZintech 2026</p>
      </div>
      <div class="footer-col">
        <h4>Contact Me</h4>
        <div class="contact-form">
          <input type="text" value="Azin.concept@gmail.com" readonly style="opacity:.6">
          <textarea id="contact-msg" placeholder="Tell me what you need..."></textarea>
          <button onclick="sendMail()">Send Email</button>
        </div>
      </div>
      <div class="footer-col" style="text-align: right;">
        <h4>Premium Suite</h4>
        <p style="font-size: 8px; opacity: 0.6; line-height: 1.2;">Version 2.4.0-stable<br>Build: 20260319</p>
      </div>
    </div>
  </footer>
  <style>
    {get_theme_css(st.session_state.theme)}
    body {{ background: var(--color-background-primary) !important; }}
  </style>
  <script>
    function sendMail(){{
      const msg = document.getElementById('contact-msg').value;
      const sub = encodeURIComponent('Bot Dashboard Message');
      const body = encodeURIComponent(msg);
      window.parent.location.href = `mailto:Azin.concept@gmail.com?subject=${{sub}}&body=${{body}}`;
    }}
  </script>
</body>
</html>
"""

components.html(FOOTER_HTML, height=200)

# Sidebar auto-refresh & Theme Selector
with st.sidebar:
    st.markdown("### 🎨 Theme")
    theme_choice = st.radio("Mode", ["Dark", "Light"], 
                            index=0 if st.session_state.theme == "dark" else 1,
                            key="theme_selector")
    if theme_choice.lower() != st.session_state.theme:
        st.session_state.theme = theme_choice.lower()
        st.rerun()

    st.markdown("### 📈 Auto Refresh")
    if st.button("🔄 Manual Refresh"):
        st.rerun()

# Floating Theme Toggle (Fixed Position at bottom right)
# We style a Streamlit button to look like it's in the footer
st.markdown(f"""
    <style>
        /* Target the div containing the floating button */
        .floating-theme-toggle {{
            position: fixed;
            bottom: 25px;
            right: 25px;
            z-index: 9999;
            background: var(--color-background-secondary);
            border: 1px solid var(--color-border-tertiary);
            border-radius: 50px;
            padding: 2px 12px;
            box-shadow: 0 4px 15px rgba(0,0,0,0.3);
            display: flex;
            align-items: center;
            gap: 8px;
            transition: all 0.2s;
        }}
        .floating-theme-toggle:hover {{
            transform: translateY(-2px);
            border-color: var(--color-text-info);
        }}
        /* Use a custom style to make the Streamlit button inside look invisible but clickable */
        .floating-theme-toggle button {{
            background: transparent !important;
            border: none !important;
            color: var(--color-text-primary) !important;
            font-size: 11px !important;
            font-weight: 600 !important;
            padding: 6px 0 !important;
            box-shadow: none !important;
        }}
    </style>
    <div class="floating-theme-toggle">
        <span style="font-size: 14px;">{ '🌙' if st.session_state.theme == 'dark' else '☀️' }</span>
    </div>
""", unsafe_allow_html=True)

# Add the button in a container that we will position
with st.container():
    # We use a custom class for the container
    st.markdown('<div class="floating-theme-toggle-container" style="position: fixed; bottom: 25px; right: 25px; z-index: 10000;">', unsafe_allow_html=True)
    if st.button(f"{'Switch to Light' if st.session_state.theme == 'dark' else 'Switch to Dark'}", key="floating_theme_btn"):
        st.session_state.theme = "light" if st.session_state.theme == "dark" else "dark"
        st.rerun()
    st.markdown('</div>', unsafe_allow_html=True)

