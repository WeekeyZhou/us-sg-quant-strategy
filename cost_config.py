"""Trading-cost and execution assumptions, all in one place.

Edit the numbers in this file when you know your real broker's fee schedule.
Nothing else in the project needs to change.

How a cost is built for one order (one ticker, one day):

    total cost = broker commission + regulatory / exchange fees (+ GST in Singapore)
                 + slippage (half the bid-ask spread plus price impact, in bps of the order value)

Scenarios
---------
Broker fees are facts once you choose a broker, so they are the SAME in every
scenario. Only the things we cannot know exactly (slippage, FX spread) change:

- ``legacy``       : the original project model (one flat bps rate per ETF, fractional
                     shares, rebalance to the exact target every day, no FX cost).
                     Kept only to compare with the old results.
- ``optimistic``   : slippage = half of the original bps table.
- ``base``         : slippage = the original bps table (A35 raised to 20 bps).   <- default
- ``conservative`` : slippage = 1.5x the original table + 5 bps.

Choose the scenario with the environment variable COST_SCENARIO
(e.g. ``COST_SCENARIO=conservative python run_all.py``); the default is ``base``.

1 bp (basis point) = 0.01% = 0.0001.
"""
import os

# ---------------------------------------------------------------------------
# 1. Broker fees  (PLACEHOLDERS: replace with your own broker's schedule)
# ---------------------------------------------------------------------------
# US: IBKR Pro "Fixed" style pricing (checked 2026-12 on interactivebrokers.com.sg):
#     USD 0.005 per share, minimum USD 1.00 per order, maximum 1% of trade value.
US_BROKER = dict(
    per_share=0.005,
    min_per_order=1.00,
    max_pct_of_value=0.01,
    # Historical prices in data/raw are split-adjusted (e.g. UVXY in 2012 shows
    # ~USD 18 billion per share), so the real share count at the time is unknown.
    # Per-share commission is therefore estimated with this typical quoted price.
    assumed_share_price=50.0,
)

# US regulatory fee on SELLS only. SEC Section 31: USD 20.60 per USD 1 million
# from 2026-04-04 (sec.gov fee rate advisory 2026-2). Historical rates differed
# (roughly 5 to 28 per million); a constant is used for simplicity (~0.2 bp).
US_SEC_FEE_PER_MILLION = 20.60

# Singapore: DBS online rates (checked 2026-12 on dbs.com.sg):
#     commission 0.12% of value (no minimum listed), SGX clearing fee 0.0325%,
#     SGX trading fee 0.0075%, GST 9% on commission and fees.
SG_BROKER = dict(
    commission_rate=0.0012,
    min_commission=0.0,        # SGD per order; many brokers charge a minimum, set it here
    exchange_fee_rate=0.000325 + 0.000075,
    gst=0.09,
    lot_size=100,              # SGX board lot (units per lot)
)

# ---------------------------------------------------------------------------
# 2. Slippage (bps of order value, one way): the ORIGINAL project table
# ---------------------------------------------------------------------------
ORIGINAL_BPS = {"SPY": 0.5, "QQQ": 1.5, "TQQQ": 1.0, "ES3": 10.0, "TECL": 35.0,
                "SPXL": 16.0, "SQQQ": 3.0, "TECS": 15.0, "BSV": 1.0, "UVXY": 6.0, "A35": 10.0}


def _slippage(multiplier, add_bps, overrides=None):
    out = {t: v * multiplier + add_bps for t, v in ORIGINAL_BPS.items()}
    out.update(overrides or {})
    return out


# ---------------------------------------------------------------------------
# 3. Execution rules
# ---------------------------------------------------------------------------
# Starting account size (USD) of the historical backtest. With minimum commissions
# and board lots, costs depend on the account size, so a realistic amount is needed.
CAPITAL_USD = 100_000.0

# REBALANCE_BAND: a ticker is traded only when its weight differs from target by
# more than this (share of the sleeve's value). A full exit (target 0) always trades.
# This removes the many tiny "drift" trades that daily rebalancing creates.
REBALANCE_BAND = 0.02

SCENARIOS = {
    'legacy': dict(
        model='legacy', slippage_bps=dict(ORIGINAL_BPS), fx_bps=0.0,
        rebalance_band=0.0, sg_lots=False, sg_block_zero_volume=False),
    'optimistic': dict(
        model='broker', slippage_bps=_slippage(0.5, 0.0, {'A35': 10.0}), fx_bps=5.0,
        rebalance_band=REBALANCE_BAND, sg_lots=True, sg_block_zero_volume=True),
    'base': dict(
        model='broker', slippage_bps=_slippage(1.0, 0.0, {'A35': 20.0}), fx_bps=10.0,
        rebalance_band=REBALANCE_BAND, sg_lots=True, sg_block_zero_volume=True),
    'conservative': dict(
        model='broker', slippage_bps=_slippage(1.5, 5.0, {'A35': 35.0}), fx_bps=25.0,
        rebalance_band=REBALANCE_BAND, sg_lots=True, sg_block_zero_volume=True),
}
DEFAULT_SCENARIO = 'base'


def active_name():
    name = os.environ.get('COST_SCENARIO', DEFAULT_SCENARIO)
    if name not in SCENARIOS:
        raise ValueError(f'Unknown COST_SCENARIO {name!r}; choose one of {sorted(SCENARIOS)}')
    return name


def get(name=None):
    """Return the scenario dict (with its name) for `name` or the active scenario."""
    name = name or active_name()
    if name not in SCENARIOS:
        raise ValueError(f'Unknown cost scenario {name!r}; choose one of {sorted(SCENARIOS)}')
    return dict(SCENARIOS[name], name=name)
