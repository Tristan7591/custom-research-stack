"""Contracts shared by the CLI and the Python API, with no live network calls."""

import importlib.util
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

from tickerlab import study
from tickerlab.cli import execute, parser
from tickerlab.config import Plan, template
from tickerlab.data import Schema, demo_bars, load_bars, normalize
from tickerlab.research import research
from tickerlab.sources import available


class SourceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "experiment"
        self.plan = Plan.parse(template("VENUE:Ø/A-B.01"))
        self.frame = pd.DataFrame(
            {
                "timestamp": ["2024-02-01", "2024-02-02", "2024-02-03"],
                "open": [11, 12, 13],
                "high": [12, 13, 14],
                "low": [10, 11, 12],
                "close": [11.5, 12.5, 13.5],
            }
        )

    def cli(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            execute(parser().parse_args([str(v) for v in args]))
        return buf.getvalue()

    def test_generic_and_custom_instrument_override(self):
        spec = self.root / "contract.toml"
        spec.write_text('currency="CHF"\npoint_value=17.5\ntick_size=0.005\nallow_short=true\n')
        self.cli("init", self.folder, self.plan.symbol, "--instrument", spec)
        plan = Plan.load(self.folder)
        self.assertEqual(
            (plan.symbol, plan.profile, plan.point_value, plan.currency),
            (self.plan.symbol, "generic", 17.5, "CHF"),
        )
        self.assertEqual(plan.tick_size, 0.005)
        self.assertTrue(plan.allow_short)
        self.assertNotIn(spec.name, (self.folder / "plan.toml").read_text(encoding="utf-8"))
        self.assertEqual(Plan.parse(template("A").replace('profile = "generic"', "")).symbol, "A")
        spec.write_text("test_days=10")
        with self.assertRaises(ValueError):
            study.init(self.root / "other", "B", instrument=spec)

    def test_mapping_and_exact_symbol_with_leading_zeros(self):
        path = self.root / "market.txt"
        path.write_text(
            "id;when;o;h;l;c\n"
            "007;1706745600000;11;12;10;11,5\n"
            "7;1706745600000;99;101;98;100\n"
            "007;1706832000000;12;13;11;12,5\n",
            encoding="utf-8",
        )
        mapping = self.root / "schema.toml"
        mapping.write_text(
            'timestamp_unit="ms"\nseparator=";"\ndecimal=","\n[columns]\n'
            'symbol="id"\ntimestamp="when"\nopen="o"\nhigh="h"\nlow="l"\nclose="c"\n'
        )
        opts = {"path": path, "source": "csv", "schema": Schema.load(mapping)}
        bars, label = load_bars(self.plan, **opts, source_symbol="007")
        self.assertEqual(label, "csv")
        self.assertEqual(bars.close.tolist(), [11.5, 12.5])
        self.assertEqual(bars.index[0], pd.Timestamp("2024-02-01", tz="UTC"))
        self.assertNotIn("volume", bars)
        for missing in (None, "7X"):
            with self.assertRaises(ValueError):
                load_bars(self.plan, **opts, source_symbol=missing)

    def test_local_formats_equal_to_custom_adapter(self):
        expected = normalize(self.frame, self.plan)
        csv, jsonl = self.root / "a.csv", self.root / "b.jsonl"
        self.frame.to_csv(csv, index=False)
        self.frame.to_json(jsonl, orient="records", lines=True)
        for path in (csv, jsonl):
            actual, _ = load_bars(self.plan, path=path)
            pd.testing.assert_frame_equal(expected, actual)
        seen = []

        def load(request):
            seen.append(request)
            return self.frame.assign(symbol=request.symbol)

        bars, label = load_bars(
            self.plan,
            source="feed",
            provider=load,
            source_symbol="123-ABC",
            start="2024-02-02",
            end="2024-02-03",
        )
        self.assertEqual(seen[0].symbol, "123-ABC")
        self.assertEqual(seen[0].start, "2024-02-02")
        self.assertNotIn(seen[0].symbol, label)
        pd.testing.assert_frame_equal(expected.iloc[1:2], bars)

    def test_provider_is_explicit_and_lazy(self):
        plugin = Mock()
        plugin.name = "warehouse"
        plugin.load.return_value = lambda req: self.frame
        with patch("tickerlab.sources.entry_points", return_value=[plugin]):
            self.assertIn("warehouse", available())
            plugin.load.assert_not_called()
            load_bars(self.plan, source="warehouse")
            plugin.load.assert_called_once()
        with (
            patch("tickerlab.sources.entry_points", return_value=[plugin, plugin]),
            self.assertRaises(ValueError),
        ):
            load_bars(self.plan, source="warehouse")
        with self.assertRaises(ValueError):
            load_bars(self.plan, path=self.root / "file.warehouse")
        with self.assertRaises(ValueError):
            load_bars(self.plan, source="some.module:func")
        with self.assertRaises(ValueError):
            load_bars(
                self.plan, source="csv", path=self.root / "f", provider=lambda req: self.frame
            )

    def test_same_bars_same_performance_independent_of_identity(self):
        bars = demo_bars(self.plan).drop(columns="volume")
        source = self.root / "feed.csv"
        bars.to_csv(source)
        other = Plan.parse(template("007-XYZ"))
        csv_bars, _ = load_bars(self.plan, path=source)
        injected, _ = load_bars(other, source="memory", provider=lambda req: bars)
        first = research(csv_bars, self.plan)
        second = research(injected, other)
        self.assertEqual(first["summary"], second["summary"])
        self.assertEqual(first["fills"], second["fills"])
        self.assertEqual(first["daily"], second["daily"])

    def test_ohlc_snapshot_with_alias_and_no_data_source_on_rerun(self):
        self.cli("init", self.folder, self.plan.symbol)
        bars = demo_bars(self.plan).drop(columns="volume")
        path = self.root / "feed.csv"
        bars.assign(vendor="009").to_csv(path)
        mapping = self.root / "source.toml"
        mapping.write_text('[columns]\nsymbol="vendor"\n')
        output = self.cli(
            "prepare", self.folder, "--file", path, "--mapping", mapping, "--source-symbol", "009"
        )
        self.assertNotIn("feed.csv", output)
        self.assertNotIn('"009"', output)
        meta = study.read(self.folder / "snapshot/metadata.json")
        self.assertEqual(meta["symbol"], self.plan.symbol)
        self.assertIsNone(meta["development"]["zero_volume"])
        path.rename(self.root / "offline.csv")
        with patch("tickerlab.sources.entry_points", side_effect=AssertionError):
            self.assertIn("report.html", self.cli("research", self.folder))

    def test_timezones_and_ns_precision(self):
        local = normalize(self.frame, self.plan, schema=Schema(timezone="Asia/Tokyo"))
        self.assertEqual(local.index[0], pd.Timestamp("2024-01-31 15:00Z"))
        t = 1706745600000000000
        data = self.frame.assign(timestamp=[str(t + i) for i in range(3)])
        bars = normalize(data, self.plan, schema=Schema(timestamp_unit="ns"))
        self.assertEqual(bars.index[-1].value, t + 2)

    def test_invalid_inputs(self):
        for columns in (
            {"close": "open"},
            {"x": "open"},
            {"timestamp": "absent"},
            {"open": "other", "close": "other"},
        ):
            with self.assertRaises(ValueError):
                normalize(self.frame, self.plan, schema=Schema(columns=columns))
        with self.assertRaises(ValueError):
            normalize(self.frame.assign(volume=[1, np.nan, 3]), self.plan)
        with self.assertRaises(ValueError):
            load_bars(self.plan, source="memory", provider=lambda req: self.frame, end="2018-01-01")

    @unittest.skipUnless(importlib.util.find_spec("yfinance"), "Optional Yahoo")
    def test_yahoo_uses_provider_symbol_without_profile_restrictions(self):
        plan = Plan.parse(template("VENUE:EUR/GBP", "fx"))
        frame = self.frame.copy()
        frame.index = pd.to_datetime(frame.pop("timestamp"))
        with patch("yfinance.Ticker") as client:
            client.return_value.history.return_value = frame
            bars, _ = load_bars(
                plan, source="yahoo", source_symbol="EURGBP=X", start="2024-02-01", end="2024-02-04"
            )
            client.assert_called_once_with("EURGBP=X")
            self.assertEqual(len(bars), 3)
        self.assertEqual(parser().parse_args(["prepare", "study", "--yahoo"]).source, "yahoo")
