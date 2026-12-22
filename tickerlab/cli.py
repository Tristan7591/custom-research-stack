"""Run with python -m tickerlab from the project directory."""

import argparse
import sys
from pathlib import Path

from . import study
from .batch import scan
from .config import Plan
from .data import Schema, demo_bars, load_bars
from .presets import PROFILES
from .sources import available


def parser():
    cli = argparse.ArgumentParser(prog="tickerlab", description="Recherche sur barres OHLC")
    commands = cli.add_subparsers(dest="action", required=True)
    init = commands.add_parser("init", help="Créer un plan d'étude")
    init.add_argument("folder", type=Path)
    init.add_argument("symbol")
    init.add_argument("--profile", choices=PROFILES, default="generic")
    init.add_argument("--instrument", type=Path, help="Fiche de cotation et de frais TOML")
    commands.add_parser("sources", help="Lister les adaptateurs disponibles")
    prepare = commands.add_parser("prepare", help="Contrôler les données et isoler la réserve")
    prepare.add_argument("folder", type=Path)
    prepare.add_argument("--file", type=Path, help="Fichier de données")
    source = prepare.add_mutually_exclusive_group()
    source.add_argument("--source", help="Nom d'un adaptateur installé")
    source.add_argument(
        "--yahoo",
        dest="source",
        action="store_const",
        const="yahoo",
        help="Alias de --source yahoo",
    )
    prepare.add_argument("--source-symbol", help="Identifiant exact chez le fournisseur")
    prepare.add_argument("--mapping", type=Path, help="Format des barres et noms de colonnes TOML")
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
    if args.action == "sources":
        print("\n".join(available()))
        return
    if args.action == "scan":
        print(study.encode(scan(args.folders)))
        return
    folder = args.folder
    if args.action == "init":
        study.init(folder, args.symbol, args.profile, instrument=args.instrument)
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
        bars, source = load_bars(
            plan,
            source=args.source,
            path=args.file,
            schema=Schema.load(args.mapping),
            source_symbol=args.source_symbol,
            start=args.start,
            end=args.end,
            windows_ca=args.windows_ca,
        )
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
    except (ValueError, RuntimeError, TypeError) as e:
        print(f"Erreur : {e}", file=sys.stderr)
        sys.exit(2)
