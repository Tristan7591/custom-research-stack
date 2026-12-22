"""Each rule returns a target position known at the CLOSE of the current bar."""

import numpy as np
import pandas as pd


def trend(bars, n):
    c = bars.close
    return np.sign(c.rolling(max(2, n // 4)).mean() - c.rolling(n).mean())


def momentum(bars, n):
    return np.sign(bars.close.diff(n))


def breakout(bars, n):
    # The current high/low cannot define the channel being crossed.
    up = bars.close > bars.high.rolling(n).max().shift(1)
    down = bars.close < bars.low.rolling(n).min().shift(1)
    return pd.Series(np.select([up, down], [1, -1], default=np.nan), index=bars.index).ffill()


def reversion(bars, n):
    c = bars.close
    std = c.rolling(n).std(ddof=0)
    z = (c - c.rolling(n).mean()) / std.where(std > 0)
    return np.select([z < -1.5, z > 1.5], [1, -1], default=0)


RULES = {"trend": trend, "momentum": momentum, "breakout": breakout, "reversion": reversion}


def targets(bars, plan):
    out = {}
    for family in plan.families:
        for n in plan.lookbacks:
            raw = np.asarray(RULES[family](bars, n), dtype=float)
            if raw.shape != (len(bars),) or not (np.isnan(raw) | np.isin(raw, [-1, 0, 1])).all():
                raise ValueError(f"Signal invalide : {family}/{n}")
            pos = np.nan_to_num(raw).astype(np.int8)
            out[f"{family}_{n}"] = pos if plan.allow_short else pos.clip(min=0)
    return out
