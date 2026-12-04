# Lancement

Ordre à respecter : configuration, base, migrations, backend, frontend. Les commandes sont à lancer dans l'ordre, depuis la racine du dépôt sauf mention contraire.

## Ordre de démarrage

| # | Étape | Commande | Où |
|---|---|---|---|
| 1 | Configuration | `copy .env.example .env` (une seule fois) | racine |
| 2 | Base PostgreSQL (facultatif) | `docker compose up -d db` | racine |
| 3 | Tables | `alembic upgrade head` | `backend/` |
| 4 | Backend | `uvicorn app.main:app --reload` | `backend/` |
| 5 | Frontend | `npm run dev` | `frontend/` |

Si vous utilisez SQLite, sautez l'étape 2 (voir [INSTALLATION.md](INSTALLATION.md), section 3).

## Backend

```powershell
cd backend
.venv\Scripts\activate
alembic upgrade head
uvicorn app.main:app --reload
```

- API : http://127.0.0.1:8000/api/v1
- Documentation interactive : http://127.0.0.1:8000/docs (désactivée si `APP_ENV=production`)
- `.env` est chargé automatiquement au démarrage d'uvicorn.

Vérification rapide : ouvrir http://127.0.0.1:8000/api/v1/health. La réponse attendue est `{"status": "ok"}`.

Ce démarrage a été vérifié à la main le 2 déc. 2026 (SQLite, upload réel, moteurs indisponibles).

## Frontend

```powershell
cd frontend
npm run dev
```

Ouvrir http://localhost:3000. Le frontend appelle le backend via son propre proxy (`/api/proxy/*`). Si le backend ne répond pas, l'interface affiche « Le serveur QRYA ne répond pas ».

Autres commandes :

| Commande | Rôle |
|---|---|
| `npm run build` puis `npm start` | Version de production locale |
| `npm run lint` | ESLint |
| `npm run typecheck` | Vérification TypeScript |

## Serveur factice (développement seulement)

Pour tester l'interface sans le backend :

```powershell
cd frontend
node dev-mock/server.mjs                  # port 8010
$env:API_URL="http://localhost:8010"; npm run dev
```

Le serveur factice refuse de démarrer avec `NODE_ENV=production`. Ses contenus sont marqués `[DEV MOCK]`. Ne jamais le présenter comme du vrai contenu.

## Tests

```powershell
cd backend
.venv\Scripts\python -m pytest             # suite backend (205 passés, 3 ignorés au dernier relevé)
```

Tests du modèle perso : voir [MODELE_PERSO.md](MODELE_PERSO.md).

## Problèmes fréquents

| Symptôme | Cause probable |
|---|---|
| `définir POSTGRES_USER dans .env` au lancement de Docker | `.env` absent ou variables manquantes |
| Erreur de connexion à la base | PostgreSQL non démarré, ou `DATABASE_URL` incorrect (SQLite sinon) |
| « Le serveur QRYA ne répond pas » | Backend non lancé, ou mauvais `NEXT_PUBLIC_API_URL` / `API_URL` |
| Moteur API « indisponible » | `API_ENGINE_KEY` ou `API_ENGINE_MODEL` vides (comportement attendu) |
| Moteur perso « non entraîné » | Aucun `manifest.json` dans `ml/checkpoints/` (comportement attendu) |
