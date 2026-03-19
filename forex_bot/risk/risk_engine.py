import MetaTrader5 as mt5
import json
import os
from datetime import datetime, timezone, date
from dataclasses import dataclass, asdict
from typing import Optional

from risk.position_sizer import calculate_lot_size, calculate_sl_tp, SizeResult
from monitoring.logger import logger


# ── Symbol correlation groups ─────────────────────────────────────────────────
# Pairs in the same group move together — limit exposure per group

CORRELATION_GROUPS = {
    'usd_major': {
        'EURUSD','EURUSDm','GBPUSD','GBPUSDm',
        'AUDUSD','AUDUSDm','NZDUSD','NZDUSDm',
    },
    'usd_inverse': {
        'USDCAD','USDCADm','USDCHF','USDCHFm',
        'USDJPY','USDJPYm',
    },
    'jpy_cross': {
        'GBPJPY','GBPJPYm','EURJPY','EURJPYm',
        'AUDJPY','AUDJPYm','CADJPY','CADJPYm',
    },
    'gold': {
        'XAUUSD','XAUUSDm','XAGUSD','XAGUSDm',
    },
}

# Gold-specific overrides — it behaves very differently from Forex pairs
GOLD_SYMBOLS = {'XAUUSD', 'XAUUSDm', 'XAGUSD', 'XAGUSDm'}

GOLD_PARAMS = {
    'atr_sl_mult':   2.0,    # wider stop for Gold noise
    'rr_tp2':        2.5,    # closer TP — Gold reverses faster
    'max_sl_pips':   300.0,  # Gold pips are $0.10 each, not $10
    'risk_pct_mult': 0.5,    # half the normal risk on Gold
}


@dataclass
class TradeApproval:
    approved:    bool
    reason:      str
    lot_size:    float = 0.0
    risk_usd:    float = 0.0
    sl_price:    float = 0.0
    tp1_price:   float = 0.0
    tp2_price:   float = 0.0
    sl_pips:     float = 0.0
    balance:     float = 0.0


