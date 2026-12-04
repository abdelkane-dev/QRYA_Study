# QRYA Study Studio — Architecture (référence des agents)

## Hypothèses
- Machine de dev : Windows 11, Python 3.13, Node 22, Docker, **pas de GPU** → le modèle perso est petit (≈1–10 M paramètres), entraîné sur CPU ; il ne rivalise pas avec un modèle commercial.
- MVP prioritaire : PDF/TXT/DOCX/PPTX. OCR, audio, vidéo = architecture prévue (interfaces + stubs honnêtes qui renvoient « non disponible »), pas de faux résultats.
- Dev : stockage local privé (`backend/storage/`, hors dossier public) derrière l'interface `FileStorage` (évolutif S3). Base : PostgreSQL (docker-compose) ; tests : SQLite via la même couche SQLAlchemy.
- Moteur API : fournisseur configurable par `.env` (`API_ENGINE_PROVIDER`, `API_ENGINE_KEY`, `API_ENGINE_MODEL`). Anthropic et OpenAI-compatible supportés. Sans clé : moteur « indisponible », jamais simulé.

## Arborescence et propriétaires (un fichier = un seul agent)
```
QRYA_Study/
├─ CLAUDE.md, README.md, PROGRESS.md, .env.example, docker-compose.yml      [chef + docs-memory]
├─ docs/                                                                    [docs-memory]
├─ backend/
│  ├─ pyproject.toml / requirements.txt, alembic.ini, alembic/              [backend-core]
│  ├─ app/main.py, core/ (config, security, db, deps), api/routes/          [backend-core]
│  ├─ app/models/ (SQLAlchemy), schemas/ (Pydantic API), services/          [backend-core]
│  ├─ app/storage/ (FileStorage, local)                                     [backend-core]
│  ├─ app/contracts/generation.py  ← CONTRAT FIGÉ                           [chef]
│  ├─ app/documents/ (extraction, cleaning, chunking, retrieval, ocr stub)  [doc-pipeline]
│  ├─ app/ai/base.py, registry.py, validation.py                            [engine-api]
│  ├─ app/ai/api_engine/ (client, prompts, parsing, quotas)                 [engine-api]
│  ├─ app/ai/custom_engine/adapter.py                                       [ml-model]
│  └─ tests/ (par domaine ; chaque agent teste son périmètre)               [propriétaire du code]
├─ ml/qrya_gpt/ (tokenizer, model, dataset, train, generate, evaluate)      [ml-model]
│  ml/data/, ml/checkpoints/, ml/README.md, ml/tests/                        [ml-model]
├─ eval/ (jeu de docs de test, run_comparison.py, rapport)                  [test-runner, phase 7]
└─ frontend/ (Next.js + TypeScript + Tailwind)                              [frontend-dev]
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
Chaque fonctionnalité est marquée dans `PROGRESS.md` : `fait+testé` / `fait non testé` / `à faire` / `stub`.
