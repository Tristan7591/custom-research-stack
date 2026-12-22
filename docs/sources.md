# Brancher un instrument et une source

Le plan décrit l'instrument et les hypothèses d'exécution. L'adaptateur fournit des barres. Le moteur traite une série normalisée par étude, sans consulter le fournisseur pendant la recherche ni pendant le test final.

## Choisir un identifiant stable

Utilise un identifiant durable, par exemple `PLACE:SERIE-01`. Pour distinguer des instruments qui partagent un code, précise la place, le sous-jacent ou l'échéance. Le registre de test final compare les identifiants internes en majuscules. Deux noms qui ne diffèrent que par la casse partagent donc le même verrou. Garde le même identifiant interne si tu changes de fournisseur pour le même instrument. Le code fournisseur peut être différent.

```sh
python -m tickerlab init studies/serie "PLACE:SERIE-01"
python -m tickerlab prepare studies/serie --file data/series.csv --source-symbol "007"
python -m tickerlab research studies/serie
```

En l'absence de profil, `init` crée un plan générique. Il n'y a aucune déduction à partir du ticker. Le tag `profile` d'un plan existant est informatif. Les préréglages historiques restent disponibles pour initialiser des études. Vérifie les valeurs dans `plan.toml` avant tout calcul. Les montants sont en devise de cotation. Le moteur suppose une valeur du point fixe et un résultat linéaire en variation de prix.

### Réutiliser une fiche de contrat

Exemple fictif à enregistrer dans `data/contrat.toml` :

```toml
currency = "EUR"
timezone = "Europe/Paris"
quantity = 2
point_value = 10
tick_size = 0.05
slippage_ticks = 1
commission = 0.7
fee_bps = 0.0
allow_short = true
```

```sh
python -m tickerlab init studies/autre "PLACE:SERIE-02" --instrument data/contrat.toml
```

Chaque clé de la fiche remplace la valeur correspondante du préréglage. Ces valeurs sont copiées au moment de la création. Modifier la fiche ensuite ne change pas les études existantes. Les coûts sont définis par côté. Le profil générique utilise une unité, un point à 1, un tick de 0,01, un tick de glissement et un point de base par côté. Ce sont des valeurs d'exemple.

## Adapter un export

`python -m tickerlab sources` liste les formats intégrés et les extensions installées. L'inférence par extension se limite à `.csv`, `.parquet` et `.jsonl`. Pour un fichier portant une autre extension, précise le format avec `--source csv`, par exemple.

Exemple de fichier multi-instruments à colonnes personnalisées, volontairement trop court pour un backtest :

```text
instrument;epoch;O;H;L;C
007;1706745600000;11;12;10;11,5
008;1706745600000;99;101;98;100
007;1706832000000;12;13;11;12,5
```

Fichier `data/format.toml` :

```toml
separator = ";"
decimal = ","
timestamp_unit = "ms"

[columns]
timestamp = "epoch"
symbol = "instrument"
open = "O"
high = "H"
low = "L"
close = "C"
```

```sh
python -m tickerlab prepare studies/autre --source csv --file data/export.txt --mapping data/format.toml --source-symbol "007"
```

- Les clés de gauche désignent les champs attendus. À droite, indique les noms du fournisseur. Les champs déjà au format standard ne nécessitent aucune entrée. Le volume est facultatif. En son absence, aucune valeur n'est inventée. Une stratégie qui utilise le volume a besoin d'une série qui le fournit.
- Sans code explicite, une colonne `symbol` ou `ticker` doit contenir un seul identifiant correspondant au plan. `--source-symbol` sélectionne le code exact, casse comprise, avant la vérification des doublons. Conserve les identifiants comme chaînes si les zéros initiaux comptent. S'il n'y a aucun identifiant dans les données, fournis exclusivement les barres d'un seul instrument.
- Les horodatages Unix sont des entiers UTC avec une unité déclarée, parmi `s`, `ms`, `us` et `ns`. Pour des dates ISO sans fuseau, omets `timestamp_unit` et précise éventuellement `timezone = "Asia/Tokyo"` avant `[columns]`. Le fuseau du plan détermine ensuite les regroupements journaliers. Les dates déjà zonées gardent leur instant.
- `--start` inclut la première date et `--end` exclut la borne finale, dans le fuseau du plan. La sélection des dates s'applique à toutes les sources. Fournis une seule fréquence par série, sans doublons, dans l'ordre chronologique. Les événements bruts, carnets et ticks nécessitent une agrégation préalable.
- Yahoo utilise la syntaxe du fournisseur, des barres journalières ajustées et les deux dates. L'alias `--yahoo` reste disponible. La couverture dépend du fournisseur. Le nom de l'adaptateur et les dates figurent dans les métadonnées. Le chemin du fichier, la fiche et le code fournisseur ne sont pas copiés dans le manifeste par la CLI.

## Utiliser un DataFrame sans fichier source

Un DataFrame avec un DatetimeIndex ou une colonne temporelle et quatre colonnes de prix peut être fourni directement. La fonction suivante prépare une étude à partir d'un tableau en mémoire.

```python
from pathlib import Path
from tickerlab import study

def import_frame(frame):
    folder = Path("studies/memory")
    study.init(folder, "PLACE:SERIE-03", instrument="data/contrat.toml")
    study.prepare(folder, frame)
    return study.run(folder)
```

Pour un client Python existant, passe une fonction à `load_bars`. Elle reçoit un objet `Request` avec le symbole demandé au fournisseur, les dates optionnelles et le chemin éventuel. Elle doit renvoyer un DataFrame. Le même contrôle OHLC est appliqué à tous les adaptateurs.

```python
from pathlib import Path
from tickerlab import study
from tickerlab.config import Plan
from tickerlab.data import Schema, load_bars

def import_feed(client):
    folder = Path("studies/feed")
    study.init(folder, "PLACE:SERIE-04", instrument="data/contrat.toml")
    plan = Plan.load(folder)

    def fetch(request):
        return client.bars(request.symbol, start=request.start, end=request.end)

    bars, label = load_bars(
        plan,
        source="deskfeed",
        source_symbol="VENDOR_04",
        provider=fetch,
        schema=Schema(columns={"timestamp": "bar_time"}),
        start="2015-01-01",
        end="2025-01-01",
    )
    return study.prepare(folder, bars, label)
```

Adapte l'appel `client.bars` à ton SDK. Le lecteur de données doit rester indépendant de la sélection de stratégies.

## Réutiliser un adaptateur en ligne de commande

Dans un paquet Python séparé et installé dans le même environnement, expose une fonction de module qui reçoit `request` et renvoie le tableau. Déclare-la dans le `pyproject.toml` de ce paquet :

```toml
[project.entry-points."tickerlab.sources"]
deskfeed = "my_provider:load_bars"
```

```sh
python -m tickerlab sources
python -m tickerlab init studies/feed_cli "PLACE:SERIE-05" --instrument data/contrat.toml
python -m tickerlab prepare studies/feed_cli --source deskfeed --source-symbol VENDOR_05 --start 2015-01-01 --end 2025-01-01
```

Choisis un nom en minuscules commençant par une lettre et composé de lettres ASCII, chiffres, tirets ou soulignés. Les noms intégrés sont réservés et les doublons externes sont refusés. Une extension a les droits du processus Python. Installe uniquement du code de confiance et fournis les secrets via le mécanisme de ton client. Si la source change, crée une nouvelle étude avec le même identifiant interne, conserve les empreintes des données et garde le même registre local de tests finaux.
