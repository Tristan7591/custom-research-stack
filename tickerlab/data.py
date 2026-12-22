"""Market data adapters and strict normalization. Never synthesize missing prices."""

from pathlib import Path

import numpy as np
import pandas as pd

COLS = ["open", "high", "low", "close", "volume"]


def normalize(frame, plan):
    df = frame.copy()
    df.columns = [str(c).lower().strip() for c in df.columns]
    stamps = [s for s in ("timestamp", "date", "datetime", "ts_event", "time") if s in df]
    if not df.columns.is_unique or len(stamps) != 1 or not set(COLS) <= set(df):
        raise ValueError(
            "Format requis : timestamp,open,high,low,close,volume (un seul horodatage)"
        )
    if df.empty:
        raise ValueError("Aucune donnée reçue")
    for col in ("symbol", "ticker"):
        if (
            col in df
            and not df[col].astype(str).str.strip().str.upper().eq(plan.symbol.upper()).all()
        ):
            raise ValueError("Ticker inattendu ou plusieurs tickers dans le fichier")
    raw = df[stamps[0]]
    if pd.api.types.is_numeric_dtype(raw):
        raise ValueError("Horodatage numérique ambigu. Exporter en ISO 8601.")
    if isinstance(raw.dtype, pd.DatetimeTZDtype):
        dates = pd.DatetimeIndex(raw)
    else:
        text = raw.astype(str).str.strip()
        aware = text.str.contains(r"(?:Z|[+-]\d\d:?\d\d)$", regex=True)
        if aware.any() and not aware.all():
            raise ValueError("Mélange de dates avec et sans fuseau")
        dates = pd.DatetimeIndex(pd.to_datetime(text, format="ISO8601", utc=bool(aware.all())))
    if dates.tz is None:
        dates = dates.tz_localize(plan.timezone, ambiguous="raise", nonexistent="raise")
    dates = dates.tz_convert(plan.timezone)
    if dates.hasnans or not dates.is_unique or not dates.is_monotonic_increasing:
        raise ValueError("Dates absentes, dupliquées ou non triées")
    out = df[COLS].astype(float)
    out.index = dates.rename("timestamp")
    # Adjusting daily prices for splits/dividends can move a close by a few ULPs.
    eps = 8 * np.finfo(float).eps * out[["open", "close"]].abs().max(axis=1)
    invalid = (
        (out.high + eps < out[["open", "close", "low"]].max(axis=1))
        | (out.low - eps > out[["open", "close"]].min(axis=1))
        | (out.volume < 0)
        | ~np.isfinite(out.to_numpy()).all(axis=1)
    )
    if invalid.any():
        raise ValueError(
            f"{int(invalid.sum())} barre(s) OHLCV invalide(s), première à {invalid.idxmax()}"
        )
    return out


def read_file(path: Path, plan):
    if path.suffix.lower() == ".parquet":
        src = pd.read_parquet(path)
        if isinstance(src.index, pd.DatetimeIndex):
            src = src.rename_axis("timestamp").reset_index()
    elif path.suffix.lower() == ".csv":
        src = pd.read_csv(path, keep_default_na=False)
    else:
        raise ValueError("Extension attendue .csv ou .parquet")
    return normalize(src, plan)


def yahoo(plan, start, end):
    import yfinance as yf

    if plan.profile not in ("equity", "crypto"):
        raise ValueError("Yahoo réservé ici aux actions, ETF et cryptos. Utiliser --file sinon.")
    raw = yf.Ticker(plan.symbol).history(
        start=start, end=end, interval="1d", auto_adjust=True, actions=False, raise_errors=True
    )
    if raw.empty:
        raise ValueError("Yahoo n'a renvoyé aucune barre")
    # Daily labels represent the exchange date, not an instant in UTC.
    raw.index = pd.DatetimeIndex(raw.index).tz_localize(None).normalize()
    return normalize(raw.rename_axis("timestamp").reset_index(), plan)


def demo_bars(plan):
    """Fictitious, deterministic prices. Only called by the explicit demo command."""
    rng = np.random.default_rng(945)
    dates = pd.bdate_range("2015-01-01", periods=2200)
    change = rng.normal(0, 0.9, len(dates)) + 0.14 * np.sin(np.arange(len(dates)) / 25)
    o = 100 + change.cumsum()
    c = o + rng.normal(0, 0.3, len(o))
    df = pd.DataFrame(
        {
            "timestamp": dates,
            "open": o,
            "high": np.maximum(o, c) + 0.2,
            "low": np.minimum(o, c) - 0.2,
            "close": c,
            "volume": 10000,
        }
    )
    return normalize(df, plan)


def day_edges(bars):
    labels = bars.index.strftime("%Y-%m-%d").to_numpy()
    starts = np.r_[0, np.flatnonzero(labels[1:] != labels[:-1]) + 1]
    return labels[starts], np.r_[starts, len(bars)]


def audit(bars):
    days, edges = day_edges(bars)
    gaps = bars.index.to_series().diff().dropna()
    return {
        "first": bars.index[0].isoformat(),
        "last": bars.index[-1].isoformat(),
        "bars": len(bars),
        "days": len(days),
        "median_bars_day": float(np.median(np.diff(edges))),
        "median_gap": str(gaps.median()),
        "max_gap": str(gaps.max()),
        "zero_volume": int((bars.volume == 0).sum()),
    }
