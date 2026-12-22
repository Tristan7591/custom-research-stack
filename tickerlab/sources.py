"""Raw adapters. Only explicitly selected, installed providers are loaded."""

import json
import re
from dataclasses import dataclass
from datetime import date
from importlib.metadata import entry_points
from pathlib import Path
from typing import Protocol

import pandas as pd

from .trust import windows_ca


@dataclass(frozen=True)
class Request:
    symbol: str
    start: str | None = None
    end: str | None = None
    path: Path | None = None
    separator: str = ","
    windows_ca: bool = False


class Provider(Protocol):
    def __call__(self, request: Request) -> pd.DataFrame: ...


def csv_bars(request):
    # Preserve leading zeros in identifiers and exact integer nanosecond timestamps.
    return pd.read_csv(request.path, sep=request.separator, dtype=str, keep_default_na=False)


def parquet_bars(request):
    return pd.read_parquet(request.path)


def jsonl_bars(request):
    with request.path.open(encoding="utf-8-sig") as stream:
        return pd.DataFrame.from_records(json.loads(line) for line in stream if line.strip())


def yahoo_bars(request):
    import yfinance as yf

    if not request.start or not request.end or date.fromisoformat(request.end) > date.today():
        raise ValueError("Yahoo attend --start et --end, fin exclusive au plus tard aujourd'hui")
    with windows_ca(request.windows_ca):
        raw = yf.Ticker(request.symbol).history(
            start=request.start,
            end=request.end,
            interval="1d",
            auto_adjust=True,
            actions=False,
            raise_errors=True,
        )
    if raw.empty:
        raise ValueError("Yahoo n'a renvoyé aucune barre")
    # Daily labels represent the exchange date, not an instant in UTC.
    raw.index = pd.DatetimeIndex(raw.index).tz_localize(None).normalize()
    return raw


FILES = {"csv": csv_bars, "parquet": parquet_bars, "jsonl": jsonl_bars}
BUILTINS = {**FILES, "yahoo": yahoo_bars}


def available():
    return sorted(set(BUILTINS) | {p.name for p in entry_points(group="tickerlab.sources")})


def fetch(name: str | None, request: Request, provider: Provider | None = None):
    """Return a frame and a safe provenance label. Do not persist local paths or plugin options."""
    if not name:
        if request.path is None or request.path.suffix.lower()[1:] not in FILES:
            raise ValueError("Spécifier --source ou un fichier CSV, Parquet ou JSONL")
        name = request.path.suffix.lower()[1:]
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", name):
        raise ValueError("Nom de source invalide")
    if name in FILES and request.path is None:
        raise ValueError("Cette source requiert --file")
    if name == "yahoo" and request.path is not None:
        raise ValueError("Yahoo ne prend pas de fichier en entrée")
    if request.windows_ca and name != "yahoo":
        raise ValueError("--windows-ca est réservé à Yahoo")
    if (
        request.start
        and request.end
        and date.fromisoformat(request.start) >= date.fromisoformat(request.end)
    ):
        raise ValueError("La fin exclusive doit suivre le début")
    if name in BUILTINS:
        if provider is not None:
            raise ValueError("Nom de source réservé")
        provider = BUILTINS[name]
    if provider is None:
        candidates = list(entry_points(group="tickerlab.sources", name=name))
        if len(candidates) != 1:
            raise ValueError("Source inconnue ou ambiguë. Consulter tickerlab sources.")
        provider = candidates[0].load()
    frame = provider(request)
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("Une source doit renvoyer un DataFrame")
    label = "Yahoo 1d ajusté" if name == "yahoo" else name
    if request.start or request.end:
        label += f" [{request.start or '…'}, {request.end or '…'})"
    return frame, label
