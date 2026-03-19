"""
monitoring/analytics.py — Performance analytics module (Prompt 17).

Reads from forex_bot.db and computes:
  - Win rate, avg RR, max drawdown, expectancy
  - Breakdowns by symbol, session, setup_type
  - Chart output (matplotlib PNGs)

Usage:
    from monitoring.analytics import PerformanceAnalytics
    pa = PerformanceAnalytics()
    summary = pa.summary()
    pa.plot_equity_curve(save_path='logs/equity_curve.png')
"""

import os
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

try:
    import pandas as pd
    import numpy as np
    PANDAS_OK = True
except ImportError:
    PANDAS_OK = False

try:
    import matplotlib
    matplotlib.use('Agg')  # non-interactive backend
    import matplotlib.pyplot as plt
    MPL_OK = True
except ImportError:
    MPL_OK = False


class PerformanceAnalytics:
    """
    Analytics engine that reads directly from the SQLite database
    via SQLAlchemy and computes performance metrics.
    """

    def __init__(self, db_path: str | None = None):
        from config import config
        self.db_path = db_path or config.DB_PATH
        self._trades_df: 'pd.DataFrame | None' = None
        self._signals_df: 'pd.DataFrame | None' = None

    # ── Data loading ──────────────────────────────────────────────────────────

    def _load(self) -> None:
        """Load trades and signals from DB into DataFrames."""
        if not PANDAS_OK:
            raise ImportError('pandas is required for analytics')

        try:
            import sqlalchemy
            engine = sqlalchemy.create_engine(
                f'sqlite:///{self.db_path}',
                connect_args={'check_same_thread': False}
            )
            self._trades_df  = pd.read_sql('SELECT * FROM trades',  engine)
            self._signals_df = pd.read_sql('SELECT * FROM signals', engine)
        except Exception as e:
            logger.error(f'Analytics: failed to load DB — {e}')
            self._trades_df  = pd.DataFrame()
            self._signals_df = pd.DataFrame()

    @property
    def trades(self) -> 'pd.DataFrame':
        if self._trades_df is None:
            self._load()
        return self._trades_df

    @property
    def closed_trades(self) -> 'pd.DataFrame':
        df = self.trades
        return df[df['status'].isin(['win', 'loss', 'be'])]

    # ── Core metrics ──────────────────────────────────────────────────────────

    def summary(self) -> dict:
        """Returns the top-level performance summary dict."""
        ct  = self.closed_trades
        total = len(ct)
        if total == 0:
            return {'total_trades': 0, 'message': 'No closed trades in database'}

        wins   = ct[ct['pnl_usd'] > 0]
        losses = ct[ct['pnl_usd'] <= 0]

        avg_win  = wins['pnl_usd'].mean()   if len(wins) else 0
        avg_loss = losses['pnl_usd'].mean() if len(losses) else 0
        expectancy = (len(wins) / total * avg_win) + (len(losses) / total * avg_loss)

        gross_win  = wins['pnl_usd'].sum()
        gross_loss = abs(losses['pnl_usd'].sum())
        profit_factor = (gross_win / gross_loss) if gross_loss > 0 else float('inf')

        # Max drawdown
        equity_curve = ct['pnl_usd'].cumsum()
        rolling_max  = equity_curve.cummax()
        drawdown     = equity_curve - rolling_max
        max_dd_usd   = abs(drawdown.min()) if len(drawdown) else 0.0

        return {
            'total_trades':   total,
            'wins':           len(wins),
            'losses':         len(losses),
            'win_rate_pct':   round(len(wins) / total * 100, 1),
            'avg_win_usd':    round(avg_win, 2),
            'avg_loss_usd':   round(avg_loss, 2),
            'avg_rr':         round(abs(avg_win / avg_loss), 2) if avg_loss != 0 else 0,
            'expectancy_usd': round(expectancy, 2),
            'profit_factor':  round(profit_factor, 2),
            'net_pnl_usd':    round(ct['pnl_usd'].sum(), 2),
            'net_pnl_pips':   round(ct['pnl_pips'].sum(), 1) if 'pnl_pips' in ct else 0,
            'max_drawdown_usd': round(max_dd_usd, 2),
        }

    def by_symbol(self) -> dict:
        """Win rate and net PnL broken down per symbol."""
        ct = self.closed_trades
        if ct.empty:
            return {}
        out = {}
        for sym, grp in ct.groupby('symbol'):
            wins = grp[grp['pnl_usd'] > 0]
            out[sym] = {
                'trades':      len(grp),
                'win_rate':    round(len(wins) / len(grp) * 100, 1),
                'net_pnl_usd': round(grp['pnl_usd'].sum(), 2),
            }
        return out

    def by_session(self) -> dict:
        """Breakdown by session tag (if session column exists)."""
        ct = self.closed_trades
        if ct.empty or 'session' not in ct.columns:
            return {}
        out = {}
        for sess, grp in ct.groupby('session'):
            wins = grp[grp['pnl_usd'] > 0]
            out[sess] = {
                'trades':      len(grp),
                'win_rate':    round(len(wins) / len(grp) * 100, 1),
                'net_pnl_usd': round(grp['pnl_usd'].sum(), 2),
            }
        return out

    def by_setup_type(self) -> dict:
        """Breakdown by setup type from signals table."""
        if not PANDAS_OK:
            return {}
        if self._signals_df is None:
            self._load()
        sf = self._signals_df
        if sf.empty or 'setup_type' not in sf.columns:
            return {}
        out = {}
        for setup, grp in sf.groupby('setup_type'):
            out[setup] = {'count': len(grp)}
        return out

    def by_direction(self) -> dict:
        """Win rate broken down by trade direction (LONG vs SHORT)."""
        ct = self.closed_trades
        if ct.empty or 'direction' not in ct.columns:
            return {}
        out = {}
        for direction, grp in ct.groupby('direction'):
            wins = grp[grp['pnl_usd'] > 0]
            out[direction] = {
                'trades':      len(grp),
                'win_rate':    round(len(wins) / len(grp) * 100, 1),
                'net_pnl_usd': round(grp['pnl_usd'].sum(), 2),
            }
        return out

    # ── Chart output ──────────────────────────────────────────────────────────

    def plot_equity_curve(self, save_path: str = 'logs/equity_curve.png') -> str | None:
        """Generates and saves an equity curve PNG. Returns file path or None."""
        if not MPL_OK:
            logger.warning('matplotlib not installed — skipping chart')
            return None

        ct = self.closed_trades
        if ct.empty:
            return None

        os.makedirs(os.path.dirname(save_path) if os.path.dirname(save_path) else '.', exist_ok=True)

        equity = ct['pnl_usd'].cumsum()
        fig, ax = plt.subplots(figsize=(10, 4))
        ax.plot(equity.values, color='#00C896', linewidth=1.5)
        ax.fill_between(range(len(equity)), equity.values, 0, alpha=0.15, color='#00C896')
        ax.axhline(0, color='gray', linewidth=0.8, linestyle='--')
        ax.set_title('Equity Curve', fontsize=14, fontweight='bold')
        ax.set_xlabel('Trade #')
        ax.set_ylabel('Cumulative P&L ($)')
        ax.grid(True, alpha=0.3)
        plt.tight_layout()
        plt.savefig(save_path, dpi=120)
        plt.close(fig)
        logger.info(f'Equity curve saved: {save_path}')
        return save_path

    def plot_win_rate_by_symbol(self, save_path: str = 'logs/winrate_symbol.png') -> str | None:
        """Bar chart of win rate per symbol."""
        if not MPL_OK:
            return None

        data = self.by_symbol()
        if not data:
            return None

        os.makedirs(os.path.dirname(save_path) if os.path.dirname(save_path) else '.', exist_ok=True)

        symbols = list(data.keys())
        rates   = [data[s]['win_rate'] for s in symbols]

        fig, ax = plt.subplots(figsize=(8, 4))
        bars = ax.bar(symbols, rates, color='#4A90D9', edgecolor='none')
        ax.axhline(50, color='gray', linestyle='--', linewidth=0.8, label='50%')
        ax.set_title('Win Rate by Symbol', fontsize=13, fontweight='bold')
        ax.set_ylabel('Win Rate (%)')
        ax.set_ylim(0, 100)
        ax.legend()
        ax.grid(axis='y', alpha=0.3)
        plt.tight_layout()
        plt.savefig(save_path, dpi=120)
        plt.close(fig)
        return save_path

    def print_report(self) -> None:
        """Print a formatted report to stdout."""
        s = self.summary()
        print('\n' + '='*50)
        print('  PERFORMANCE ANALYTICS REPORT')
        print('='*50)
        for k, v in s.items():
            print(f'  {k:<25} {v}')
        print('\n  By Symbol:')
        for sym, d in self.by_symbol().items():
            print(f'    {sym:<12} trades={d["trades"]} WR={d["win_rate"]}% PnL=${d["net_pnl_usd"]}')
        print('\n  By Direction:')
        for dir_, d in self.by_direction().items():
            print(f'    {dir_:<8} trades={d["trades"]} WR={d["win_rate"]}% PnL=${d["net_pnl_usd"]}')
        print('='*50 + '\n')
