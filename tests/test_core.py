import importlib.util
import itertools
import tempfile
import tomllib
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from tickerlab.config import Plan, template
from tickerlab.data import day_edges, demo_bars, normalize, read_file, yahoo
from tickerlab.engine import metrics, select, simulate
from tickerlab.research import research, schedule
from tickerlab.signals import targets
from tickerlab.stats import bootstrap


def plan(**overrides):
    base = Plan(**tomllib.loads(template("TEST", "equity")))
    return replace(base, **overrides)


def sample(prices):
    p = np.asarray(prices, dtype=float)
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2020-01-01", periods=len(p)),
            "open": p,
            "high": p + 1,
            "low": p - 1,
            "close": p,
            "volume": 10,
        }
    )


class DataTests(unittest.TestCase):
    def test_rounding_at_adjusted_high(self):
        frame = sample([239.78, 239.79])
        frame.high = np.nextafter(frame.close.to_numpy(), -np.inf)
        self.assertEqual(len(normalize(frame, plan())), 2)
        with self.assertRaises(ValueError):
            normalize(frame.assign(high=frame.close - 0.000001), plan())

    def test_strict_data(self):
        raw = sample([1, 2, 3])
        for bad in (
            raw.iloc[::-1],
            raw.iloc[[0, 0]],
            raw.assign(volume=-1),
            raw.assign(open=np.nan),
            raw.assign(high=0),
            raw.assign(symbol="ABC"),
            raw.assign(date=raw.timestamp),
            raw.assign(timestamp=[1, 2, 3]),
        ):
            with self.assertRaises(ValueError):
                normalize(bad, plan())

    def test_missing_file_does_not_fall_back(self):
        with self.assertRaises(FileNotFoundError):
            read_file(Path("missing_file.csv"), plan())

    def test_timezone_grouping_and_roundtrip(self):
        raw = sample([1, 2, 3]).rename(columns={"timestamp": "ts_event"})
        raw.ts_event = ["2025-03-09T01:00Z", "2025-03-09T06:00Z", "2025-03-09T07:00Z"]
        cfg = plan(timezone="America/New_York")
        data = normalize(raw, cfg)
        self.assertEqual(list(day_edges(data)[1]), [0, 1, 3])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bars.csv"
            data.to_csv(path)
            reread = read_file(path, cfg)
            pd.testing.assert_frame_equal(data, reread, check_index_type=False, check_freq=False)

    @unittest.skipUnless(importlib.util.find_spec("pyarrow"), "Optional Parquet")
    def test_parquet(self):
        raw = sample([1, 2, 3]).set_index("timestamp")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "market.parquet"
            raw.to_parquet(path)
            self.assertEqual(read_file(path, plan()).close.tolist(), [1, 2, 3])

    @unittest.skipUnless(importlib.util.find_spec("yfinance"), "Optional Yahoo")
    def test_yahoo_adapter_without_network(self):
        raw = sample([5, 6, 7]).set_index("timestamp").tz_localize("Asia/Tokyo")
        with patch("yfinance.Ticker") as client:
            client.return_value.history.return_value = raw
            data = yahoo(plan(), "2020-01-01", "2020-02-01")
            self.assertEqual(data.index[0].day, 1)
            self.assertTrue(client.return_value.history.call_args.kwargs["auto_adjust"])

    def test_invalid_config(self):
        for cfg in [
            plan(commission=-1),
            plan(families=["unknown"]),
            plan(lookbacks=[5, 5]),
            plan(block_days=80),
            plan(allow_short="yes"),
            plan(alpha=1.1),
        ]:
            with self.assertRaises(ValueError):
                cfg.validate()


class BacktestTests(unittest.TestCase):
    def test_next_open_and_reversal_costs(self):
        cfg = Plan(**tomllib.loads(template("NQ", "nq")))
        bars = normalize(sample([1, 100, 103, 101, 100]), cfg)
        result = simulate(bars, np.array([1, -1, -1, 0, 0]), np.arange(6), 0, 5, cfg, detail=True)
        self.assertEqual(result.trades, 2)
        self.assertEqual([x["open"] for x in result.fills], [100, 103, 100])
        self.assertEqual([x["cost"] for x in result.fills], [12, 24, 12])
        self.assertEqual(result.daily.sum(), 6 * 20 - 48)
        self.assertEqual(result.stressed(2).sum(), 6 * 20 - 96)

    def test_intraday_fees_and_fills(self):
        cfg = plan(quantity=0.5, slippage_ticks=0, commission=0, fee_bps=10)
        raw = sample([100, 100, 104, 104, 110, 110])
        raw.timestamp = pd.date_range("2020-01-01", periods=6, freq="12h")
        data = normalize(raw, cfg)
        seg = simulate(data, np.ones(6), day_edges(data)[1], 0, 3, cfg)
        np.testing.assert_allclose(seg.daily, [-0.05, 2.0, 3.0 - 0.055])

    def test_drawdown_includes_initial_loss(self):
        self.assertEqual(metrics([-2, -3, 10, -1])["max_drawdown"], 5.0)

    def test_causal_signals(self):
        cfg = plan(allow_short=True)
        data = demo_bars(cfg)
        whole, prefix = targets(data, cfg), targets(data.iloc[:611], cfg)
        for key in whole:
            np.testing.assert_array_equal(whole[key][:611], prefix[key])

    def test_flat_when_unqualified(self):
        cfg = plan()
        data = normalize(sample(np.ones(1500)), cfg)
        _, edges = day_edges(data)
        self.assertEqual(select(data, targets(data, cfg), edges, 0, 500, cfg)[0], "cash")
        result = research(data, cfg)
        self.assertFalse(result["summary"]["eligible"])
        self.assertEqual(result["summary"]["bootstrap"]["p_max"], 1.0)
        self.assertEqual(result["fills"], [])

    def test_walk_forward_no_duplicate_oos_day(self):
        cfg = plan()
        windows = schedule(np.arange(1923), cfg)
        self.assertEqual(windows[-1][-1], 1922)
        for previous, current in itertools.pairwise(windows):
            self.assertEqual(previous[-1], current[1])
            self.assertEqual(current[1] - current[0], cfg.train_days)

    def test_future_changes_do_not_change_first_fold(self):
        cfg = plan(simulations=199)
        data = demo_bars(cfg)
        stop = schedule(day_edges(data)[1], cfg)[0][-1]
        first = research(data, cfg)["folds"][0]
        modified = data.copy()
        modified.iloc[stop:] *= 10
        self.assertEqual(first, research(modified, cfg)["folds"][0])

    def test_bootstrap_seed_and_joint_penalty(self):
        rng = np.random.default_rng(42)
        x = rng.normal(0.1, 1, size=(457, 8))
        cfg = plan()
        joint = bootstrap(x, cfg)
        self.assertEqual(joint, bootstrap(x, cfg))
        self.assertGreaterEqual(joint["p_max"], bootstrap(x[:, :1], cfg)["p_max"])
