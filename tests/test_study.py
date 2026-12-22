import tempfile
import unittest
from pathlib import Path

import numpy as np

from tests.test_core import sample
from tickerlab import study
from tickerlab.config import Plan
from tickerlab.data import demo_bars, normalize


class StudyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "one"
        self.registry = self.root / "registry"
        study.init(self.folder, "TEST", "equity")
        self.cfg = Plan.load(self.folder)

    def prepare_positive(self, folder):
        # Deliberately predictable artificial series exercises the positive gate.
        bars = normalize(sample(100 + 20 * np.sin(np.arange(2600) * 2 * np.pi / 52)), self.cfg)
        study.prepare(folder, bars, "TEST")
        return study.run(folder)

    def test_eligible_final_and_registry_across_folders(self):
        out, summary = self.prepare_positive(self.folder)
        self.assertTrue(summary["eligible"])
        path, final = study.finalize(self.folder, self.registry)
        self.assertEqual(path.parent, out)
        self.assertEqual(final["rule"], summary["rule"])
        self.assertEqual(len((path / "daily.csv").read_text().splitlines()) - 1, self.cfg.test_days)
        with self.assertRaisesRegex(ValueError, "déjà ouverte"):
            study.finalize(self.folder, self.registry)
        second = self.root / "two"
        study.init(second, "TEST", "equity")
        self.prepare_positive(second)
        with self.assertRaisesRegex(ValueError, "déjà ouverte"):
            study.finalize(second, self.registry)

    def test_research_never_loads_reserved_file(self):
        study.prepare(self.folder, demo_bars(self.cfg), "TEST")
        (self.folder / "snapshot/reserved.csv").rename(self.folder / "hidden.csv")
        first = study.run(self.folder)
        self.assertEqual(first, study.run(self.folder))
        self.assertTrue((first[0] / "report.html").exists())

    def test_rejection_before_opening(self):
        study.prepare(self.folder, normalize(sample(np.ones(1600)), self.cfg), "TEST")
        study.run(self.folder)
        with self.assertRaisesRegex(ValueError, "Critères"):
            study.finalize(self.folder, self.registry)
        self.assertFalse(self.registry.exists())

    def test_synthetic_tampering_does_not_pass(self):
        out, _ = self.prepare_positive(self.folder)
        summary = study.read(out / "summary.json")
        summary["rule"] = "hacked"
        study.write(out / "summary.json", summary)
        with self.assertRaisesRegex(ValueError, "recalcul"):
            study.finalize(self.folder, self.registry)
        self.assertFalse(self.registry.exists())

    def test_snapshot_integrity(self):
        self.prepare_positive(self.folder)
        (self.folder / "snapshot/reserved.csv").write_text("different")
        with self.assertRaisesRegex(ValueError, "modifiée"):
            study.finalize(self.folder, self.registry)
        (self.folder / "snapshot/development.csv").write_text("different")
        with self.assertRaisesRegex(ValueError, "changé"):
            study.run(self.folder)

    def test_batch_gate(self):
        out, _ = self.prepare_positive(self.folder)
        study.write(out / "batch.json", {"max_p_holm": 0.51})
        with self.assertRaisesRegex(ValueError, "Holm"):
            study.finalize(self.folder, self.registry)
        self.assertFalse(self.registry.exists())

    def test_parameter_change_requires_new_run(self):
        self.prepare_positive(self.folder)
        config = self.folder / "plan.toml"
        before = config.read_text(encoding="utf-8")
        config.write_text(before.replace("seed = 42", "seed = 9"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "recherche identique"):
            study.finalize(self.folder, self.registry)
        config.write_text(before.replace("test_days = 126", "test_days = 90"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "figé"):
            study.run(self.folder)
