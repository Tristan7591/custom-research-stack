# custom-research-stack

**TickerLab** · Recherche quantitative multi-instruments

Le [guide de confidentialité](SECURITY.md) explique quels fichiers peuvent être publiés, comment activer le contrôle avant commit et ce que vérifie la CI.

Un dépôt Python pour chercher des stratégies sur des barres OHLC, comparer des instruments et décider si une idée mérite un test final indépendant. Le volume est facultatif. Le moteur fonctionne localement. Tu choisis l'identifiant de chaque instrument, ses caractéristiques et la source de prix indépendamment.

**Premier réflexe** — Choisis un univers et note ton hypothèse dans la [fiche d'étude](docs/experience.md) avant de regarder les résultats. Un résultat positif peut encore être rejeté.

## Démarrer en deux minutes

Python 3.11 ou plus récent. Ouvre PowerShell à la racine du dépôt. Les commandes suivantes ne nécessitent aucune modification de la politique d'exécution.

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -e .
& $py -m tickerlab sources
& $py -m tickerlab demo
& $py -m unittest discover -v
```

La commande `demo` utilise uniquement des données fictives déterministes et affiche le chemin du rapport HTML relatif à `studies/DEMO`. Les autres chemins de rapports sont aussi relatifs à leur étude. Sous Linux ou macOS, utilise `python3 -m venv .venv`, puis `source .venv/bin/activate` et remplace `& $py` par `python`. Pour travailler uniquement avec des CSV, `python -m pip install -e .` suffit.

## Faire une première recherche

### N'importe quel instrument

```powershell
& $py -m tickerlab init studies/serie1 "VENUE:ACTIF-01"
# Vérifier la devise, le fuseau, le tick, la quantité et les frais dans le plan
& $py -m tickerlab prepare studies/serie1 --file data/barres.csv
& $py -m tickerlab research studies/serie1
```

Le symbole interne reste stable d'une source à l'autre. Avec un fichier multi-instruments, ajoute `--source-symbol "007"` pour choisir le code exact du fournisseur. Pour réutiliser les mêmes paramètres de marché, ajoute `--instrument data/contrat.toml` à `init`. Les profils sont facultatifs.

Le [guide des sources](docs/sources.md) explique comment mapper les colonnes d'un export, fournir un DataFrame, intégrer une API privée ou installer un adaptateur externe. CSV et JSONL fonctionnent avec l'installation de base. Les adaptateurs Parquet et Yahoo nécessitent leurs dépendances optionnelles.

### Exemple facultatif avec Yahoo

```powershell
& $py -m pip install -e ".[yahoo]"
& $py -m tickerlab init studies/AAPL AAPL --profile equity
& $py -m tickerlab init studies/SPY SPY --profile equity
```

Ouvre les deux fichiers `plan.toml`. Vérifie les frais, le sens autorisé, la taille et la devise. Le profil actions utilise 100 titres, sans vente à découvert. Déclare ta grille avant de lancer les calculs.

```powershell
& $py -m tickerlab prepare studies/AAPL --yahoo --start 2012-01-01 --end 2025-01-01
& $py -m tickerlab prepare studies/SPY --yahoo --start 2012-01-01 --end 2025-01-01
& $py -m tickerlab scan studies/AAPL studies/SPY
```

Le téléchargement journalier via [yfinance](https://ranaroussi.github.io/yfinance/reference/yfinance.price_history.html) utilise des prix ajustés et exclut la date de fin. Vérifie les droits d'usage du fournisseur. En cas d'erreur de certificat sous Windows, ajoute `--windows-ca` aux commandes `prepare --yahoo` pour utiliser les racines publiques approuvées par Windows pendant la requête. Si le service est indisponible, importe un fichier local. Les cours externes peuvent être révisés.

Pour un seul ticker, utilise `& $py -m tickerlab research studies/AAPL`. Pour une crypto spot, remplace le symbole par `BTC-USD` et le profil par `crypto`. Le ticker peut contenir des caractères spéciaux, le chemin du dossier reste libre.

### Exemple facultatif avec Parquet

```powershell
& $py -m pip install -e ".[parquet]"
& $py -m tickerlab init studies/contrat "EXCHANGE:CONTRACT" --profile future
# Adapter studies/contrat/plan.toml au fichier et au contrat
& $py -m tickerlab prepare studies/contrat --file data/contrats.parquet --source-symbol "007"
& $py -m tickerlab research studies/contrat
```

Prépare une série par étude et par fréquence, triée et sans doublons. Les prix sont exprimés en unités de cotation. Les colonnes `symbol` ou `ticker` identifient les instruments. `date`, `datetime`, `time` ou `ts_event` peuvent remplacer `timestamp`. Par défaut, les horodatages sont en ISO 8601. Les horodatages Unix nécessitent une unité explicite dans `--mapping`.

```csv
timestamp,open,high,low,close,volume
2024-01-03T14:30:00Z,100,101,99,100.5,1200
2024-01-03T14:35:00Z,100.5,102,100,101.5,1750
```

Ces deux lignes illustrent le format. La configuration initiale nécessite au moins **1 215 jours de cotation en journalier** ou **1 134 jours observés plus le préchauffage** en intraday. Pour un historique court, redéfinis les horizons *avant* les essais et justifie la perte de précision.

| Profil | Taille initiale | Comment l'adapter |
|---|---:|---|
| `generic` (par défaut) | 1 unité | `QUOTE` désigne la devise de cotation à préciser. Les valeurs sont illustratives. |
| `equity` | 100 titres | Prix ajustés ou politique explicite de gestion des opérations sur titres |
| `crypto` | 0,01 unité | Frais en points de base, taille minimale, devise de cotation |
| `fx` | 10 000 unités | Taille du tick et P&L en devise de cotation, sans conversion automatique |
| `future` | 1 contrat | Renseigner impérativement multiplicateur, tick, frais et méthode de roll |
| `nq` | 1 contrat | Hypothèses de 20 USD par point, tick de 0,25 et 2 ticks par côté. À vérifier avant usage |

**Vérifie les sessions.** Les horodatages sans fuseau utilisent `timezone`. Les jours sont civils dans ce fuseau. Le moteur ne reconstruit ni sessions de nuit, ni rolls, ni jours fériés, ni bougies manquantes. Contrôle les écarts indiqués par `prepare`. Une position peut rester ouverte la nuit. Pour des contrats continus, documente la construction de la série et l'incidence du roll sur les coûts. Un fichier MBO brut doit être traité en amont.

## Lire les résultats

Chaque étude garde un instantané dans `snapshot/`, un journal `history.jsonl` et un dossier par configuration dans `runs/<id>/`. Les études et les fichiers de marché sont exclus de Git.

| Fichier | Question |
|---|---|
| `report.html` | La sélection résiste-t-elle aux coûts et aux périodes difficiles ? |
| `manifest.json` | Quels paramètres, versions et empreintes ont produit ce résultat ? |
| `summary.json` | Quels critères passent ou échouent pour ce ticker ? |
| `folds.csv` | Quelle règle était connue avant chaque fenêtre de test ? |
| `trials.csv` et `candidates.csv` | Comment les variantes et périodes voisines se comportent-elles ? |
| `daily.csv` et `fills.csv` | Comment reconstituer le résultat et les frais ? |
| `batch.json` après `scan` | Quelle est la plus grande p-valeur corrigée de Holm observée pour cet essai ? |

Le rapport individuel juge la politique de sélection glissante. `rule` désigne uniquement son dernier choix. Les performances affichées agrègent plusieurs règles successives. La référence achète la même quantité à chaque fenêtre et ferme la position à sa fin.

**Si tu compares plusieurs tickers**, lis `batch_eligible` dans le résultat de `scan`. Ce contrôle additionnel peut bloquer le test final même si le rapport individuel est favorable. Compare aussi les drawdowns, les expositions et la référence. Des profits en devises ou tailles différentes ne sont pas directement comparables.

### Quand ouvrir la réserve

La commande suivante **consomme la période finale** si les contrôles passent. Exécute-la une seule fois après avoir figé le protocole. Conserve le même dossier de travail et sauvegarde `.tickerlab/` avec les études.

```powershell
& $py -m tickerlab final studies/AAPL
```

Une étude rejetée conserve sa réserve. Une étude admissible produit un rapport dans `runs/<id>/final/` avec une règle figée, sans réoptimisation. Un échec final termine l'expérience. Une nouvelle hypothèse exige une période réellement inédite.

## Étendre le dépôt

- [Méthode, hypothèses statistiques et limites](docs/methode.md)
- [Créer une règle et la vérifier](docs/extension.md)
- [Modèle de fiche de recherche](docs/experience.md)
- [Consignes pour piloter le dépôt avec un agent](AGENTS.md)

Exemple de demande à Codex :

> Étudie AAPL et SPY avec le même protocole déclaré. Vérifie les données, exécute scan, compare les résultats à la référence et détaille les rejets. N'ouvre pas la réserve. Conserve le manifeste et les résultats des deux instruments.

Ce projet de recherche n'envoie aucun ordre. Les exemples de coûts et les seuils sont des hypothèses modifiables. Un résultat historique ne garantit aucune performance future.