class RiskEngine:

    STATE_FILE     = 'risk_state.json'
    OVERRIDES_FILE = 'settings_override.json'

    def __init__(
        self,
        risk_pct:                float = 0.01,
        max_daily_loss_pct:      float = 0.03,
        max_open_trades:         int   = 3,
        max_per_correlation_grp: int   = 2,
        kill_switch_dd_pct:      float = 0.10,
        atr_sl_mult:             float = 1.5,
        rr_tp1:                  float = 1.5,
        rr_tp2:                  float = 3.0,
        magic:                   int   = 20250101,
    ):
        self.risk_pct            = risk_pct
        self.max_daily_loss_pct  = max_daily_loss_pct
        self.max_open_trades     = max_open_trades
        self.max_per_group       = max_per_correlation_grp
        self.kill_dd             = kill_switch_dd_pct
        self.atr_sl_mult         = atr_sl_mult
        self.rr_tp1              = rr_tp1
        self.rr_tp2              = rr_tp2
        self.magic               = magic

        self._killed     = False
        self._paused     = False
        self._day_start_balance: Optional[float] = None
        self._today:     Optional[date]  = None
        self._load_state()
        self._load_overrides()

    # ── Public API ─────────────────────────────────────────────────────────────

    def approve_trade(
        self,
        symbol:        str,
        atr:           float,
        current_price: float,
        direction:     str = 'SHORT',
    ) -> TradeApproval:
        """
        Main entry point. Returns TradeApproval with lot size and
        SL/TP prices, or an unapproved result with the reason blocked.
        """
        # Refresh account state from MT5
        acct = mt5.account_info()
        if acct is None:
            return TradeApproval(False, 'MT5 account info unavailable')

        balance = acct.balance
        equity  = acct.equity
        self._refresh_day(balance)
        self._load_overrides() # Check for late-breaking manual overrides

        # --- Gate 1: Kill switch ---
        if self._killed:
            return TradeApproval(False, 'Kill switch active — bot halted')

        drawdown_pct = (self._day_start_balance - equity) / self._day_start_balance
        if drawdown_pct >= self.kill_dd:
            self._killed = True
            self._save_state()
            msg = f'KILL SWITCH TRIGGERED — equity drawdown {drawdown_pct*100:.1f}%'
            logger.critical(msg)
            return TradeApproval(False, msg)

        # --- Gate 2: Manual pause ---
        if self._paused:
            return TradeApproval(False, 'Bot manually paused')

        # --- Gate 3: Daily loss cap ---
        daily_loss = self._day_start_balance - balance
        if daily_loss > 0:
            daily_loss_pct = daily_loss / self._day_start_balance
            if daily_loss_pct >= self.max_daily_loss_pct:
                msg = (f'Daily loss cap hit: '
                       f'-${daily_loss:.2f} ({daily_loss_pct*100:.1f}%)')
                logger.warning(msg)
                return TradeApproval(False, msg)

        # --- Gate 4: Open trade count ---
        open_pos = mt5.positions_get() or []
        our_pos  = [p for p in open_pos if p.magic == self.magic]
        if len(our_pos) >= self.max_open_trades:
            return TradeApproval(
                False,
                f'Max open trades reached ({len(our_pos)}/{self.max_open_trades})'
            )

        # --- Manual Overrides (Risk & Strategy) ---
        # Note: self._load_overrides() was called at start of approve_trade
        r_mode = self._overrides.get('risk_limits', {}).get('mode', 'ai')
        s_mode = self._overrides.get('strategy_targets', {}).get('mode', 'ai')

        risk_pct    = self.risk_pct
        max_daily   = self.max_daily_loss_pct
        max_open    = self.max_open_trades

        atr_mult    = self.atr_sl_mult
        tp1_rr      = self.rr_tp1
        tp2_rr      = self.rr_tp2
        min_str     = 3 # Default if not in config

        if r_mode == 'manual':
            ov = self._overrides['risk_limits']
            risk_pct  = ov.get('risk_pct', risk_pct)
            max_daily = ov.get('max_daily_loss_pct', max_daily)
            max_open  = ov.get('max_open_trades', max_open)

        if s_mode == 'manual':
            ov = self._overrides['strategy_targets']
            atr_mult = ov.get('atr_sl_mult', atr_mult)
            tp1_rr   = ov.get('rr_tp1', tp1_rr)
            tp2_rr   = ov.get('rr_tp2', tp2_rr)
            min_str  = ov.get('min_signal_strength', min_str)

        # Re-check open trades against potentially new manual limit
        if len(our_pos) >= max_open:
            return TradeApproval(False, f'Max open trades reached ({len(our_pos)}/{max_open})')

        # Re-check daily loss against potentially new manual limit
        if daily_loss > 0:
            daily_loss_pct = daily_loss / self._day_start_balance
            if daily_loss_pct >= max_daily:
                return TradeApproval(False, f'Daily loss cap hit ({daily_loss_pct*100:.1f}%)')

        # --- Gate 5: Correlation guard ---
        group     = self._get_group(symbol)
        grp_count = sum(1 for p in our_pos
                        if self._get_group(p.symbol) == group)
        if grp_count >= self.max_per_group:
            return TradeApproval(
                False,
                f'Correlation limit: {grp_count} {group} trades already open'
            )

        # --- Position sizing ---
        is_gold = symbol in GOLD_SYMBOLS
        eff_risk = (risk_pct * GOLD_PARAMS['risk_pct_mult']
                    if is_gold else risk_pct)
        eff_sl_mult = (GOLD_PARAMS['atr_sl_mult']
                       if is_gold else atr_mult)
        eff_tp2 = (GOLD_PARAMS['rr_tp2'] if is_gold else tp2_rr)
        max_sl  = (GOLD_PARAMS['max_sl_pips'] if is_gold else 150.0)

        levels = calculate_sl_tp(
            entry_price = current_price,
            atr         = atr,
            direction   = direction,
            symbol      = symbol,
            atr_sl_mult = eff_sl_mult,
            rr_tp1      = self.rr_tp1,
            rr_tp2      = eff_tp2,
        )

        size: SizeResult = calculate_lot_size(
            symbol            = symbol,
            account_balance   = balance,
            risk_pct          = eff_risk,
            sl_distance_price = levels['sl_dist'],
            max_sl_pips       = max_sl,
        )

        if not size.approved:
            return TradeApproval(False, f'Sizing blocked: {size.reason}')

        logger.info(
            f'Trade APPROVED: {symbol} {direction} | '
            f'Lot: {size.lot_size} | Risk: ${size.risk_usd} | '
            f'SL: {levels["sl"]} ({levels["sl_pips"]} pips) | '
            f'TP2: {levels["tp2"]}'
        )

        return TradeApproval(
            approved  = True,
            reason    = 'All gates passed',
            lot_size  = size.lot_size,
            risk_usd  = size.risk_usd,
            sl_price  = levels['sl'],
            tp1_price = levels['tp1'],
            tp2_price = levels['tp2'],
            sl_pips   = levels['sl_pips'],
            balance   = balance,
        )

    def pause(self):
        self._paused = True
        self._save_state()
        logger.warning('Risk engine PAUSED by operator')

    def resume(self):
        self._paused = False
        self._save_state()
        logger.info('Risk engine RESUMED')

    def reset_kill_switch(self):
        """Only call this manually after reviewing the account situation."""
        self._killed = False
        self._save_state()
        logger.warning('Kill switch RESET by operator — monitor closely')

    def status(self) -> dict:
        acct = mt5.account_info()
        open_pos = mt5.positions_get() or []
        our_pos  = [p for p in open_pos if p.magic == self.magic]
        daily_loss = ((self._day_start_balance - acct.balance)
                      if acct and self._day_start_balance else 0)
        return {
            'killed':           self._killed,
            'paused':           self._paused,
            'balance':          acct.balance    if acct else 0,
            'equity':           acct.equity     if acct else 0,
            'open_trades':      len(our_pos),
            'max_open_trades':  self.max_open_trades,
            'day_start_balance':self._day_start_balance,
            'daily_loss_usd':   round(daily_loss, 2),
            'daily_loss_pct':   round(daily_loss / self._day_start_balance * 100, 2)
                                if self._day_start_balance else 0,
            'daily_loss_cap':   round(self.max_daily_loss_pct * 100, 1),
            'kill_dd_pct':      round(self.kill_dd * 100, 1),
        }

    # ── Internal helpers ───────────────────────────────────────────────────────

    def _get_group(self, symbol: str) -> str:
        s = symbol.replace('m', '').replace('.', '')
        for grp, members in CORRELATION_GROUPS.items():
            if s in members or symbol in members:
                return grp
        return 'other'

    def _refresh_day(self, balance: float):
        today = date.today()
        if self._today != today:
            self._today             = today
            self._day_start_balance = balance
            self._save_state()
            logger.info(f'New trading day. Start balance: ${balance:,.2f}')

    def _save_state(self):
        state = {
            'killed':            self._killed,
            'paused':            self._paused,
            'day_start_balance': self._day_start_balance,
            'today':             str(self._today),
        }
        try:
            with open(self.STATE_FILE, 'w') as f:
                json.dump(state, f)
        except Exception:
            pass

    def _load_state(self):
        if not os.path.exists(self.STATE_FILE):
            return
        try:
            with open(self.STATE_FILE) as f:
                state = json.load(f)
            self._killed            = state.get('killed', False)
            self._paused            = state.get('paused', False)
            self._day_start_balance = state.get('day_start_balance')
            saved_day               = state.get('today')
            self._today = (date.fromisoformat(saved_day)
                           if saved_day else None)
            if self._killed:
                logger.warning('Risk engine loaded with kill switch ACTIVE')
        except Exception:
            pass

    def _load_overrides(self):
        self._overrides = {}
        if not os.path.exists(self.OVERRIDES_FILE):
            return
        try:
            with open(self.OVERRIDES_FILE) as f:
                self._overrides = json.load(f)
        except Exception:
            pass
