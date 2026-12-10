"""Tests for the broker cost model, the rebalance band, board lots and zero-volume blocking."""
from pathlib import Path
import sys
import unittest
import numpy as np
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cost_config
import portfolio_accounting as pa

BASE = cost_config.get('base')


class OrderCostTests(unittest.TestCase):
    def test_us_commission_minimum_cap_and_sec_fee_on_sells_only(self):
        names = ['TQQQ', 'BSV']
        # 10,000 buy: 0.005 * 10000/50 = 1.00 commission + 1 bp slippage = 2.00
        # 30 sell: minimum 1.00 is capped at 1% of value = 0.30; + SEC fee + 1 bp slippage
        c = pa.order_costs(BASE, 'USD', names, [10000.0, -30.0])
        self.assertAlmostEqual(c[0], 1.00 + 1.0)
        self.assertAlmostEqual(c[1], 0.30 + 30 * 20.60 / 1e6 + 30 * 1e-4)
        self.assertEqual(pa.order_costs(BASE, 'USD', names, [0.0, 0.0]).sum(), 0.0)

    def test_sg_fees_include_exchange_fees_and_gst(self):
        c = pa.order_costs(BASE, 'SGD', ['ES3', 'A35'], [10000.0, 0.0])
        # commission 12 + clearing/trading 4 = 16, GST 9% -> 17.44, + 10 bp slippage = 10
        self.assertAlmostEqual(c[0], 17.44 + 10.0)
        self.assertEqual(c[1], 0.0)

    def test_legacy_is_flat_bps(self):
        legacy = cost_config.get('legacy')
        c = pa.order_costs(legacy, 'USD', ['TECL'], [-1000.0])
        self.assertAlmostEqual(c[0], 1000 * 35 / 1e4)


class PlanTests(unittest.TestCase):
    flat = staticmethod(lambda d: np.abs(d) * 0.001)

    def test_band_skips_small_drift_but_always_exits(self):
        # value 100: holdings 61 / 39, target 60 / 40 (1pt drift < 2pt band) -> no trade
        d, c = pa.plan_rebalance(100.0, [61.0, 39.0], [0.6, 0.4], self.flat, band=0.02)
        np.testing.assert_allclose(d, 0.0)
        # target 0 for the first ticker: full exit even though band is large
        d, c = pa.plan_rebalance(100.0, [1.0, 99.0], [0.0, 1.0], self.flat, band=0.05)
        self.assertAlmostEqual(d[0], -1.0)

    def test_lots_and_cash_never_negative(self):
        value, current = 10000.0, np.array([0.0, 0.0])
        d, c = pa.plan_rebalance(value, current, [0.7, 0.3], self.flat, band=0.0, unit_value=[510.0, 110.0])
        np.testing.assert_allclose(d / [510.0, 110.0], np.round(d / [510.0, 110.0]))
        self.assertGreaterEqual(value - d.sum() - c.sum(), 0.0)

    def test_frozen_ticker_does_not_trade(self):
        # 10 of cash; the frozen ticker cannot be sold, so only the cash can buy the other one
        d, c = pa.plan_rebalance(100.0, [40.0, 50.0], [0.9, 0.1], self.flat, frozen=[False, True])
        self.assertEqual(d[1], 0.0)
        self.assertGreater(d[0], 9.0)
        self.assertGreaterEqual(100.0 - 90.0 - d.sum() - c.sum(), -1e-9)


class SleeveTests(unittest.TestCase):
    def test_sg_sleeve_trades_whole_lots_and_skips_zero_volume(self):
        dates = pd.date_range('2026-01-01', periods=4)
        px = pd.DataFrame({'ES3': [5.0, 5.0, 5.2, 5.1], 'A35': [1.1, 1.1, 1.1, 1.1]}, index=dates)
        vol = pd.DataFrame({'ES3': [1e5] * 4, 'A35': [1e5, 1e5, 0.0, 1e5]}, index=dates)
        fx = pd.Series(1.3, index=dates)
        market = pa.Market('Singapore', 'SGD', px, px.copy(), fx, px.copy(), vol)
        w = pd.DataFrame({'ES3': [0.7, 0.2, 0.2], 'A35': [0.3, 0.8, 0.8]}, index=dates[:3])
        res = pa.run_sleeve(market, w, dates, 10000.0, costs='base')
        tr = res['trades']
        for _, t in tr.iterrows():
            units = t.notional_local / (100 * px.loc[t.exec_date, t.ticker])
            self.assertAlmostEqual(units, round(units), places=6)
        self.assertFalse(((tr.exec_date == dates[2]) & (tr.ticker == 'A35')).any())
        self.assertTrue((res['daily'].cash_local >= 0).all())


if __name__ == '__main__':
    unittest.main()
