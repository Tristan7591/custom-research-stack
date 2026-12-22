# Ajouter un signal

Exemple d'hypothèse à consigner avant les tests : une cassure accompagnée d'un volume supérieur à la moyenne des barres précédentes persiste jusqu'à la prochaine ouverture après l'entrée.

Dans `tickerlab/signals.py`, ajoute cette fonction avant la définition de `RULES`.

```python
def volume_breakout(bars, n):
    high = bars.high.rolling(n).max().shift(1)
    low = bars.low.rolling(n).min().shift(1)
    active = bars.volume > bars.volume.rolling(n).mean().shift(1)
    return np.select(
        [active & (bars.close > high), active & (bars.close < low)],
        [1, -1],
        default=0,
    )
```

Puis ajoute après le dictionnaire `RULES` la ligne suivante.

```python
RULES["volume_breakout"] = volume_breakout
```

Déclare l'expérience dans un nouveau plan et réduis la grille aux variantes motivées économiquement.

```toml
families = ["breakout", "volume_breakout"]
lookbacks = [10, 20, 40]
```

Ici, l'exposition revient à zéro en l'absence de signal. Pour isoler l'effet du volume, ajoute aussi une variante avec la **même durée de détention** et sans condition de volume. Le breakout natif conserve sa dernière direction, ce qui en fait une autre référence.

## Vérifier la causalité

Le tableau renvoyé contient une cible par clôture, parmi -1, 0 et 1. Le simulateur gère lui-même le décalage d'exécution. Évite les fenêtres centrées, les décalages négatifs et les transformations calibrées sur l'ensemble des données.

Dans `tests/test_core.py`, ajoute une méthode à `BacktestTests`.

```python
    def test_volume_breakout_is_causal(self):
        cfg = plan(families=["volume_breakout"], lookbacks=[20], allow_short=True)
        bars = demo_bars(cfg)
        bars["volume"] = np.arange(len(bars)) % 31
        full = targets(bars, cfg)["volume_breakout_20"]
        for cut in (50, 201, 611):
            prefix = targets(bars.iloc[:cut], cfg)["volume_breakout_20"]
            np.testing.assert_array_equal(prefix, full[:cut])
```

Exécute `python -m unittest discover -v`. Complète le test avec une série manuelle dont les entrées, sorties et coûts sont connus. Un test de préfixe réussi ne prouve pas à lui seul la causalité d'un signal.

Le fichier `engine.py` pilote les exécutions. `research.py` découpe les périodes et sélectionne les règles. `stats.py` rééchantillonne les séries. `study.py` gère les empreintes et les réserves. Les résultats d'un ancien code restent dans leur dossier.
