"""
backtest/report.py

Reporting and pass/fail checks for backtest results.
Prints formatted single-pair and multi-pair summaries.
"""

from backtest.backtester import BacktestResult


PASS_THRESHOLDS = {
    'win_rate':      40.0,   # minimum %
    'profit_factor':  1.3,
    'max_drawdown':  20.0,   # maximum %
    'sharpe':         0.5,
    'total_trades':  30,     # minimum sample size
}


def check_pass(result: BacktestResult) -> dict:
    return {
        'win_rate':      result.win_rate      >= PASS_THRESHOLDS['win_rate'],
        'profit_factor': result.profit_factor >= PASS_THRESHOLDS['profit_factor'],
        'max_drawdown':  result.max_drawdown  <= PASS_THRESHOLDS['max_drawdown'],
        'sharpe':        result.sharpe        >= PASS_THRESHOLDS['sharpe'],
        'sample_size':   result.total_trades  >= PASS_THRESHOLDS['total_trades'],
    }


def print_report(result: BacktestResult, verbose: bool = True) -> bool:
    checks  = check_pass(result)
    overall = all(checks.values())

    print(f"\n{'='*52}")
    print(f"  BACKTEST — {result.symbol} {result.timeframe}")
    print(f"{'='*52}")
    print(f"  Trades:       {result.total_trades}  "
          f"({'PASS' if checks['sample_size'] else 'FAIL — need 30+'})")
    print(f"  Wins:         {result.wins}")
    print(f"  Losses:       {result.losses}")
    print(f"  Win rate:     {result.win_rate:.1f}%  "
          f"({'PASS' if checks['win_rate'] else 'FAIL — need 40%+'})")
    print(f"  Total pips:   {result.total_pips:.1f}")
    print(f"  Profit factor:{result.profit_factor}  "
          f"({'PASS' if checks['profit_factor'] else 'FAIL — need 1.3+'})")
    print(f"  Max drawdown: {result.max_drawdown}%  "
          f"({'PASS' if checks['max_drawdown'] else 'FAIL — need <20%'})")
    print(f"  Sharpe:       {result.sharpe}  "
          f"({'PASS' if checks['sharpe'] else 'FAIL — need 0.5+'})")
    print(f"{'='*52}")
    print(f"  VERDICT: {'ALL CHECKS PASSED' if overall else 'FAILED — tune before proceeding'}")
    print(f"{'='*52}\n")

    if verbose and result.trades:
        closed = [t for t in result.trades if t.status != 'open_at_end']
        print("  Last 5 trades:")
        for t in closed[-5:]:
            icon = '+' if t.pnl_usd > 0 else '-'
            print(f"    {t.entry_time[:16]} | {icon}${abs(t.pnl_usd):.2f}"
                  f" | {t.pnl_pips:.1f} pips | {t.status}")

    return overall


def print_multi_pair_summary(all_results: dict):
    print(f"\n{'='*62}")
    print(f"  MULTI-PAIR BACKTEST SUMMARY")
    print(f"{'='*62}")
    print(f"  {'Symbol':<12} {'Trades':>6} {'WR%':>6} {'PF':>5} "
          f"{'DD%':>6} {'Pips':>7} {'Pass?':>6}")
    print(f"  {'-'*58}")

    total_trades = total_wins = 0
    total_pips   = 0.0
    passing      = 0

    for sym, r in all_results.items():
        checks = check_pass(r)
        passed = all(checks.values())
        if passed:
            passing += 1
        total_trades += r.total_trades
        total_wins   += r.wins
        total_pips   += r.total_pips

        print(f"  {sym:<12} {r.total_trades:>6} {r.win_rate:>5.1f}%"
              f" {r.profit_factor:>5.2f} {r.max_drawdown:>5.1f}%"
              f" {r.total_pips:>7.1f}  {'YES' if passed else 'NO'}")

    print(f"  {'-'*58}")
    overall_wr = (total_wins / total_trades * 100) if total_trades > 0 else 0
    print(f"  {'COMBINED':<12} {total_trades:>6} {overall_wr:>5.1f}%"
          f"{'':>21} {total_pips:>7.1f}")
    print(f"\n  Pairs passing: {passing}/{len(all_results)}")
    print(f"{'='*62}\n")
