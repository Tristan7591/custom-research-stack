"""Compare a declared universe without touching any final sample."""

import numpy as np

from .study import log, read, run, write


def holm(values):
    p = np.asarray(values, dtype=float)
    order = np.argsort(p)
    adjusted = np.empty_like(p)
    adjusted[order] = np.minimum(1, np.maximum.accumulate(p[order] * np.arange(len(p), 0, -1)))
    return adjusted.tolist()


def scan(folders):
    if len({f.resolve() for f in folders}) != len(folders):
        raise ValueError("Étude dupliquée")
    rows = []
    paths = []
    for folder in folders:
        out, result = run(folder)
        paths.append(out)
        plan = read(out / "manifest.json")["plan"]
        rows.append(
            {
                "symbol": plan["symbol"],
                "currency": plan["currency"],
                "rule": result["rule"],
                "trades": result["trades"],
                "net": result["metrics"]["net"],
                "max_drawdown": result["metrics"]["max_drawdown"],
                "stress": result["stress"]["net"],
                "p_max": result["bootstrap"]["p_max"],
                "alpha": plan["alpha"],
                "eligible": result["eligible"],
                "report": (out / "report.html").relative_to(folder).as_posix(),
            }
        )
    if len({r["alpha"] for r in rows}) != 1:
        raise ValueError("Fixer le même seuil alpha pour toutes les études du lot")
    adjusted = holm([r["p_max"] for r in rows])
    for row, p, path in zip(rows, adjusted, paths, strict=True):
        record = path / "batch.json"
        previous = read(record)["max_p_holm"] if record.exists() else 0
        row["p_holm"] = p
        row["max_p_holm"] = max(p, previous)
        row["batch_eligible"] = row["eligible"] and row["max_p_holm"] <= row["alpha"]
        write(record, {"max_p_holm": row["max_p_holm"]})
        log(
            path.parent.parent,
            action="scan",
            run=path.name,
            p_holm=p,
            universe=[f.name for f in paths],
        )
    return rows
