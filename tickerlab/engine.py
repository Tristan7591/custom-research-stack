"""Fixed quantity simulation. Every evaluation segment starts and ends flat."""

from dataclasses import dataclass

import numpy as np


@dataclass
class Segment:
    daily: np.ndarray
    costs: np.ndarray
    trades: int
    fills: list

    def stressed(self, multiple):
        return self.daily - (multiple - 1) * self.costs


def simulate(bars, target, edges, start, stop, plan, *, detail=False):
    """Evaluate whole observed days [start, stop). Last open is reserved for liquidation."""
    a, b = edges[start], edges[stop]
    op = bars.open.to_numpy()[a:b]
    pos = np.zeros(len(op), dtype=np.int8)
    pos[1:-1] = target[a : b - 2]  # close t -> open t+1, no inherited position
    delta = np.diff(pos, prepend=np.int8(0))
    units = plan.quantity * plan.point_value
    side_cost = plan.quantity * plan.commission + units * (
        plan.slippage_ticks * plan.tick_size + np.abs(op) * plan.fee_bps / 1e4
    )
    costs = np.abs(delta) * side_cost
    # Mark each open-to-open change on the day the new open is observed.
    pnl = -costs
    pnl[1:] += pos[:-1] * np.diff(op) * units
    begin = edges[start:stop] - a
    trades = int(np.count_nonzero((delta != 0) & (pos != 0)))
    fills = []
    if detail:
        for i in np.flatnonzero(delta):
            fills.append(
                {
                    "timestamp": bars.index[a + i].isoformat(),
                    "open": float(op[i]),
                    "change": float(delta[i] * plan.quantity),
                    "position": float(pos[i] * plan.quantity),
                    "cost": float(costs[i]),
                }
            )
    return Segment(np.add.reduceat(pnl, begin), np.add.reduceat(costs, begin), trades, fills)


def metrics(daily):
    x = np.asarray(daily, dtype=float)
    equity = np.r_[0.0, np.cumsum(x)]
    dd = np.maximum.accumulate(equity) - equity
    std = float(x.std(ddof=1))
    return {
        "net": float(equity[-1]),
        "max_drawdown": float(dd.max()),
        "mean_day": float(x.mean()),
        "score": float(x.mean() / std) if std > 1e-12 else 0.0,
    }


def select(bars, grid, edges, start, stop, plan):
    """No test statistics enter the ranking. Stay flat if no candidate qualifies."""
    scores = {}
    for key, target in grid.items():
        seg = simulate(bars, target, edges, start, stop, plan)
        score = metrics(seg.daily)["score"]
        if seg.trades >= plan.min_train_trades and score > 0:
            scores[key] = score
    return max(scores, key=scores.get, default="cash"), scores
