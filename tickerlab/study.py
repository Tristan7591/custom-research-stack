"""Local snapshots, repeatable experiments and a durable one-use holdout registry."""

import hashlib
import json
import platform
import sqlite3
import tempfile
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .config import Plan, template
from .data import audit, day_edges, normalize, read_file
from .report import export
from .research import final_test, research, schedule


def now():
    return datetime.now(UTC).isoformat()


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, obj):
    path.write_text(encode(obj) + "\n", encoding="utf-8")


def init(folder, symbol, profile="generic", *, instrument=None):
    text = template(symbol, profile, instrument=instrument)
    Plan.parse(text)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "plan.toml").open("x", encoding="utf-8") as f:
        f.write(text)


def prepare(folder, bars, source="DataFrame"):
    plan = Plan.load(folder)
    key = folder / "snapshot"
    if key.exists():
        raise ValueError("Instantané déjà créé. Utiliser une nouvelle étude.")
    bars = normalize(bars, plan)
    days, edges = day_edges(bars)
    if len(days) <= plan.test_days:
        raise ValueError("Historique plus court que la réserve finale")
    split = len(days) - plan.test_days
    schedule(edges[: split + 1], plan)
    dev, blind = bars.iloc[: edges[split]], bars.iloc[edges[split] :]
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        tmp = Path(temp)
        snap = tmp / "snapshot"
        snap.mkdir()
        dev.to_csv(snap / "development.csv")
        blind.to_csv(snap / "reserved.csv")
        metadata = {
            "symbol": plan.symbol,
            "timezone": plan.timezone,
            "source": source,
            "created": now(),
            "test_days": plan.test_days,
            "development": audit(dev),
            "first_reserved": days[split],
            "last_reserved": days[-1],
            "dev_hash": digest(snap / "development.csv"),
            "reserve_hash": digest(snap / "reserved.csv"),
        }
        write(snap / "metadata.json", metadata)
        snap.rename(key)
    return metadata


def context(folder):
    plan = Plan.load(folder)
    snap = folder / "snapshot"
    meta = read(snap / "metadata.json")
    for k in ("symbol", "timezone", "test_days"):
        if meta[k] != getattr(plan, k):
            raise ValueError(f"Paramètre figé lors de la préparation : {k}")
    if digest(snap / "development.csv") != meta["dev_hash"]:
        raise ValueError("Les données de développement ont changé")
    code = {p.name: digest(p) for p in Path(__file__).parent.glob("*.py")}
    description = {
        "plan": asdict(plan),
        "snapshot": meta,
        "code": code,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
    }
    key = hashlib.sha256(encode(description).encode()).hexdigest()[:20]
    return plan, description, key


def log(folder, **row):
    with (folder / "history.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps(dict(time=now(), **row), ensure_ascii=False) + "\n")


def run(folder):
    plan, desc, key = context(folder)
    out = folder / "runs" / key
    dev = read_file(folder / "snapshot/development.csv", plan)
    result = research(dev, plan)
    if out.exists():
        if read(out / "summary.json") != result["summary"] or read(out / "manifest.json") != desc:
            raise ValueError("Manifeste ou résultats modifiés. Vérifier l'historique.")
    else:
        out.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            path = Path(temp) / "run"
            path.mkdir()
            export(path, result, desc)
            write(path / "manifest.json", desc)
            path.rename(out)
    log(folder, action="research", run=key, eligible=result["summary"]["eligible"])
    return out, result["summary"]


def consume(registry, meta, key):
    """Serialize checks and reserve BEFORE looking at any holdout observation."""
    registry.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(registry / "holdouts.sqlite")
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS opened (
                      symbol TEXT, start TEXT, end TEXT, run TEXT, opened TEXT)""")
        symbol = meta["symbol"].upper()
        first, last = meta["first_reserved"], meta["last_reserved"]
        used = db.execute(
            "SELECT run FROM opened WHERE symbol=? AND start<=? AND end>=?", (symbol, last, first)
        ).fetchone()
        if used:
            raise ValueError(f"Période déjà ouverte pour {symbol} dans {used[0]}")
        db.execute("INSERT INTO opened VALUES (?,?,?,?,?)", (symbol, first, last, key, now()))
        db.commit()
    finally:
        db.close()


def finalize(folder, registry):
    plan, desc, key = context(folder)
    meta = desc["snapshot"]
    out = folder / "runs" / key
    if not (out / "manifest.json").exists() or read(out / "manifest.json") != desc:
        raise ValueError("Aucune recherche identique. Relancer research avec le plan actuel.")
    if (folder / "opened.json").exists():
        raise ValueError("Réserve déjà ouverte dans cette étude")
    dev = read_file(folder / "snapshot/development.csv", plan)
    frozen = research(dev, plan)["summary"]
    if frozen != read(out / "summary.json"):
        raise ValueError("Résultats incohérents avec le recalcul")
    if not frozen["eligible"]:
        raise ValueError("Critères non satisfaits, réserve conservée fermée")
    batch = out / "batch.json"
    if batch.exists() and read(batch)["max_p_holm"] > plan.alpha:
        raise ValueError("Seuil de Holm dépassé dans un lot, réserve conservée fermée")
    path = folder / "snapshot/reserved.csv"
    if digest(path) != meta["reserve_hash"]:
        raise ValueError("Réserve modifiée")
    consume(registry, meta, key)
    write(folder / "opened.json", {"run": key, "time": now(), "rule": frozen["rule"]})
    log(folder, action="open", run=key, rule=frozen["rule"])
    reserved = read_file(path, plan)
    combined = pd.concat([dev, reserved])
    result = final_test(combined, plan, frozen["rule"])
    final = out / "final"
    final.mkdir()
    export(final, result, desc)
    log(folder, action="final", run=key, net=result["summary"]["metrics"]["net"])
    return final, result["summary"]
