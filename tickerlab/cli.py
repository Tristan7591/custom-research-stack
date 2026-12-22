"""Run with python -m tickerlab from the project directory."""

import argparse
import sys
from datetime import date
from pathlib import Path

from . import study
from .batch import scan
from .config import PROFILES, Plan
from .data import demo_bars, read_file, yahoo
from .trust import windows_ca


def parser():
    cli = argparse.ArgumentParser(prog="tickerlab", description="Recherche de stratégies OHLCV")
    commands = cli.add_subparsers(dest="action", required=True)
    init = commands.add_parser("init", help="Créer un plan d'étude")
    init.add_argument("folder", type=Path)
    init.add_argument("symbol")
    init.add_argument("--profile", choices=PROFILES, required=True)
    prepare = commands.add_parser("prepare", help="Contrôler les données et isoler la réserve")
    prepare.add_argument("folder", type=Path)
    source = prepare.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", type=Path, help="Fichier CSV ou Parquet")
    source.add_argument("--yahoo", action="store_true", help="Barres journalières ajustées")
    prepare.add_argument("--start", help="Premier jour inclus, AAAA-MM-JJ")
    prepare.add_argument("--end", help="Borne de fin exclue, AAAA-MM-JJ")
    prepare.add_argument(
        "--windows-ca", action="store_true", help="Autorités TLS Windows pour Yahoo"
    )
    batch = commands.add_parser("scan", help="Comparer des études sans ouvrir les réserves")
    batch.add_argument("folders", type=Path, nargs="+")
    for key, help_text in (
        ("research", "Rechercher sans ouvrir la réserve"),
        ("final", "Consommer une fois la réserve si admissible"),
    ):
        sub = commands.add_parser(key, help=help_text)
        sub.add_argument("folder", type=Path)
    demo = commands.add_parser("demo", help="Exemple hors ligne sur données fictives")
    demo.add_argument("folder", type=Path, nargs="?", default=Path("studies/DEMO"))
    return cli


def execute(args):
    if args.action == "scan":
        print(study.encode(scan(args.folders)))
        return
    folder = args.folder
    if args.action == "init":
        study.init(folder, args.symbol, args.profile)
        print("Vérifier plan.toml dans l'étude avant la préparation.")
        return
    if args.action == "demo":
        if not (folder / "plan.toml").exists():
            study.init(folder, "DEMO", "equity")
        plan = Plan.load(folder)
        if plan.symbol != "DEMO":
            raise ValueError("La démo exige un dossier dédié")
        if not (folder / "snapshot").exists():
            study.prepare(folder, demo_bars(plan), "DÉMO SYNTHÉTIQUE")
        elif study.read(folder / "snapshot/metadata.json")["source"] != "DÉMO SYNTHÉTIQUE":
            raise ValueError("Dossier déjà utilisé pour des données externes")
    if args.action == "prepare":
        plan = Plan.load(folder)
        if (folder / "snapshot").exists():
            raise ValueError("Instantané déjà créé")
        if args.yahoo:
            if not (
                args.start
                and args.end
                and date.fromisoformat(args.start) < date.fromisoformat(args.end) <= date.today()
            ):
                raise ValueError(
                    "Préciser --start et --end, fin exclusive au plus tard aujourd'hui"
                )
            with windows_ca(args.windows_ca):
                bars = yahoo(plan, args.start, args.end)
            source = f"Yahoo 1d ajusté [{args.start}, {args.end})"
        else:
            if args.start or args.end or args.windows_ca:
                raise ValueError("--start, --end et --windows-ca sont réservés à Yahoo")
            bars = read_file(args.file, plan)
            source = "Import " + args.file.suffix[1:].upper()
        meta = study.prepare(folder, bars, source)
        print(study.encode(meta))
        return
    if args.action == "final":
        path, summary = study.finalize(folder, Path(".tickerlab"))
    else:
        path, summary = study.run(folder)
    print(study.encode(summary))
    print("Rapport dans l'étude :", (path / "report.html").relative_to(folder).as_posix())


def main():
    args = parser().parse_args()
    try:
        execute(args)
    except OSError:
        print("Erreur : fichier ou ressource inaccessible. Vérifier les accès.", file=sys.stderr)
        sys.exit(2)
    except ImportError:
        print("Erreur : dépendance manquante. Vérifier les options installées.", file=sys.stderr)
        sys.exit(2)
    except (ValueError, RuntimeError) as e:
        print(f"Erreur : {e}", file=sys.stderr)
        sys.exit(2)
