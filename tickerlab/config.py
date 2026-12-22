"""Study plans are data. They cannot execute Python expressions."""

import json
import math
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# quantity, multiplier, tick, ticks per side, fee per unit per side, bps per side, shorts
PROFILES = {
    "equity": (100, 1, 0.01, 1, 0.005, 0, False),
    "crypto": (0.01, 1, 0.01, 1, 0, 10, False),
    "fx": (10000, 1, 0.00001, 5, 0, 0, True),
    "future": (1, 1, 0.01, 1, 2, 0, True),
    "nq": (1, 20, 0.25, 2, 2, 0, True),
}


def template(symbol: str, profile: str) -> str:
    q, point, tick, slip, fee, bps, short = PROFILES[profile]
    return f"""# Hypothèses de départ à vérifier pour ce marché et ce courtier.
symbol = {json.dumps(symbol)}
profile = "{profile}"
currency = "USD"
timezone = "UTC"  # dates naïves et regroupement par jour civil
quantity = {q}
point_value = {point}
tick_size = {tick}
slippage_ticks = {slip}
commission = {fee}  # par unité et par côté
fee_bps = {bps}  # points de base du notionnel par côté
allow_short = {str(short).lower()}

# Jours observés. Le test final porte sur un seul horizon.
train_days = 504
test_days = 126
min_folds = 4
families = ["trend", "breakout", "reversion", "momentum"]
lookbacks = [10, 20, 40, 80]  # en barres
min_train_trades = 5
min_oos_trades = 30
min_positive_fraction = 0.5
stress_multiplier = 2.0
block_days = 10
simulations = 2000
alpha = 0.05
seed = 42
"""


@dataclass(frozen=True)
class Plan:
    symbol: str
    profile: str
    currency: str
    timezone: str
    quantity: float
    point_value: float
    tick_size: float
    slippage_ticks: float
    commission: float
    fee_bps: float
    allow_short: bool
    train_days: int
    test_days: int
    min_folds: int
    families: list[str]
    lookbacks: list[int]
    min_train_trades: int
    min_oos_trades: int
    min_positive_fraction: float
    stress_multiplier: float
    block_days: int
    simulations: int
    alpha: float
    seed: int

    @classmethod
    def load(cls, folder: Path):
        raw = tomllib.loads((folder / "plan.toml").read_text(encoding="utf-8-sig"))
        diff = set(raw) ^ {f.name for f in fields(cls)}
        if diff:
            raise ValueError(f"Clés manquantes ou inconnues dans plan.toml : {sorted(diff)}")
        plan = cls(**raw)
        plan.validate()
        return plan

    def validate(self):
        from .signals import RULES

        for key in ("symbol", "profile", "currency", "timezone"):
            val = getattr(self, key)
            if not isinstance(val, str) or not val.strip() or val.strip() != val:
                raise ValueError(f"Champ invalide : {key}")
        if self.profile not in PROFILES or type(self.allow_short) is not bool:
            raise ValueError("Profil ou allow_short invalide")
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as e:
            raise ValueError("Fuseau inconnu, installer tzdata ou corriger timezone") from e
        for key in (
            "quantity",
            "point_value",
            "tick_size",
            "slippage_ticks",
            "commission",
            "fee_bps",
            "stress_multiplier",
            "min_positive_fraction",
            "alpha",
        ):
            v = getattr(self, key)
            if type(v) not in (int, float) or not math.isfinite(v) or v < 0:
                raise ValueError(f"Nombre invalide : {key}")
        if min(self.quantity, self.point_value, self.tick_size) <= 0 or self.stress_multiplier <= 1:
            raise ValueError("Taille, point, tick > 0 et stress_multiplier > 1 exigés")
        for key in (
            "train_days",
            "test_days",
            "min_folds",
            "min_train_trades",
            "min_oos_trades",
            "simulations",
            "block_days",
            "seed",
        ):
            val = getattr(self, key)
            if type(val) is not int or val < (0 if key == "seed" else 1):
                raise ValueError(f"Entier invalide : {key}")
        if self.min_folds < 2 or self.test_days < 5 or self.train_days < self.test_days:
            raise ValueError("Il faut min_folds ≥ 2 et train_days ≥ test_days ≥ 5")
        if not (0 < self.alpha < 1 and 0 <= self.min_positive_fraction <= 1):
            raise ValueError("Seuil statistique ou fraction invalide")
        if self.simulations < 199 or self.block_days > self.test_days // 2:
            raise ValueError("Au moins 199 simulations et blocs ≤ la moitié du test")
        if (
            not isinstance(self.families, list)
            or not self.families
            or any(not isinstance(f, str) or f not in RULES for f in self.families)
        ):
            raise ValueError(f"Familles possibles : {list(RULES)}")
        if (
            not isinstance(self.lookbacks, list)
            or not self.lookbacks
            or any(type(n) is not int or n < 3 for n in self.lookbacks)
        ):
            raise ValueError("Les lookbacks doivent être des entiers ≥ 3")
        for grid in (self.families, self.lookbacks):
            if len(set(grid)) != len(grid):
                raise ValueError("Valeur dupliquée dans la grille")
