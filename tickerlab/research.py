"""Rolling selection, honest evaluation of the selection rule and a frozen last fit."""

import numpy as np

from .data import day_edges
from .engine import metrics, select, simulate
from .signals import targets
from .stats import bootstrap


def schedule(edges, plan):
    # Align to the right, discard any partial fold on the left.
    n = len(edges) - 1
    warm = int(np.searchsorted(edges, max(plan.lookbacks) + 1))
    count = (n - warm - plan.train_days) // plan.test_days
    if count < plan.min_folds:
        raise ValueError(
            f"Historique trop court : {max(0, count)} fenêtres complètes, "
            f"minimum {plan.min_folds}. Prévoir aussi le préchauffage et la réserve."
        )
    return [
        (t - plan.train_days, t, t + plan.test_days)
        for t in range(n - count * plan.test_days, n, plan.test_days)
    ]


def daily_rows(dates, pnl, stress, reference):
    return [
        {
            "date": str(d),
            "net": float(v),
            "cumulative": float(c),
            "stress": float(s),
            "benchmark": float(r),
        }
        for d, v, c, s, r in zip(
            dates, pnl, np.cumsum(pnl), np.cumsum(stress), np.cumsum(reference), strict=True
        )
    ]


def research(bars, plan):
    days, edges = day_edges(bars)
    windows = schedule(edges, plan)
    grid = targets(bars, plan)
    flat = np.zeros(len(bars), dtype=np.int8)
    long = np.ones(len(bars), dtype=np.int8)
    fixed = {name: [] for name in grid}
    totals = dict.fromkeys(grid, 0)
    base, stressed, benchmark, folds, fills, ranks = [], [], [], [], [], []
    for i, (a, b, c) in enumerate(windows, 1):
        chosen, scores = select(bars, grid, edges, a, b, plan)
        result = simulate(bars, grid.get(chosen, flat), edges, b, c, plan, detail=True)
        for key, signal in grid.items():
            alt = simulate(bars, signal, edges, b, c, plan)
            fixed[key].append(alt.daily)
            totals[key] += alt.trades
            ranks.append(
                {
                    "fold": i,
                    "rule": key,
                    "eligible_score": scores.get(key),
                    "selected": key == chosen,
                    "oos_net": float(alt.daily.sum()),
                    "oos_trades": alt.trades,
                }
            )
        base.append(result.daily)
        stressed.append(result.stressed(plan.stress_multiplier))
        benchmark.append(simulate(bars, long, edges, b, c, plan).daily)
        fills.extend(dict(fold=i, rule=chosen, **f) for f in result.fills)
        folds.append(
            dict(
                fold=i,
                train_first=days[a],
                train_last=days[b - 1],
                test_first=days[b],
                test_last=days[c - 1],
                rule=chosen,
                train_score=scores.get(chosen),
                trades=result.trades,
                stress_net=float(stressed[-1].sum()),
                **metrics(result.daily),
            )
        )
    pnl = np.concatenate(base)
    stress = np.concatenate(stressed)
    reference = np.concatenate(benchmark)
    paths = {key: np.concatenate(parts) for key, parts in fixed.items()}
    stats = bootstrap(np.column_stack([pnl, *paths.values()]), plan)
    last, _ = select(bars, grid, edges, len(days) - plan.train_days, len(days), plan)
    trades = sum(w["trades"] for w in folds)
    positive = sum(w["net"] > 0 for w in folds) / len(folds)
    checks = {
        "Résultat net positif": bool(pnl.sum() > 0),
        "Nombre de trades suffisant": trades >= plan.min_oos_trades,
        "Part de fenêtres positives suffisante": positive >= plan.min_positive_fraction,
        "Résultat positif après stress des coûts": bool(stress.sum() > 0),
        "Borne bootstrap positive": stats["lower_mean_day"] > 0,
        "Test conjoint contre zéro": stats["p_max"] <= plan.alpha,
        "Règle éligible sur la dernière fenêtre": last != "cash",
    }
    summary = {
        "phase": "research",
        "rule": last,
        "trades": trades,
        "positive_fraction": positive,
        "metrics": metrics(pnl),
        "stress": metrics(stress),
        "benchmark": metrics(reference),
        "bootstrap": stats,
        "checks": checks,
        "eligible": all(checks.values()),
    }
    return {
        "summary": summary,
        "folds": folds,
        "trials": ranks,
        "fills": fills,
        "candidates": [dict(rule=k, trades=totals[k], **metrics(v)) for k, v in paths.items()],
        "daily": daily_rows(days[windows[0][1] :], pnl, stress, reference),
    }


def final_test(bars, plan, rule):
    days, edges = day_edges(bars)
    a, b = len(days) - plan.test_days, len(days)
    signal = targets(bars, plan)[rule]
    seg = simulate(bars, signal, edges, a, b, plan, detail=True)
    ref = simulate(bars, np.ones_like(signal), edges, a, b, plan)
    stress = seg.stressed(plan.stress_multiplier)
    return {
        "summary": {
            "phase": "final",
            "rule": rule,
            "trades": seg.trades,
            "metrics": metrics(seg.daily),
            "stress": metrics(stress),
            "benchmark": metrics(ref.daily),
        },
        "fills": seg.fills,
        "daily": daily_rows(days[a:], seg.daily, stress, ref.daily),
    }
