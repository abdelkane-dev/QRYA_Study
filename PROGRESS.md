
## État global (table de synthèse, 2 déc. 2026)

Légende : `fait+testé` / `fait non testé` / `à faire` / `stub` (détails dans les sections ci-dessous).

| Domaine | Fonctionnalité | État |
|---|---|---|
| Documents | Extraction PDF, TXT, DOCX, PPTX ; nettoyage ; découpage | fait+testé |
| Documents | OCR (pytesseract / RapidOCR) | fait non testé (non installé) |
| Documents | Images, audio, vidéo | stub (« non disponible ») |
| Documents | Embeddings (recherche sémantique) | à faire |
| Moteur API | Client, prompts, parsing, validation (faux transport) | fait+testé |
| Moteur API | Appel d'un vrai fournisseur | fait non testé (pas de clé) |
| Modèle perso | Architecture GPT, tokenizer, entraînement, plugin | fait+testé |
| Modèle perso | Modèle entraîné pour la génération pédagogique | à faire (coéquipier) |
| Modèle perso | Moteur `custom` dans l'application | indisponible (aucun modèle déposé) |
| Backend | Auth, cours, documents, génération, quiz, stats, export | fait+testé (SQLite) |
| Backend | PostgreSQL (migration et démarrage) | fait non testé (Docker non démarré) |
| Backend | Traitement en tâche de fond robuste (file persistante) | à faire |
| Backend | Limitation de débit (connexion, génération) | à faire |
| Frontend | Toutes les pages, client API, sélecteur de moteur | fait ; testé contre dev-mock |
| Frontend | Intégration avec le vrai backend | fait non testé |
| Frontend | Tests automatisés (unitaires, e2e) | à faire |
| Docs | README, `docs/` (installation, lancement, utilisation, moteurs, limites, démo, diagrammes) | fait (2 déc. 2026) |

## Documents (doc-pipeline) — `backend/app/documents/`
Tests : `cd backend && ..\.venv-docs\Scripts\python -m pytest tests/documents` -> 60 passed (PyMuPDF 2.2, python-docx 1.2.0, python-pptx 1.0.2).
Dépendances : `backend/requirements-docs.txt`. Venv local `.venv-docs/` (à ignorer par git).

| Fonction | Statut |
|---|---|
| Extraction PDF (pages, page scannée -> warning), TXT (utf-8/cp1252/utf-16/BOM), DOCX (titres = sections, tableaux), PPTX (diapo = page, notes) | fait+testé (fichiers réels générés) |
| Fichier corrompu/vide/binaire/protégé -> `ExtractionError` (codes stables) | fait+testé |
| Nettoyage (NFKC, en-têtes/pieds répétés, numéros de page, césures, espaces, paragraphes) | fait+testé |
| Découpage ~800 car., recouvrement ~100, coupe aux phrases, page/section conservées | fait+testé |
| `process_file(path, extension, document_id, *, max_pages, max_text_chars, max_file_bytes, chunk_size, overlap, ocr)` -> `ProcessedDocument(chunks, page_count, warnings)` | fait+testé |
| Limites de sécurité (pages, texte, taille fichier) | fait+testé |
| `select_chunks(chunks, query, max_chars)` BM25 + échantillon réparti sans query, interface `Retriever` | fait+testé |
| OCR (interface `OcrEngine`, appelé sur pages PDF vides si un moteur est passé) | fait+testé avec faux moteur ; pytesseract/RapidOCR **fait non testé** (non installés) |
| Images (png/jpg) et audio/vidéo | stub honnête : `ocr_unavailable` / `transcription_unavailable` |
| Embeddings | à faire (brancher un `Retriever`) |

Limites connues : le nettoyage retire une ligne en haut/bas de page si elle se répète (chiffres masqués) sur >=50 % des pages (pages >= 5 lignes seulement) ; une césure « peut-\nêtre » est recollée en « peutêtre ». Codes d'erreur : corrupt_file, encrypted_file, too_many_pages, text_too_large, file_too_large, empty_file, file_not_found, no_text, unsupported_format, ocr_unavailable, transcription_unavailable, processing_error.

## Moteur API (engine-api) — `backend/app/ai/` (hors `custom_engine/`)
Tests : `cd backend && ..\.venv-ai\Scripts\python -m pytest tests/ai` -> 78 passed ; `mypy app/ai` -> 0 erreur. Dépendances : `backend/requirements-ai.txt`. Venv local `.venv-ai/` (à ignorer par git). Doc : `backend/app/ai/api_engine/README.md`.

