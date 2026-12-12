# QRYA Study Studio

Plateforme web de révision : l'étudiant importe ses cours (PDF, TXT, DOCX, PPTX, et médias avec Gemini), génère des quiz, des flashcards et des résumés, puis révise et suit sa progression.

Projet de Master 1 Data Science, UIE (Mali) — Groupe 3.

Deux moteurs de génération sélectionnables dans l'interface :
- **IA en ligne (`api`)** — dossier `backend/app/ai/api_engine/` (`engine.py`, `client.py`, `prompts.py`, `parsing.py`) : appelle Google Gemini, Anthropic ou un fournisseur compatible OpenAI (réglé dans `.env`).
- **Modèle QRYA entraîné (`custom`)** :
  - **Modèle Qwen2.5-1.5B + QLoRA (actif)** — code dans `ml/quiz_qlora/plugin.py`, fiche dans `ml/checkpoints/quiz-qwen-qlora/` (`manifest.json`, `guichet.json`), chargé par `backend/app/ai/custom_engine/adapter.py`. Il interroge `Lamana121/quiz-qwen2.5-1.5b-fr` sur GPU Colab pour générer QCM et flashcards.
  - **Modèle GPT PyTorch from-scratch (architecture complète)** — code dans `ml/qrya_gpt/` (`tokenizer.py`, `model.py`, `dataset.py`, `train.py`, `generate.py`, `evaluate.py`), essai de pré-entraînement dans `ml/checkpoints/qrya-gpt-pretrain/`.

## Carte complète des dossiers et fichiers

```text
QRYA_Study/
├─ backend/
│  ├─ app/main.py                     # Point d'entrée FastAPI
│  ├─ app/api/routes/                 # Endpoints (auth, courses, documents, generations, stats)
│  ├─ app/core/                       # Config, sécurité Argon2/JWT, base SQLite/PostgreSQL, sandbox
│  ├─ app/documents/                  # Extraction (PDF, DOCX, PPTX, TXT, médias), nettoyage, découpage, BM25
│  ├─ app/ai/api_engine/              # Moteur API en ligne (Gemini / Anthropic / OpenAI)
│  ├─ app/ai/custom_engine/adapter.py # Chargeur générique des modèles du dossier ml/
│  ├─ app/ai/validation.py            # Contrôle qualité commun aux deux moteurs
│  └─ app/services/                   # Logique métier (documents, génération, correction quiz, export)
├─ frontend/
│  ├─ src/app/                        # Pages Next.js 16 + proxy /api/proxy/* + routes auth httpOnly
│  └─ src/components/                 # Composants UI (lecteur quiz, flashcards, graphiques, sélecteur moteur)
├─ ml/
│  ├─ quiz_qlora/plugin.py            # Connecteur vers le modèle entraîné Qwen2.5-1.5B + QLoRA (Colab)
│  ├─ checkpoints/quiz-qwen-qlora/    # manifest.json + guichet.json du modèle entraîné
│  ├─ qrya_gpt/                       # Architecture GPT complète en PyTorch (tokenizer BPE, attention, Transformer)
│  ├─ checkpoints/qrya-gpt-pretrain/  # Essai de pré-entraînement CPU
│  └─ scripts/                        # build_dataset.py, check_plugin.py, compare_engines.py
├─ docs/                              # Documentation et guide de soutenance (GUIDE_PRESENTATION.md)
└─ tests/e2e/                         # Tests bout en bout backend + proxy frontend
```

## Démarrage rapide (Git Bash / Windows)

Prérequis : Python 3.13 et Node.js 22.

```bash
# 1. Configuration (une seule fois, ne jamais commiter .env)
cp .env.example .env

# 2. Backend (terminal 1)
cd backend
./.venv/Scripts/python.exe -m alembic upgrade head
./.venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8080

# 3. Frontend (terminal 2)
cd frontend
API_URL="http://127.0.0.1:8080" npm run dev
```

Ouvrir `http://localhost:3000`. Documentation interactive backend : `http://127.0.0.1:8080/docs`.

## Documentation

| Document | Contenu |
|---|---|
| [docs/GUIDE_PRESENTATION.md](docs/GUIDE_PRESENTATION.md) | **Guide complet de soutenance** : explication ligne par ligne du flux de données (entrée → sortie) selon les slides |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Arborescence, endpoints, pipeline |
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Prérequis et installation |
| [docs/LANCEMENT.md](docs/LANCEMENT.md) | Ordre de lancement, ports et vérifications |
| [docs/UTILISATION.md](docs/UTILISATION.md) | Parcours étudiant |
| [docs/MOTEUR_API.md](docs/MOTEUR_API.md) | Configurer le moteur API (Gemini, Anthropic, OpenAI) |
| [docs/MODELE_PERSO.md](docs/MODELE_PERSO.md) | Brancher le modèle QLoRA (Colab) et le modèle `qrya_gpt` |
| [docs/LIMITES.md](docs/LIMITES.md) | Limites connues |
| [docs/DEMO.md](docs/DEMO.md) | Scénario de démonstration devant l'enseignant |
| [docs/diagrams/architecture.md](docs/diagrams/architecture.md) | Schéma d'architecture |
| [docs/diagrams/pipeline.md](docs/diagrams/pipeline.md) | Schéma du pipeline |
| [backend/app/ai/api_engine/README.md](backend/app/ai/api_engine/README.md) | Moteur API (détail) |
| [ml/README.md](ml/README.md), [ml/PLUGIN_GUIDE.md](ml/PLUGIN_GUIDE.md) | Modèle perso (entraînement, plugin) |
| [frontend/README.md](frontend/README.md) | Frontend (détail) |

## Stack

- Backend : Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, SQLite / PostgreSQL
- Frontend : Next.js 16, TypeScript, Tailwind CSS 4, shadcn/ui
- ML : PyTorch (CPU) + Qwen2.5-1.5B QLoRA (via guichet Colab)
- Tests : pytest (backend + ML + e2e), ESLint, `tsc`
