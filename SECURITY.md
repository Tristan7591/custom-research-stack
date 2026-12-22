# Confidentialité et sécurité

## Avant de publier

Conserve tes données et identifiants en dehors des sources. Les fichiers d'étude contiennent les cours, les symboles, les paramètres, les horodatages et les résultats. Les rapports peuvent révéler une stratégie. Le registre local ne chiffre pas les données.

Le fichier `.gitignore` exclut tout par défaut. Les exceptions concernent uniquement la documentation, les sources Python, les tests, les outils de contrôle, le hook Git, le workflow et les fichiers de configuration du projet. Les répertoires de données et de résultats restent privés, y compris les études créées sous des noms personnalisés. Ne mets aucun contenu privé dans un fichier autorisé.

Après un clonage, lis le hook et le script de contrôle, puis active-les pour ce dépôt depuis la racine Git.

```sh
git config --local core.hooksPath .githooks
git status --short
git diff --cached --stat
python -I tools/check_publication.py
```

Le contrôle lit les objets de l'index Git, y compris les fichiers ajoutés de force. Il refuse les fichiers non autorisés, les liens symboliques, les sources de dépendances inattendues et plusieurs motifs de chemins locaux, adresses électroniques et secrets. Le hook utilise également [Gitleaks](https://github.com/gitleaks/gitleaks) si son exécutable est disponible. Relis le diff complet localement avant de pousser. Tout nouveau type de fichier public demande de mettre à jour à la fois les règles Git et le contrôle de publication.

Ces vérifications ne détectent pas tous les secrets. Un hook reste local et peut être contourné. Un fichier déjà suivi reste suivi même après ajout dans les exclusions.

## Intégration continue

Une extension Python installée s'exécute avec les droits de ton compte. Vérifie sa provenance et son code avant toute utilisation. La commande `sources` liste les points d'entrée sans charger leur code. Les fichiers de configuration TOML décrivent des données, sans import de module. Ne mets aucun identifiant privé dans un nom de source ou de ticker. Configure les clés d'une API dans le gestionnaire de secrets de son client.

La CI s'exécute sur les demandes de fusion, les envois sur main et les lancements manuels. Les actions sont référencées par empreinte de commit. Le jeton GitHub dispose de la lecture du contenu et les identifiants Git ne sont pas conservés après le checkout. Aucun secret utilisateur ni historique de marché n'est requis.

Le premier travail contrôle les fichiers suivis et lance Gitleaks sur l'historique accessible depuis le commit. Les suivants testent Python 3.11, 3.13 et 3.14 avec `uv.lock`, vérifient le formatage, exécutent la démo synthétique et inspectent le contenu du paquet Python. Aucun résultat de recherche n'est mis en ligne comme artefact. La CI intervient **après** réception du code par GitHub.

Pour reproduire les contrôles avec uv et Python 3.11 ou supérieur dans un clone de travail :

```sh
uv sync --locked --all-extras
uv run --no-sync ruff check tickerlab tests tools
uv run --no-sync ruff format --check tickerlab tests tools
uv run --no-sync python -m unittest discover -v
uv run --no-sync python -m tickerlab demo
```

Pour actualiser les dépendances, examiner les modifications de `pyproject.toml` et de `uv.lock` ensemble. Vérifier les nouvelles empreintes auprès des projets officiels. Les téléchargements Yahoo sont facultatifs et transmettent au fournisseur le symbole et la période demandés. Les études sur fichier et la démo ne nécessitent aucun téléchargement de cours.

## Incident

Si une clé a été exposée, révoque-la ou remplace-la immédiatement auprès du fournisseur. Vérifie ensuite les journaux, les copies et l'historique concernés. Ne publie jamais de jeton, de jeu de données ni de chemin personnel dans un ticket. Utilise le canal privé du mainteneur pour tout signalement sensible.