| Fonction | Statut |
|---|---|
| Config env (provider, clé, modèle, base_url https, timeout, retries <=5, RPM, plafond tokens), clé jamais loguée/renvoyée | fait+testé |
| Client httpx, adaptateurs anthropic + openai_compatible, retries/backoff 429/5xx/timeout, erreurs `EngineError` (not_configured, timeout, quota_exceeded, provider_error, invalid_output) | fait+testé avec `httpx.MockTransport` (tests uniquement) |
| Prompts mcq/true_false/open/flashcard/summary, bloc « données non fiables » à nonce aléatoire, consigne anti-injection, citation chunk_id/page | fait+testé (structure du prompt) |
| Parsing JSON robuste (balises, texte autour, JSON partiel -> erreur claire), conversion `GenerationResult`, usage/latence, coût si tarifs configurés | fait+testé |
| `ApiEngine` : indisponible sans clé, lots, relance si JSON invalide, résultat partiel si un lot échoue, budget de contexte | fait+testé (faux transport) |
| `validation.validate_result` (schéma, type, cohérence réponse/explication, doublons, sources réelles, nombre d'items) | fait+testé |
| `registry` : `get_engine`, `list_engines`, import tolérant du moteur custom (absent -> « indisponible » + raison) | fait+testé (custom_engine absent à ce jour) |
| Appel d'un VRAI fournisseur | **non testé** : aucune clé API disponible |

Reste à faire : tester avec une vraie clé (`API_ENGINE_*`) ; vérifier l'id du modèle chez le fournisseur ; ajouter les variables dans `.env.example` (chef) ; le cout dépend de `API_ENGINE_PRICE_*` (aucun tarif codé).

## Backend (backend-core) — `backend/app/{main,core,api,models,schemas,services,storage}`, `alembic/`
Tests : `cd backend && .venv\Scripts\python -m pytest tests/core` -> 63 passed ; suite complète `pytest` -> 205 passed, 3 skipped (custom_engine : torch absent). Venv `backend/.venv` (`pip install -r requirements.txt`, inclut docs + ai).
Lancer : `alembic upgrade head` puis `uvicorn app.main:app --reload` (depuis `backend/`). Docs OpenAPI : `/docs` (désactivées en production).

| Fonction | Statut |
|---|---|
| FastAPI `/api/v1`, erreurs uniformes `{"error":{"code","message"}}` (404/405/422/500 inclus, jamais de trace), CORS configurable, journal d'accès sans corps/jeton/query | fait+testé |
| Auth : register/login/logout/GET+PATCH `/me`, argon2id, JWT HS256 (alg fixe), logout et changement de mot de passe = révocation (`token_version`), message identique email inconnu / mauvais mot de passe | fait+testé |
| Isolation stricte par `user_id` (ressource d'un autre -> 404) sur cours, documents, passages, générations, export, tentatives, stats | fait+testé |
| 9 tables SQLAlchemy 2 + migration Alembic `0001_initial` (FK CASCADE, CHECK statuts, index) | fait+testé sur SQLite (upgrade = modèles, downgrade OK) ; **PostgreSQL non testé** (Docker non démarré) |
| Cours CRUD paginé | fait+testé |
| Upload : extension pdf/txt/docx/pptx, taille max (`MAX_UPLOAD_MB`, + middleware 413 même sans Content-Length), magic bytes (PDF, ZIP OOXML + marqueurs, anti zip-bomb, txt sans binaire), nom nettoyé, clé de stockage serveur (anti path traversal), `FileStorage` local privé | fait+testé |
| Traitement en tâche de fond (`process_file` doc-pipeline) : uploaded -> processing -> ready/failed + message ; erreurs internes masquées | fait+testé (faux traitement + 1 test avec le vrai pipeline TXT) |
| Génération : chunks des documents prêts -> `select_chunks` -> moteur -> `validate_result` + garde-fous serveur -> questions/flashcards ; échecs moteur enregistrés (historique) ; `GET /engines` via `list_engines()` ; moteur indisponible -> 409 `engine_unavailable` ; timeout 504, quota 429, sortie invalide 502 | fait+testé avec FAUX MOTEUR (tests uniquement) + vraie validation app.ai |
| `hide_answers=true` sur le détail d'une génération (mode quiz) | fait+testé |
| Export csv (anti injection de formules) / anki (TSV) / json | fait+testé |
| Quiz : correction serveur (mcq insensible à la casse, vrai/faux, ouvertes = auto-évaluation), score, non répondues, durée ; historique `/attempts` ; `user_progress` mis à jour dans la même transaction | fait+testé |
| `/dashboard` et `/progress` (par cours, par jour, par type) calculés depuis la base | fait+testé |
| `.env` chargé dans `os.environ` au démarrage uvicorn (les moteurs lisent os.environ) | fait+testé |
| Vérif. app réelle (uvicorn + Alembic SQLite) : inscription, cours, upload réel -> ready (5 passages), .exe refusé 415, moteurs indisponibles expliqués, logout | fait (manuel, 02/12/2026) |
| Génération réelle avec un vrai moteur | **non testé** (pas de clé API, torch absent) |
| Limitation de débit (login, génération), tâches de fond robustes (file Redis/Celery), stockage S3 | à faire |

## Modèle perso (ml-model) — `ml/`, `backend/app/ai/custom_engine/`
**Modèle NON entraîné pour la génération pédagogique ; emplacement d'accueil prêt.** Entraînement et intégration réelle confiés au coéquipier (décision utilisateur, 2 déc. 2026).
Venv : `.venv-ml/` (torch 2.15.0+cpu, pydantic 2.14.4, pytest 9.2.0). Guide : `ml/PLUGIN_GUIDE.md`, `ml/README.md`.
Tests : `.venv-ml\Scripts\python -m pytest ml\tests` -> 24 passed ; `cd backend; ..\.venv-ml\Scripts\python -m pytest tests\custom_engine` -> 16 passed (aussi 16 passed avec `backend\.venv` sans torch).

| Fonction | Statut |
|---|---|
| Adaptateur `CustomEngine` : détection auto de `ml/checkpoints/*/manifest.json`, validation (champs, chemins relatifs, entrypoint dans `ml/`, dépendances), torch paresseux, validation contrat, sources, `invalid_output` | fait+testé |
| Sans modèle déposé : `is_available()` = (False, « Modèle perso non entraîné : aucun modèle déposé… ») | fait+testé (dépôt réel) |
| `ml/scripts/check_plugin.py` (OK/ERREUR, génération réelle validée par le contrat) | fait ; exécuté : « NON CONFORME — aucun modèle déposé » (attendu) |
| Tokenizer BPE octet + jetons de format ; GPT décodeur (pré-LN, attention causale multi-têtes, GELU, weight tying) | fait+testé |
| Données : corpus FR rédigé localement (70 sections, ~5 000 mots) + 2 852/254 paires synthétiques par gabarits | fait (exécuté) |
| `train.py` (AdamW, warmup+cosinus, clipping, perte masquée, checkpoints, reprise, CSV, manifest auto) | fait ; testé sur mini-lot |
| Essai pré-entraînement `tiny` 967 936 param., 400 pas : perte val 4,364 (ppl ≈ 78,6) ; non utilisable par l'app (pas d'étape instruct, pas de manifest) | fait (essai réel) |
| Étape instruct, `evaluate.py` sur modèle instruct, chiffres de % sorties valides | à faire (coéquipier) |
| `generate.py` (température, top-k/top-p, décodage contraint) | fait ; testé mécaniquement (modèle non entraîné) |

## Frontend (frontend-dev) — `frontend/`
Next.js 16.5 (App Router) + TypeScript strict + Tailwind 4 + shadcn/ui (Radix) + motion 14. Vérifs (2 déc. 2026) : `npx tsc --noEmit` OK, `npx eslint .` OK (0 erreur), `npx next build` OK. Rendu vérifié dans le navigateur intégré (desktop + mobile 375 px) contre `frontend/dev-mock/` (serveur factice DEV UNIQUEMENT), **pas encore contre le vrai backend**.

| Fonction | Statut |
|---|---|
| Client API typé `src/lib/api.ts` aligné sur `schemas/*.py` + contrat ; erreurs `{"error":{code,message}}` en français | fait ; testé contre dev-mock |
| Auth : JWT en cookie httpOnly via routes Next, proxy `/api/proxy/*` (Bearer, anti-CSRF, 401 -> reconnexion), routes privées (`src/proxy.ts`) | fait+testé (dev-mock : inscription, redirections) |
| Sélecteur de moteur en un clic (barre du haut, `GET /engines`, indisponible grisé + raison, choix mémorisé localStorage, défaut de l'assistant) | fait ; testé dev-mock (custom indisponible) |
| Dashboard, cours (CRUD), import documents (glisser-déposer, progression, statut rafraîchi 3 s, erreurs) | fait ; testé dev-mock |
| Assistant de génération, lecteur de quiz (validation, correction, sources, score, recommencer) | fait ; testé dev-mock (QCM) |
| Flashcards (retourner, su / à revoir, en session uniquement : pas d'endpoint de suivi), résumé, historique, correction, progression (graphiques SVG), profil, export CSV/Anki/JSON | fait non testé dans le navigateur |
| Tests automatisés frontend e2e | à faire |
| Tests unitaires `safeNext` (`npm test`, runner Node natif, 3 tests) | fait (exécuté : 3/3) |

**Correctifs de l'audit sécurité (2 déc. 2026)** — vérifiés : `tsc --noEmit` OK, `eslint .` OK, `next build` OK, `npm test` 3/3 ; en-têtes constatés par `curl` sur `next start` ; page de connexion et dashboard affichés sans erreur console (navigateur intégré, build de production + dev-mock).
- `next.config.ts` : CSP (sans `unsafe-eval` en production, `frame-ancestors 'none'`, `object-src 'none'`, `base-uri`/`form-action 'self'`, `upgrade-insecure-requests` en prod), HSTS prod uniquement, COOP, nosniff, Referrer-Policy, X-Frame-Options. Limite connue : `script-src` garde `'unsafe-inline'` (scripts d'amorçage Next) ; un nonce par requête serait plus strict mais rend les pages dynamiques.
- `src/lib/safe-next.ts` (nouveau, utilisé par `auth-form.tsx`) : chemin interne strict (un seul `/`, pas de `//`, `\`, caractères de contrôle/espaces, ni schéma ; vérif finale par résolution d'URL).
- `src/lib/server/session.ts` : CSRF strict sur POST/PUT/PATCH/DELETE (Sec-Fetch-Site `same-origin`, sinon Origin obligatoire = Host) ; `x-forwarded-host` ignoré sauf `TRUST_PROXY=true`. Vérifié par curl : sans Origin 403, Origin étrangère 403, cross-site 403, Origin correcte passe.
- `dev-mock/server.mjs` : écoute sur 127.0.0.1 uniquement ; refuse de démarrer si NODE_ENV/APP_ENV=production ou variable d'hébergement détectée (VERCEL, NETLIFY, RAILWAY_ENVIRONMENT, RENDER, FLY_APP_NAME, KUBERNETES_SERVICE_HOST, DYNO, AWS_EXECUTION_ENV, K_SERVICE, WEBSITE_SITE_NAME).
- Proxy et routes d'auth : messages d'erreur génériques (plus d'allusion à l'API/démarrage) ; erreurs du backend relayées réduites à `code` + `message` tronqués.
- À faire : `TRUST_PROXY=true` à documenter dans `.env.example`/déploiement si reverse proxy ; test CSP avec le vrai backend ; nonce CSP (optionnel).

**Refonte UX + correctifs d'intégration (4 déc. 2026)** : vérifié : `tsc --noEmit` OK, `eslint .` OK, `next build` OK, `npm test` 3/3. Parcours testé dans le navigateur intégré contre dev-mock (aligné : scores 0-100, `hide_answers`, jeton frais sur `PATCH /me`) : inscription, étape 1 (cours), étape 2 (import .txt), étape 3 (assistant QCM puis attente puis quiz masqué puis correction serveur), accueil desktop et mobile 375 px, page cours mobile. Vérifié par curl : upload de 21 Mo via le proxy = 413 en français. Vérifié dans la page : `PATCH /me` avec mot de passe renvoie `session_renewed: true` sans jeton, `GET /me` reste 200.
- Navigation 5 entrées (Accueil, Mes cours, Réviser, Progression, Profil) + page Aide ; « Commencer en 3 étapes » sur l'accueil ; assistant en 3 étapes ; « Générer avec : IA en ligne / Modèle QRYA » (indisponible : raison au survol et au toucher) ; bulles « ? » ; un seul bouton principal par écran ; exports repliés.
- Correctifs : `scorePercent` sans heuristique 0-1 ; pluriels (cartes, justes, réponses ouvertes) ; 413 français ; mot de passe 10 caractères minimum ; codes `login_locked` (avec Retry-After), `user_quota_exceeded`, `generation_in_progress`, `server_busy`, `ocr_unavailable`, `transcription_unavailable` traduits ; `X-Forwarded-For` (dernière valeur) transmis au backend par le proxy et les routes d'auth ; `questions_asked` utilisé dans Progression ; import des images, de l'audio et de la vidéo (2 catégories, `NEXT_PUBLIC_MAX_MEDIA_MB`).
- Non testé : vrai backend (FastAPI), flashcards, résumé, questions ouvertes, page Progression et correction détaillée après refonte, messages login_locked/quota/OCR (non simulés par dev-mock), import réel d'un média.
- À faire : en production, placer Next derrière un reverse proxy qui réécrit `X-Forwarded-For` (sinon l'IP transmise peut être fournie par le client).
