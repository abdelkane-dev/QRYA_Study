# QRYA Study Studio

Plateforme web de révision : l'étudiant importe ses cours (PDF, TXT, DOCX, PPTX, et médias avec Gemini), génère des quiz, des flashcards et des résumés, puis révise et suit sa progression.

Projet de Master 1 Data Science, UIE (Mali) — Groupe 3.

Deux moteurs de génération sélectionnables dans l'interface :
- **IA en ligne (`api`)** : Google Gemini, Anthropic ou fournisseur compatible OpenAI (configuré dans `.env`).
- **Modèle QRYA (`custom`)** :
  - **Modèle entraîné (`ml/quiz_qlora/`)** : `Qwen2.5-1.5B-Instruct` spécialisé par fine-tuning QLoRA (`Lamana121/quiz-qwen2.5-1.5b-fr`, servi sur GPU Colab via guichet FastAPI + tunnel Cloudflare) pour générer des QCM et des flashcards.
  - **Modèle PyTorch from-scratch (`ml/qrya_gpt/`)** : implémentation complète des Labs 1 à 3 (tokenizer BPE, embeddings, attention causale multi-têtes, blocs Transformer pré-LN, génération autorégressive).

## Structure du projet

```text
QRYA_Study/
├─ backend/          # API FastAPI, extraction documentaire, moteurs IA, validation, SQLite/PostgreSQL
├─ frontend/         # Interface Next.js 16 (App Router, TypeScript, Tailwind CSS 4, proxy httpOnly)
├─ ml/
│  ├─ qrya_gpt/      # Modèle GPT PyTorch from-scratch (Labs 1-3)
│  ├─ quiz_qlora/    # Plugin du modèle Qwen2.5-1.5B + QLoRA (guichet Colab)
│  └─ checkpoints/   # Manifestes et configurations (quiz-qwen-qlora/, qrya-gpt-pretrain/)
├─ docs/             # Architecture, installation, lancement, soutenance (GUIDE_PRESENTATION.md)
└─ tests/e2e/        # Tests bout en bout backend + proxy frontend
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
