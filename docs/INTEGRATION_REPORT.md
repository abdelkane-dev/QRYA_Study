# Rapport d'intégration frontend / backend réel (2 déc. 2026)

Méthode : API réelle (uvicorn + Alembic, SQLite) + frontend `npm run dev` (`API_URL=http://localhost:8000`), parcours dans le navigateur intégré, tests pytest + httpx dans `tests/e2e/`.
Le faux moteur (`backend/tests/core/fakes_core.py`) n'a servi que via `tests/e2e/fake_engine_server.py` (TEST, patch en mémoire, aucun fichier de `backend/app` touché). Les lignes citées datent du 2 déc. ; `backend/app` et `frontend/src` évoluent en parallèle.

## Écarts, par gravité

### 1. MOYENNE — Changement de mot de passe : la session est coupée alors que l'écran dit le contraire
- Frontend : `frontend/src/app/(app)/profile/view.tsx:135` (« Vous resterez connecté sur cet appareil ») et `:67` (toast « Mot de passe modifié. »).
- Backend : `backend/app/services/auth_service.py:69` (`token_version += 1`) ; `PATCH /me` renvoie `UserOut` sans nouveau jeton.
- Constaté dans le navigateur : toast de succès, puis la page suivante affiche « Jeton invalide ou expiré » et renvoie vers `/login?expired=1`. Test : `test_password_change_revokes_current_token`, `test_password_change_invalidates_the_session_cookie`.
- Correctif proposé : après succès, le frontend appelle `auth.logout()` puis redirige vers `/login` avec « Mot de passe modifié, reconnectez-vous » et corrige le texte. Alternative : le backend renvoie un jeton frais (`TokenOut`) sur `PATCH /me`, que la route Next place dans le cookie.

### 2. MOYENNE (backend, suite de tests) — `test_production_refuses_weak_or_missing_secret` échoue
- `backend/tests/core/test_core_config.py:17` construit `Settings(APP_ENV="production", SECRET_KEY="x"*40)` sans `DATABASE_URL`.
- `backend/app/core/config.py:109` (au moins 10 caractères distincts) et `:113` (`DATABASE_URL` obligatoire, SQLite interdit) refusent ce cas : durcissement récent non répercuté dans le test. Ce n'est pas lié à mon `.env` (vérifié sans `.env`).
- Correctif : le propriétaire du test fournit une clé variée et une `DATABASE_URL` PostgreSQL au cas « ok ». Suite backend : 216 réussis, 1 échoué.

### 3. FAIBLE — `scorePercent` ambigu pour 0 < valeur ≤ 1
- `frontend/src/lib/api.ts:581-585` : `value <= 1 ? value*100 : value`.
- Le backend renvoie toujours 0–100 (`quiz_service.py:78`, `score = round(100*correct/total, 2)` ; `accuracy` et `average_score` idem, vérifié : 25.0, 50.0). Un score réel de 1 % s'affiche 100 %, 0,5 % s'affiche 50 %. `attemptPercent` (compteurs) est fiable.
- Correctif : supprimer la branche « 0–1 » et traiter la valeur comme un pourcentage (`Math.round(clamp(value,0,100))`).

### 4. FAIBLE — Upload légèrement au-dessus de la limite, via le proxy : 400 anglais au lieu de 413
- 21 Mo via `/api/proxy/courses/{id}/documents` donne 400 `bad_request` « There was an error parsing the body » ; en direct sur le backend : 413 `payload_too_large` (« Requête trop volumineuse »). La route est `frontend/src/app/api/proxy/[...path]/route.ts` (streaming `duplex: "half"`) : le backend coupe le flux avant la fin du corps.
- Atténué : le client refuse déjà > 20 Mo avant l'envoi (`api.ts:528`). 5, 11 et 15 Mo passent.
- Correctif : dans le proxy, si l'amont répond 4xx avant la fin du corps, relayer son corps ; sinon traduire en 413 français. Le backend peut aussi lire le corps avant de répondre.

### 5. FAIBLE — Textes d'interface
- `frontend/src/components/study/flashcard-deck.tsx:65` : « Revoir les 1 carte à revoir » (accord).
- `frontend/src/app/(app)/progress/view.tsx:194` : « 1 justes sur 2 » (accord).
- Correctif : utiliser le helper `plural()` déjà présent.

