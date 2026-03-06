# Chess Tournament Dashboard

Dashboard web pour suivre les performances d'un joueur d'échecs sur un tournoi Swiss du site [echecs.asso.fr](https://www.echecs.asso.fr).

## Fonctionnalités

- Recherche d'un joueur par nom avec autocomplétion
- **Classement général** et **rang dans la catégorie** (PupM, PupF, BenM, etc.)
- **KPI d'évolution de l'échiquier** par ronde (couleur = résultat)
- **Graphique en ligne** de l'évolution de l'échiquier avec Chart.js
- **Tableau des rondes** : adversaire, ELO, classement adversaire, couleur, résultat, points
- Cache mémoire : un tournoi déjà chargé est instantané au rechargement

## Prérequis

- Python 3.10+
- pip

## Installation

```bash
git clone https://github.com/<your-username>/chess-tournament-dashboard.git
cd chess-tournament-dashboard
pip install -r requirements.txt
```

## Lancement

```bash
python app.py
```

Puis ouvrir **http://localhost:5000** dans le navigateur.

## Utilisation

1. Entrer l'**ID du tournoi** dans le champ dédié (ex: `70442`)
2. Cliquer sur **Charger** — le serveur récupère les données en direct depuis echecs.asso.fr
3. Rechercher un joueur par son nom dans le champ de recherche
4. Le tableau de bord s'affiche automatiquement

> L'ID du tournoi est visible dans l'URL echecs.asso.fr :
> `Resultats.aspx?URL=Tournois/Id/**70442**/70442`

## Architecture

| Fichier | Rôle |
|---|---|
| `app.py` | Serveur Flask — sert la page HTML et expose l'API `/api/tournament` |
| `chess_dashboard.py` | Scraping + parsing des pages echecs.asso.fr (utilisable aussi en CLI) |

## Usage CLI (génération de fichier HTML statique)

```bash
python chess_dashboard.py Tournois/Id/70442/70442 9
# Génère chess_dashboard.html
```

## API

```
GET /api/tournament?id=<tournament_id>
```

Retourne un JSON avec la liste des joueurs et leurs données de rondes.

Les données sont mises en cache en mémoire pour la durée de vie du serveur.
