# QRYA Study Studio

Plateforme web de révision. L'étudiant importe ses cours (PDF, TXT, DOCX, PPTX), génère des quiz, des flashcards et des résumés, puis révise et suit sa progression.

Projet de Master 1 Data Science, UIE (Mali).

Deux moteurs de génération :
- **API externe** (Anthropic ou fournisseur compatible OpenAI), configuré par clé dans `.env`.
- **Modèle perso** (QRYA-GPT, PyTorch CPU), dont l'entraînement est en cours. Il n'est **pas** utilisable aujourd'hui.

## État réel du projet (2 déc. 2026)

| Partie | État |
|---|---|
| Import et extraction de documents (PDF, TXT, DOCX, PPTX) | Fait et testé |
| Authentification, cours, documents, isolation par utilisateur | Fait et testé (SQLite) |
| Quiz, flashcards, résumés, correction, progression, export CSV/Anki/JSON | Fait et testé avec un faux moteur |
| Moteur API | Fait et testé avec un faux transport. **Aucun appel à un vrai fournisseur** (pas de clé) |
| Modèle perso | **Non entraîné pour la génération.** Le moteur est correctement indisponible |
| Interface Next.js | Fait. Vérifiée contre un serveur factice (`dev-mock`), **pas encore contre le vrai backend** |
| PostgreSQL | Migration prévue, **non testée** (Docker non démarré) |
| OCR, audio, vidéo | **Non disponibles** (réponse honnête « non disponible ») |

Tests : backend `pytest` (205 passés, 3 ignorés), ML `pytest ml\tests` (24 passés). Le frontend n'a pas encore de tests automatisés (vérifications : `typecheck`, `lint`, `build`).

Détails : [PROGRESS.md](PROGRESS.md), limites : [docs/LIMITES.md](docs/LIMITES.md).

## Démarrage rapide

Il faut Python 3.13 et Node.js 22. Les commandes sont pour Windows (PowerShell ou cmd), depuis la racine du dépôt.

```powershell
# 1. Configuration (ne jamais commiter .env)
copy .env.example .env

# 2. Backend
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload          # http://127.0.0.1:8000

# 3. Frontend (autre terminal)
cd frontend
npm install
npm run dev                            # http://localhost:3000
```

Pour un démarrage pas à pas, voir [docs/INSTALLATION.md](docs/INSTALLATION.md) et [docs/LANCEMENT.md](docs/LANCEMENT.md). Le parcours étudiant est dans [docs/UTILISATION.md](docs/UTILISATION.md).

## Documentation

| Document | Contenu |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Arborescence, endpoints, pipeline, règles |
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Prérequis et installation |
| [docs/LANCEMENT.md](docs/LANCEMENT.md) | Ordre de lancement et vérifications |
| [docs/UTILISATION.md](docs/UTILISATION.md) | Parcours étudiant |
| [docs/MOTEUR_API.md](docs/MOTEUR_API.md) | Configurer le moteur API |
| [docs/MODELE_PERSO.md](docs/MODELE_PERSO.md) | Brancher le modèle perso |
| [docs/QUALITE_GENERATION.md](docs/QUALITE_GENERATION.md) | Qualité pédagogique des contenus générés (pour l'oral) |
| [docs/LIMITES.md](docs/LIMITES.md) | Limites connues |
| [docs/DEMO.md](docs/DEMO.md) | Démonstration devant l'enseignant |
| [docs/diagrams/architecture.md](docs/diagrams/architecture.md) | Schéma d'architecture |
| [docs/diagrams/pipeline.md](docs/diagrams/pipeline.md) | Schéma du pipeline |
| [backend/app/ai/api_engine/README.md](backend/app/ai/api_engine/README.md) | Moteur API (détail) |
| [ml/README.md](ml/README.md), [ml/PLUGIN_GUIDE.md](ml/PLUGIN_GUIDE.md) | Modèle perso (entraînement, branchement) |
| [frontend/README.md](frontend/README.md) | Frontend (détail) |

## Stack

- Backend : Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, PostgreSQL (ou SQLite en local)
- Frontend : Next.js 16, TypeScript, Tailwind CSS 4, shadcn/ui
- ML : PyTorch (CPU)
- Tests : pytest, ESLint, `tsc`
