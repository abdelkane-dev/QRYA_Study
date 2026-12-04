# Installation

Guide pour Windows 11 (PowerShell). Toutes les commandes sont vérifiées contre les fichiers du dépôt.

## Prérequis

| Outil | Version | Pour |
|---|---|---|
| Python | 3.13 (`requires-python` indique 3.12 minimum) | backend |
| Node.js | 22 | frontend |
| Docker Desktop | récent | base PostgreSQL (facultatif, voir plus bas) |
| Git | récent | cloner le dépôt |

Pas de GPU nécessaire. Le modèle perso tourne sur CPU.

## 1. Fichier de configuration

À la racine du dépôt :

```powershell
copy .env.example .env
```

Le fichier `.env` n'est jamais commité (ignoré par `.gitignore`). Ne mettez aucun secret dans le code.

Réglages utiles :

| Variable | Rôle |
|---|---|
| `SECRET_KEY` | Clé de signature des jetons. Vide en développement (clé aléatoire à chaque redémarrage). **Obligatoire en production** (32 caractères minimum). |
| `DATABASE_URL` | Base de données. Le fichier livré pointe vers PostgreSQL (voir section 3). |
| `API_ENGINE_KEY`, `API_ENGINE_MODEL` | Moteur API. Vides = moteur indisponible (voir [MOTEUR_API.md](MOTEUR_API.md)). |

Générer une clé de signature (optionnel en développement) :

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

## 2. Backend

Depuis la racine :

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

`requirements.txt` inclut les modules documents (`requirements-docs.txt`) et moteur API (`requirements-ai.txt`). Le modèle perso demande en plus PyTorch (voir [MODELE_PERSO.md](MODELE_PERSO.md)).

## 3. Base de données

Deux options.

**Option A : SQLite (testée, la plus simple).** Commentez ou supprimez la ligne `DATABASE_URL=` dans `.env`. Sans cette variable, l'application utilise `backend/qrya_dev.db` (fichier ignoré par git).

**Option B : PostgreSQL via Docker (non testée).** Depuis la racine :

```powershell
docker compose up -d db
```

Cela lance PostgreSQL 16 sur `127.0.0.1:5432` avec les identifiants de `.env`. Le pilote `psycopg` est déjà dans les dépendances. Cette option n'a pas encore été testée de bout en bout.

Dans les deux cas, créez les tables (depuis `backend/`) :

```powershell
alembic upgrade head
```

## 4. Frontend

```powershell
cd frontend
npm install
copy .env.example .env.local
```

`.env.local` est facultatif : la valeur par défaut `http://localhost:8000` convient si le backend tourne en local.

## 5. Vérifier l'installation

Lancer les tests backend (depuis `backend/`) :

```powershell
.venv\Scripts\python -m pytest
```

Lancer les vérifications frontend (depuis `frontend/`) :

```powershell
npm run typecheck
npm run lint
```

Pour lancer l'application, voir [LANCEMENT.md](LANCEMENT.md).
