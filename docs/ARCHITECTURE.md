# QRYA Study Studio — Architecture (référence des agents)

## Hypothèses
- Machine de dev : Windows 11, Python 3.13, Node 22, Docker, **pas de GPU** → le modèle perso est petit (≈1–10 M paramètres), entraîné sur CPU ; il ne rivalise pas avec un modèle commercial.
- MVP prioritaire : PDF/TXT/DOCX/PPTX. OCR, audio, vidéo = architecture prévue (interfaces + stubs honnêtes qui renvoient « non disponible »), pas de faux résultats.
- Dev : stockage local privé (`backend/storage/`, hors dossier public) derrière l'interface `FileStorage` (évolutif S3). Base : PostgreSQL (docker-compose) ; tests : SQLite via la même couche SQLAlchemy.
- Moteur API : fournisseur configurable par `.env` (`API_ENGINE_PROVIDER`, `API_ENGINE_KEY`, `API_ENGINE_MODEL`). Gemini, Anthropic et OpenAI-compatible supportés. Sans clé : moteur « indisponible », jamais simulé.

## Arborescence
```
QRYA_Study/
├─ README.md, .env.example, docker-compose.yml
├─ docs/
├─ backend/
│  ├─ pyproject.toml / requirements*.txt, alembic.ini, alembic/
│  ├─ app/main.py, core/ (config, security, db, deps, rate_limit, sandbox), api/routes/
│  ├─ app/models/ (SQLAlchemy), schemas/ (Pydantic API), services/
│  ├─ app/storage/ (FileStorage, local)
│  ├─ app/contracts/generation.py  ← CONTRAT FIGÉ
│  ├─ app/documents/ (extraction, cleaning, chunking, retrieval, gemini_media, ocr stub)
│  ├─ app/ai/base.py, registry.py, validation.py
│  ├─ app/ai/api_engine/ (client, prompts, parsing, quotas)
│  ├─ app/ai/custom_engine/adapter.py
│  └─ tests/ (core, documents, ai, custom_engine)
├─ ml/
│  ├─ quiz_qlora/ (plugin.py : connecteur vers le modèle entraîné Qwen2.5-1.5B + QLoRA sur Colab)
│  ├─ checkpoints/quiz-qwen-qlora/ (manifest.json, guichet.json du modèle entraîné)
│  ├─ qrya_gpt/ (tokenizer.py, model.py, dataset.py, train.py, generate.py, evaluate.py — GPT PyTorch)
│  ├─ checkpoints/qrya-gpt-pretrain/ (config.json, metrics.json de l'essai de pré-entraînement CPU)
│  └─ data/, scripts/ (build_dataset.py, check_plugin.py, compare_engines.py), tests/
├─ tests/e2e/ (parcours complet backend + proxy frontend)
└─ frontend/
   ├─ src/app/ (pages Next.js App Router, routes /api/auth/*, proxy /api/proxy/*)
   ├─ src/components/ (interface, graphiques, quiz, flashcards, sélecteur de moteur)
   └─ src/lib/ (client API typé, gestion cache et préférence moteur)
```

## Pipeline
1. `POST /documents` : validation (extension, MIME, taille, magic bytes, nom nettoyé) → stockage privé → statut `uploaded`.
2. Traitement (tâche de fond) : `extract` → `clean` → `chunk` (≈800 car., recouvrement, pages/sections conservées) → `DocumentChunks` → statut `ready` ou `failed` (+ message).
3. `POST /generations` : sélection des chunks (recherche lexicale BM25 ; embeddings plus tard) dans un budget de contexte → `GenerationRequest` → moteur choisi → **validation** (`ai/validation.py` : schéma, réponse correcte, doublons, source existante, cohérence) → sauvegarde.
4. Quiz : `POST /generations/{id}/attempts` (réponses) → correction serveur, score, durée → `QuizAttempts`, `UserProgress`.
5. Les documents sont des **données non fiables** : le prompt les place dans un bloc délimité et le système ignore toute instruction qui s'y trouve.

## Endpoints (préfixe `/api/v1`, JSON, JWT Bearer)
| Domaine | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET/PATCH /me` |
| Cours | `GET/POST /courses`, `GET/PATCH/DELETE /courses/{id}` |
| Documents | `POST /courses/{id}/documents` (multipart), `GET /courses/{id}/documents`, `GET/DELETE /documents/{id}`, `GET /documents/{id}/chunks` |
| Génération | `GET /engines` (disponibilité), `POST /generations`, `GET /generations`, `GET /generations/{id}` |
| Quiz | `POST /generations/{id}/attempts`, `GET /attempts`, `GET /attempts/{id}` |
| Stats | `GET /dashboard`, `GET /progress` |
| Export | `GET /generations/{id}/export?format=csv\|anki\|json` |

`POST /generations` : `{course_id, document_ids[], item_type, count, difficulty, engine: "api"|"custom", section?, language?}`.
Réponse : génération + `items` conformes à `contracts/generation.py`.
Erreurs : `{ "error": {"code": str, "message": str} }`, jamais de trace brute.

## Tables
users, courses, documents, document_chunks, generations, questions, flashcards, quiz_attempts, user_progress (toutes filtrées par `user_id` ; un utilisateur ne lit jamais les données d'un autre).

## Séparation des moteurs
`GenerationEngine` (cf. contrat) : `api` (prompts + client HTTP + parsing JSON + validation) et `custom` (checkpoint PyTorch local). Même entrée, même sortie. `registry.py` expose `get_engine(name)`. Aucun code d'entraînement dans `backend/`.

## Statut d'honnêteté
Chaque fonctionnalité est suivie dans `docs/rapports/PROGRESS.md` : `fait+testé` / `fait non testé` / `à faire` / `stub`.
