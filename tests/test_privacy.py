import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from tickerlab.cli import execute, parser
from tickerlab.config import Plan
from tickerlab.data import demo_bars
from tools.check_publication import check_text, public_name


class PrivacyTests(unittest.TestCase):
    def test_private_artifacts_are_excluded(self):
        for name in (
            "studies/X/plan.toml",
            "snapshot/reserved.csv",
            "reports/index.html",
            "docs/keys.pem",
            "tests/profile.json",
            ".env",
            "tickerlab/cache/x.py",
        ):
            self.assertFalse(public_name(name))
        self.assertTrue(public_name("tickerlab/engine.py"))

    def test_private_values_are_redacted(self):
        for sample in (
            "D" + ":/Users" + "/example",
            "/" + "home" + "/example",
            "name" + "@example.org",
            "ghp" + "_" + "a" * 36,
        ):
            with self.assertRaises(ValueError) as err:
                check_text(sample.encode())
            self.assertNotIn(sample, str(err.exception))

    def test_no_local_paths_or_input_names_in_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "personal-folder"
            file = Path(tmp) / "personal-prices.csv"
            output = io.StringIO()
            with redirect_stdout(output):

                def run(*cmd):
                    execute(parser().parse_args(list(cmd)))

                run("init", str(directory), "TEST", "--profile", "equity")
                demo_bars(Plan.load(directory)).to_csv(file)
                run("prepare", str(directory), "--file", str(file))
                run("research", str(directory))
                run("scan", str(directory))
            exported = [output.getvalue()]
            exported.extend(
                f.read_text(encoding="utf-8")
                for f in directory.rglob("*")
                if f.suffix in {".json", ".jsonl", ".html"}
            )
            for text in exported:
                for private in (tmp, directory.name, file.name):
                    self.assertNotIn(private, text)
