# Protocole de recherche

## 1. Séparer les données

`prepare` contrôle les barres, isole les derniers `test_days` jours observés et produit deux fichiers distincts. La recherche ne lit que `development.csv` et les métadonnées. Le générateur fictif est réservé à `demo`. Les barres invalides sont refusées. Une tolérance de quelques unités d'arrondi machine est appliquée aux bornes OHLC des prix ajustés.

Le plan par défaut consacre 504 jours à l'estimation, 126 au test suivant et 126 à la réserve finale. La grille comporte quatre familles et quatre profondeurs en **barres** (10, 20, 40 et 80). Le moteur aligne les fenêtres sur la fin du développement et garde un préchauffage d'au moins une barre de plus que la profondeur maximale. Il exige quatre fenêtres complètes. Exemple de séquence :

```text
             entraînement           test
fenêtre 1    [0, 504)               [504, 630)
fenêtre 2    [126, 630)             [630, 756)
fenêtre 3    [252, 756)             [756, 882)
```

Les indices sont relatifs au premier jour retenu. Les tests ne se chevauchent pas. Une ancienne fenêtre de test peut entrer dans un entraînement ultérieur lorsque son résultat appartient au passé.

## 2. Sélection et exécution

Chaque règle propose une position cible à la clôture. L'ordre est exécuté à l'ouverture suivante. Les indicateurs disposent des barres passées. Chaque segment commence sans position, attend son premier signal, puis liquide à la dernière ouverture. Ce découpage impose un coût de rotation aux frontières. La référence suit le même calendrier, longue à taille fixe.

| Famille | Règle |
|---|---|
| trend | Signe de la différence entre les moyennes de longueur max(2, n // 4) et n |
| momentum | Signe du changement de clôture sur n barres |
| breakout | Franchissement du plus haut ou du plus bas des n barres précédentes, maintien jusqu'au signal opposé |
| reversion | Retour à la moyenne, exposition opposée si le z-score de clôture sort de ±1,5, retour à plat dans la bande |

Quand les ventes à découvert sont désactivées, une cible négative correspond à une position nulle. Un retournement facture deux côtés. Le résultat brut est la variation d'ouverture à ouverture multipliée par la position, la quantité et la valeur du point.

```text
coût par côté = quantité × (commission + valeur du point ×
                  (slippage en ticks × taille du tick + |ouverture| × frais en pb / 10 000))
```

Le moteur retient sur l'entraînement la meilleure moyenne journalière nette divisée par son écart-type, sans annualisation, avec au moins cinq transactions et un score strictement positif. Variance nulle ou quasi nulle, score nul. En cas d'égalité, l'ordre de la grille prévaut. Sans règle éligible, la fenêtre reste à plat. Le drawdown est la baisse maximale du cumul journalier depuis son sommet, zéro initial inclus. Les pertes intrajournalières peuvent être supérieures.

## 3. Mesurer l'incertitude

Le test porte sur **la politique de sélection**. Les autres variantes servent de diagnostics et participent au contrôle des essais multiples. Choisir la meilleure ligne après coup invalide cette interprétation.

1. Aligner les résultats journaliers nets de la politique et de chaque règle fixe sur les mêmes jours hors échantillon.
2. Tirer 2 000 suites de blocs circulaires de dix jours avec remise. Utiliser les mêmes blocs pour chaque colonne, conserver la longueur initiale.
3. Calculer le quantile à 5 % de la moyenne journalière simulée de la politique.
4. Centrer chaque moyenne simulée sur la moyenne observée de sa propre colonne, puis calculer le maximum des valeurs centrées pour chaque tirage.
5. Calculer `p_max` comme (1 + nombre de maxima au moins égaux à la moyenne observée de la politique) / (1 + nombre de tirages). Le test porte sur le profit net **contre zéro**. La référence acheteuse est fournie séparément.
6. Si plusieurs études sont présentées ensemble, `scan` applique en plus la correction séquentielle de Holm à leurs p-valeurs, avec le même seuil alpha. Le moteur conserve la plus grande valeur ajustée pour chaque identifiant de recherche.

Il s'agit d'une approximation sur les séries de résultats déjà obtenues. Elle suppose une dépendance temporelle suffisamment locale et une certaine stabilité. Elle ne refait pas l'apprentissage à chaque tirage. Elle ne couvre pas les hypothèses essayées dans d'autres grilles, le choix a posteriori des tickers ou les essais abandonnés. Consigner ce budget de recherche séparément. Pour approfondir, voir [Bailey et al., The Probability of Backtest Overfitting](https://escholarship.org/uc/item/4w1110bb).

## 4. Décider avant de regarder la fin

Par défaut, le résultat net et sa version à coûts doublés doivent être positifs, au moins 30 transactions doivent avoir eu lieu et au moins la moitié des fenêtres doivent être positives. La borne bootstrap doit être positive, la p-valeur ajustée au plus égale à 0,05 et la dernière sélection éligible. Le test final utilise exactement cette dernière règle pendant un horizon de test.

`final` vérifie les empreintes des données, du code et du plan, recalcule la sélection et contrôle le registre SQLite du répertoire courant. Une période déjà consommée pour ce symbole bloque toute période recouvrante dans ce registre. La consommation précède l'analyse des prix réservés. Une panne ultérieure peut donc consommer le test.

Ce verrou local protège des erreurs courantes. Les fichiers restent lisibles. Un changement de répertoire, de nom de symbole ou une suppression du registre peut contourner la protection. Pour une séparation stricte, faire conserver et évaluer la réserve par un processus indépendant.

## 5. Limites opérationnelles

Les coûts sont linéaires. Il n'y a pas de carnet, ordres limites, exécutions partielles, stops intrabar, emprunt de titres, financement, marges, fiscalité ni contraintes de capital. Les profils ne vérifient pas les règles d'une place de cotation. Le prix ajusté est une approximation pour des transactions à quantité fixe. Aucune position de portefeuille n'est simulée entre plusieurs instruments. Pour une stratégie sensible à la microstructure, valider ensuite avec les données et le modèle d'exécution correspondants.