### 6. INFO — Routes Next et en-tête `Origin`
- `POST /api/auth/*` et les écritures du proxy renvoient 403 `forbidden_origin` si la requête n'a pas d'en-tête `Origin` (curl, scripts). Les navigateurs l'envoient, donc rien d'anormal. Comportement figé dans `test_frontend_proxy.py` (les tests envoient `Origin`).

### 7. INFO — Limites connues, déjà documentées
- Flashcards et résumé n'ont pas d'endpoint de suivi : `POST /generations/{id}/attempts` renvoie 409 `not_a_quiz`. Le suivi « su / à revoir » reste local à la séance (écran « Ces marques ne sont conservées que pendant cette séance »).
- Les réponses sont envoyées au navigateur : le frontend n'utilise pas `hide_answers`. La correction affichée est donc locale, la note vient du serveur.
- Le score compte les non-répondues comme fausses (25 %) alors que `accuracy` les exclut (50 %). Cohérent mais à expliquer à l'étudiant.
- Anki : un champ commençant par `=` n'est pas neutralisé (CSV, lui, l'est). Sans risque pour un import texte Anki.

## Contrat API : conforme (vérifié par exécution)
| Point | Résultat |
|---|---|
| Échelle du score | 0–100 partout (attempt, dashboard, progress) ; voir écart 3 |
| Champ multipart | `file` correct ; autre nom → 422 |
| `GET /attempts` | `limit` (≤100) et `generation_id`, `course_id` acceptés ; l'historique et « tentatives précédentes » fonctionnent |
| `/auth/register` | 201 `{access_token, token_type, expires_in, user}` ; la route Next lit `access_token` et `user` (le repli sur `/auth/login` n'est jamais utilisé) |
| Pagination | `Page{items,total,limit,offset}` ; limites du frontend (100/100/50/50) toutes dans les bornes |
| Types `api.ts` | Champs de User, Course, Document, Chunk, Generation, Attempt, Dashboard, Progress, EngineInfo conformes aux schémas ; items conformes au contrat (+ `id`, `position`) |
| Erreurs | Enveloppe `{"error":{code,message}}` partout, 409 `engine_unavailable` lisible en français |

## Parcours navigateur (réel)
Fonctionnent de bout en bout :
- Inscription ; cookie périmé du mock correctement renvoyé vers la connexion.
- Création de cours.
- Import .txt (3 passages) et .pdf (1 passage), statut prêt ; .exe refusé côté client ; texte vide → « Échec du traitement : Aucun texte exploitable ».
- Assistant : sans faux moteur, API et modèle perso grisés avec la raison, bouton désactivé, message « Aucun moteur n'est disponible… » ; 409 relayé lisible.
- Avec le faux moteur : QCM (avertissements qualité affichés, score 50 % enregistré), flashcards, résumé, questions ouvertes, tableau de bord, historique (générations et quiz), progression, profil, exports CSV/Anki/JSON (en-têtes de téléchargement corrects), connexion avec ancien mot de passe refusé.

Non vérifié : Playwright (non installé, aucun téléchargement de navigateur), PostgreSQL, moteur réel, DOCX/PPTX en navigateur, mobile, parcours « true_false » dans l'interface (couvert côté API seulement).

## Tests ajoutés (`tests/e2e/`)
- `conftest.py` : lance l'API réelle (Alembic + SQLite jetable) ; plafonds anti-abus relevés, non désactivés (`RATE_LIMIT_*`).
- `fake_engine_server.py` : TEST UNIQUEMENT.
- `test_backend_journey.py` : 30 tests (auth, cours, upload txt/pdf, rejets, 413, isolation, moteurs, génération, tentatives, historique, progression, exports, échelle des scores).
- `test_frontend_proxy.py` : 7 tests, activés par `QRYA_E2E_FRONTEND_URL`.

Lancer : `cd backend && .venv\Scripts\python -m pytest ..\tests\e2e -v` (ajouter `set QRYA_E2E_FRONTEND_URL=http://localhost:3000` avec frontend et API lancés).
Résultat exécuté : 37 réussis, 0 échoué (backend seul : 30 réussis).
