"""One canonical OHLC schema shared by all sources and by stored snapshots."""

import tomllib
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np
import pandas as pd

from .sources import Provider, Request, fetch

PRICES = ["open", "high", "low", "close"]
STAMPS = ("timestamp", "date", "datetime", "ts_event", "time")


@dataclass(frozen=True)
class Schema:
    columns: dict[str, str] = field(default_factory=dict)
    timezone: str | None = None
    timestamp_unit: str | None = None
    separator: str = ","
    decimal: str = "."

    @classmethod
    def load(cls, path):
        if path is None:
            return cls()
        raw = tomllib.loads(Path(path).read_text(encoding="utf-8-sig"))
        try:
            return cls(**raw)
        except TypeError as e:
            raise ValueError("Clé de correspondance inconnue") from e

    def __post_init__(self):
        if self.timestamp_unit not in (None, "s", "ms", "us", "ns"):
            raise ValueError("timestamp_unit doit être s, ms, us ou ns")
        if (
            not isinstance(self.separator, str)
            or len(self.separator) != 1
            or self.decimal not in (".", ",")
            or self.separator == self.decimal
        ):
            raise ValueError("Séparateurs invalides")
        if self.timezone is not None:
            try:
                ZoneInfo(self.timezone)
            except (TypeError, ZoneInfoNotFoundError) as e:
                raise ValueError("Fuseau de la source inconnu") from e
        allowed = {*PRICES, "timestamp", "volume", "symbol"}
        if not isinstance(self.columns, dict) or self.columns.keys() - allowed:
            raise ValueError("Colonnes cibles invalides")
        if any(not isinstance(v, str) or not v.strip() for v in self.columns.values()):
            raise ValueError("Nom de colonne invalide")
        if len({v.strip().lower() for v in self.columns.values()}) != len(self.columns):
            raise ValueError("Une colonne ne peut pas remplir deux rôles")


def _map(frame, schema):
    df = frame.copy()
    if isinstance(df.index, pd.DatetimeIndex):
        mapped = schema.columns.get("timestamp")
        if mapped and mapped == df.index.name:
            df = df.reset_index()
        elif not mapped and not any(str(c).strip().lower() in STAMPS for c in df.columns):
            df = df.rename_axis("timestamp").reset_index()
    df.columns = [str(c).lower().strip() for c in df.columns]
    rename = {v.strip().lower(): k for k, v in schema.columns.items()}
    if not df.columns.is_unique or rename.keys() - set(df):
        raise ValueError("Colonnes inconnues ou dupliquées")
    df = df.rename(columns=rename)
    if not df.columns.is_unique:
        raise ValueError("Collision de colonnes après renommage")
    stamps = [s for s in STAMPS if s in df]
    if "timestamp" in schema.columns:
        stamps = ["timestamp"]
    if len(stamps) != 1 or not set(PRICES) <= set(df):
        raise ValueError("Format requis : timestamp,open,high,low,close et volume facultatif")
    return df, stamps[0]


def _dates(raw, schema, timezone):
    if schema.timestamp_unit is not None:
        if not raw.astype(str).str.fullmatch(r"[+-]?[0-9]+").all():
            raise ValueError("L'horodatage Unix doit être un entier")
        dates = pd.DatetimeIndex(
            pd.to_datetime(raw.astype("int64"), unit=schema.timestamp_unit, utc=True)
        )
    elif pd.api.types.is_numeric_dtype(raw):
        raise ValueError("Horodatage numérique ambigu. Spécifier timestamp_unit.")
    elif pd.api.types.is_datetime64_any_dtype(raw.dtype):
        dates = pd.DatetimeIndex(raw)
    else:
        text = raw.astype(str).str.strip()
        aware = text.str.contains(r"(?:Z|[+-]\d\d:?\d\d)$", regex=True)
        if aware.any() and not aware.all():
            raise ValueError("Mélange de dates avec et sans fuseau")
        dates = pd.DatetimeIndex(pd.to_datetime(text, format="ISO8601", utc=bool(aware.all())))
    if dates.tz is None:
        dates = dates.tz_localize(
            schema.timezone or timezone, ambiguous="raise", nonexistent="raise"
        )
    return dates.tz_convert(timezone)


def normalize(frame, plan, *, schema=None, source_symbol=None):
    schema = schema or Schema()
    df, stamp = _map(frame, schema)
    identifiers = [col for col in ("symbol", "ticker") if col in df]
    for col in identifiers:
        ids = df[col].astype(str).str.strip()
        if ids.isna().any() or ids.eq("").any():
            raise ValueError("Identifiant manquant dans la source")
        if source_symbol is not None:
            # Explicit, case-sensitive selection before timestamp validation for multi-asset files.
            df = df.loc[ids.eq(source_symbol)]
        elif ids.nunique(dropna=False) != 1 or not ids.str.upper().eq(plan.symbol.upper()).all():
            raise ValueError("Ticker inattendu ou plusieurs tickers. Préciser --source-symbol.")
    if df.empty:
        raise ValueError("Aucune donnée pour cet instrument")
    dates = _dates(df[stamp], schema, plan.timezone)
    if dates.hasnans or not dates.is_unique or not dates.is_monotonic_increasing:
        raise ValueError("Dates absentes, dupliquées ou non triées")
    cols = PRICES + (["volume"] if "volume" in df else [])
    out = df[cols]
    if schema.decimal == ",":
        out = out.apply(lambda col: col.astype(str).str.replace(",", ".", regex=False))
    out = out.astype(float)
    out.index = dates.rename("timestamp")
    # Vendor adjustments may move the close by a few ULPs.
    eps = 8 * np.finfo(float).eps * out[["open", "close"]].abs().max(axis=1)
    invalid = (
        (out.high + eps < out[["open", "close", "low"]].max(axis=1))
        | (out.low - eps > out[["open", "close"]].min(axis=1))
        | ~np.isfinite(out.to_numpy()).all(axis=1)
    )
    if "volume" in out:
        invalid |= out.volume < 0
    if invalid.any():
        raise ValueError(
            f"{int(invalid.sum())} barre(s) OHLC invalide(s), première à {invalid.idxmax()}"
        )
    return out


def load_bars(
    plan,
    *,
    source=None,
    path=None,
    source_symbol=None,
    schema=None,
    start=None,
    end=None,
    windows_ca=False,
    provider: Provider | None = None,
):
    """Fetch once. Use the same selection, mapping and date boundaries for all providers."""
    schema = schema or Schema()
    for bound in (start, end):
        if bound is not None and date.fromisoformat(bound).isoformat() != bound:
            raise ValueError("Dates attendues au format AAAA-MM-JJ")
    if source_symbol is not None and not source_symbol.strip():
        raise ValueError("Symbole source vide")
    request = Request(
        source_symbol or plan.symbol,
        start,
        end,
        Path(path) if path else None,
        schema.separator,
        windows_ca,
    )
    frame, label = fetch(source, request, provider)
    bars = normalize(frame, plan, schema=schema, source_symbol=source_symbol)
    if start:
        bars = bars[bars.index >= pd.Timestamp(start, tz=plan.timezone)]
    if end:
        bars = bars[bars.index < pd.Timestamp(end, tz=plan.timezone)]
    if bars.empty:
        raise ValueError("Aucune barre dans la période demandée")
    return bars, label


def read_file(path: Path, plan):
    return load_bars(plan, path=path)[0]


def yahoo(plan, start, end):
    return load_bars(plan, source="yahoo", start=start, end=end)[0]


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
        "zero_volume": int((bars.volume == 0).sum()) if "volume" in bars else None,
    }
