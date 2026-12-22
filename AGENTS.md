# Travailler dans TickerLab

- Exécuter les commandes depuis la racine pour conserver le même registre local.
- Avant la recherche, relever le protocole dans docs/experience.md, les hypothèses de coûts et le nombre d'essais. Demander les précisions qui changent l'interprétation si elles sont indisponibles.
- Utiliser la CLI. Quand plusieurs instruments font partie du même essai, lancer scan avec la liste complète.
- Réserver les données fictives à demo et aux tests. Ne jamais présenter ces résultats comme des résultats de marché.
- Pour une recherche, lire les métadonnées et les rapports de développement. Garder reserved.csv hors de la recherche. Utiliser final uniquement quand l'objectif inclut explicitement l'évaluation finale.
- Ne pas optimiser sur les périodes déjà évaluées puis les qualifier d'inédites. Rapporter les échecs et les dérogations au protocole.
- Pour une nouvelle règle, ajouter des tests de causalité et de coûts. Exécuter python -m unittest discover -v.
- Conserver les données privées, les clés, les caches et les registres hors du dépôt Git.
