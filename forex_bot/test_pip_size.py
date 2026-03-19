"""
test_pip_size.py — Unit tests for instrument-aware pip size detection (Prompt 3).

Tests run WITHOUT MT5 connection by mocking mt5.symbol_info().
Usage: python test_pip_size.py
"""

import sys
import types
import unittest
from unittest.mock import MagicMock, patch


# ── Mock MetaTrader5 module so tests run offline ───────────────────────────────
def _build_mt5_mock():
    """Creates a minimal mt5 module mock."""
    mt5 = types.ModuleType('MetaTrader5')
    mt5.TIMEFRAME_M5  = 5
    mt5.TIMEFRAME_M15 = 15
    mt5.TIMEFRAME_H1  = 16385
    mt5.TIMEFRAME_H4  = 16388
    mt5.TIMEFRAME_D1  = 16408
    mt5.TIMEFRAME_W1  = 32769
    return mt5

sys.modules['MetaTrader5'] = _build_mt5_mock()

# Now import our function (after mocking)
from strategy.structure_detection import get_pip_size


class PipSizeTest(unittest.TestCase):
    """Verifies get_pip_size() returns the correct value per instrument."""

    def _mock_info(self, digits: int, point: float):
        """Returns a MagicMock mimicking mt5.SymbolInfo with given digits/point."""
        info = MagicMock()
        info.digits = digits
        info.point  = point
        return info

    # ────────────────────────────────────────────────────────────────────────

    def test_eurusd_5digit(self):
        """EURUSD: 5 decimal digits, point=0.00001 → pip=0.0001"""
        with patch('strategy.structure_detection.mt5') as mock_mt5:
            mock_mt5.symbol_info.return_value = self._mock_info(digits=5, point=0.00001)
            pip = get_pip_size('EURUSD')
        self.assertAlmostEqual(pip, 0.0001, places=6,
                               msg=f'EURUSD pip should be 0.0001, got {pip}')

    def test_eurusdm_5digit(self):
        """EURUSDm (micro): same as EURUSD → pip=0.0001"""
        with patch('strategy.structure_detection.mt5') as mock_mt5:
            mock_mt5.symbol_info.return_value = self._mock_info(digits=5, point=0.00001)
            pip = get_pip_size('EURUSDm')
        self.assertAlmostEqual(pip, 0.0001, places=6)

    def test_gbpusd_5digit(self):
        """GBPUSD: same 5-digit structure as EURUSD → pip=0.0001"""
        with patch('strategy.structure_detection.mt5') as mock_mt5:
            mock_mt5.symbol_info.return_value = self._mock_info(digits=5, point=0.00001)
            pip = get_pip_size('GBPUSD')
        self.assertAlmostEqual(pip, 0.0001, places=6)

    def test_usdjpy_3digit(self):
        """USDJPY: 3 decimal digits, point=0.001 → pip=0.01"""
        with patch('strategy.structure_detection.mt5') as mock_mt5:
            mock_mt5.symbol_info.return_value = self._mock_info(digits=3, point=0.001)
            pip = get_pip_size('USDJPY')
        self.assertAlmostEqual(pip, 0.01, places=5,
                               msg=f'USDJPY pip should be 0.01, got {pip}')

    def test_usdjpym_3digit(self):
        """USDJPYm: same as USDJPY → pip=0.01"""
        with patch('strategy.structure_detection.mt5') as mock_mt5:
            mock_mt5.symbol_info.return_value = self._mock_info(digits=3, point=0.001)
            pip = get_pip_size('USDJPYm')
        self.assertAlmostEqual(pip, 0.01, places=5)

    def test_gbpjpy_3digit(self):
        """GBPJPY: JPY cross, 3 decimal digits → pip=0.01"""
        with patch('strategy.structure_detection.mt5') as mock_mt5:
            mock_mt5.symbol_info.return_value = self._mock_info(digits=3, point=0.001)
            pip = get_pip_size('GBPJPYm')
        self.assertAlmostEqual(pip, 0.01, places=5)

    def test_xauusd_2digit(self):
        """XAUUSD (Gold): 2 decimal digits, point=0.01 → pip=0.10"""
        with patch('strategy.structure_detection.mt5') as mock_mt5:
            mock_mt5.symbol_info.return_value = self._mock_info(digits=2, point=0.01)
            pip = get_pip_size('XAUUSD')
        self.assertAlmostEqual(pip, 0.10, places=5,
                               msg=f'XAUUSD pip should be 0.10, got {pip}')

    def test_xauusdm_2digit(self):
        """XAUUSDm: same as XAUUSD → pip=0.10"""
        with patch('strategy.structure_detection.mt5') as mock_mt5:
            mock_mt5.symbol_info.return_value = self._mock_info(digits=2, point=0.01)
            pip = get_pip_size('XAUUSDm')
        self.assertAlmostEqual(pip, 0.10, places=5)

    def test_fallback_when_mt5_unavailable(self):
        """When MT5 returns None, falls back to lookup table."""
        with patch('strategy.structure_detection.mt5') as mock_mt5:
            mock_mt5.symbol_info.return_value = None
            pip = get_pip_size('EURUSD')
        self.assertAlmostEqual(pip, 0.0001, places=6,
                               msg='Fallback for EURUSD should be 0.0001')

    def test_fallback_jpy_when_mt5_unavailable(self):
        """Fallback lookup for USDJPY when MT5 unavailable."""
        with patch('strategy.structure_detection.mt5') as mock_mt5:
            mock_mt5.symbol_info.return_value = None
            pip = get_pip_size('USDJPY')
        self.assertAlmostEqual(pip, 0.01, places=5)

    def test_fallback_gold_when_mt5_unavailable(self):
        """Fallback lookup for XAUUSD when MT5 unavailable."""
        with patch('strategy.structure_detection.mt5') as mock_mt5:
            mock_mt5.symbol_info.return_value = None
            pip = get_pip_size('XAUUSD')
        self.assertAlmostEqual(pip, 0.10, places=5)

    def test_unknown_symbol_fallback(self):
        """Unknown symbol with unavailable MT5 → defaults to 0.0001."""
        with patch('strategy.structure_detection.mt5') as mock_mt5:
            mock_mt5.symbol_info.return_value = None
            pip = get_pip_size('EXOTIC123')
        self.assertAlmostEqual(pip, 0.0001, places=6)


if __name__ == '__main__':
    print('\n' + '='*55)
    print('  PIP SIZE UNIT TESTS (Prompt 3 — no MT5 required)')
    print('='*55)
    loader = unittest.TestLoader()
    suite  = loader.loadTestsFromTestCase(PipSizeTest)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    print('='*55)
    if result.wasSuccessful():
        print(f'  ALL {result.testsRun} TESTS PASSED ✓')
    else:
        print(f'  {len(result.failures)} FAILURES, {len(result.errors)} ERRORS')
    print('='*55 + '\n')
    sys.exit(0 if result.wasSuccessful() else 1)
