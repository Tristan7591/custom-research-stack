"""Joint circular block resampling of daily currency P&Ls."""

import numpy as np


def bootstrap(matrix, plan):
    """Column 0 is the adaptive policy. Use the same sampled days for every column.

    H0 uses centered observations. Compare the observed policy mean to the maximum
    centered mean across the policy and fixed alternatives. No studentization.
    """
    x = np.asarray(matrix, dtype=float)
    n, k = x.shape
    block = plan.block_days
    rng = np.random.default_rng(plan.seed)
    means = x.mean(axis=0)
    # Circular prefix sums avoid allocating simulations × days × candidates.
    prefix = np.vstack([np.zeros(k), np.cumsum(np.vstack([x, x[:block]]), axis=0)])
    full, rem = divmod(n, block)
    chunks = []
    batch = max(1, min(256, 2_000_000 // (k * full)))
    for offset in range(0, plan.simulations, batch):
        size = min(batch, plan.simulations - offset)
        starts = rng.integers(n, size=(size, full))
        sums = (prefix[starts + block] - prefix[starts]).sum(axis=1)
        if rem:
            extra = rng.integers(n, size=size)
            sums += prefix[extra + rem] - prefix[extra]
        chunks.append(sums / n)
    draws = np.vstack(chunks)
    null_max = (draws - means).max(axis=1)
    p = (1 + np.count_nonzero(null_max >= means[0] - 1e-12)) / (plan.simulations + 1)
    return {
        "p_max": float(p),
        "lower_mean_day": float(np.quantile(draws[:, 0], plan.alpha)),
        "series": k,
        "samples": plan.simulations,
        "block_days": block,
    }
