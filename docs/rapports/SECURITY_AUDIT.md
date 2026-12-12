# Audit de sécurité QRYA Study Studio (lecture seule)

Date : 2026-12-02. Méthode : lecture du code uniquement (backend/app, ml/qrya_gpt, frontend/src, config, dépendances). Aucun test dynamique, aucun semgrep/codeql, aucun pip-audit/npm audit exécuté. "Confirmé" = vu dans le code ; "Supposition" = plausible mais non vérifié.

## Verdict
Aucun constat critique. Les fondations sont saines (argon2id, JWT strict, isolation par user_id, stockage à clés serveur, proxy sans SSRF, weights_only=True). Les vrais manques sont l'anti-abus (aucune limitation de débit, aucun quota par utilisateur) et le durcissement avant mise en ligne. Acceptable pour une démo locale ; à corriger avant toute exposition publique.

## Suivi des corrections (backend, 3-4 déc. 2026)

Vérifié par `pytest` (backend : 276 passés) et par un essai uvicorn réel sur une base migrée par Alembic.

| ID | Gravité | Statut | Ce qui a été fait / raison |
|---|---|---|---|
| H1 | Haute | Corrigé (limite : par processus) | `core/rate_limit.py` : verrouillage progressif de /auth/login (5 échecs/15 min par email, 20 par IP, attente 60 s doublée à chaque échec jusqu'à 15 min, mot de passe non vérifié pendant le verrou), limites /auth/register (par IP), /generations et upload (par utilisateur), 429 + Retry-After, tout configurable par .env. Compteurs en mémoire derrière une interface : avec plusieurs workers, chaque processus compte à part (backend partagé Redis/SQL à écrire). Le proxy Next doit transmettre X-Forwarded-For, sinon seul le compteur par email s'applique à la connexion (travail frontend). |
| M1 | Moyenne | Corrigé | Table `api_usage_daily` (migration 0002) : générations/jour et tokens/jour par user_id, incrément atomique, 429 `user_quota_exceeded` jusqu'à minuit UTC. Plafond global conservé. Limite : les tokens d'un appel qui échoue ne sont pas imputés à l'utilisateur (seulement au plafond global). |
| M2 | Moyenne | Corrigé | `upload_validation.py` : 50 Mo décompressés (total et par entrée), ratio max 30. Extraction PDF/DOCX/PPTX dans un sous-processus (`core/sandbox.py`) : limite de temps (120 s) sur toutes plateformes ; limite mémoire (1024 Mo) par RLIMIT_AS sous Linux et Job Object sous Windows (testé sous Windows). Si le Job Object échoue, repli sur la seule limite de temps (journalisé). |
| M3 | Moyenne | Corrigé (atténuation, pas de file) | Une génération active par utilisateur (409 `generation_in_progress`) et 4 au plus sur le serveur (429 `server_busy`) : le pool de threads ne peut plus être saturé. La génération reste synchrone (pas de file de tâches persistante). Verrou par processus. |
| M4 | Moyenne | Corrigé | `adapter.py` : liste blanche sha256 côté serveur (`QRYA_CUSTOM_PLUGIN_SHA256` : manifest, poids, tokenizer, chaque .py du paquet), revérifiée juste avant l'import ; obligatoire en production, facultative en dev (avertissement). `sys.path.append` et refus si le module chargé ne vient pas de ml/. `QRYA_CUSTOM_MODEL_DIR` recommandé en production (avertissement sinon). Mettre ml/ en lecture seule reste une mesure d'exploitation. |
| B1 | Basse | Non corrigé (hors périmètre backend) | Épinglage de torch dans ml/requirements.txt : fichier de l'agent ml. |
| B2 | Basse | Corrigé | `core/redact.py` masque les chemins disque dans tous les messages moteur (erreurs, raisons d'indisponibilité, avertissements, erreur enregistrée) et d'extraction ; l'adaptateur ne renvoie plus `str(exc)` (détail dans les logs). Les noms de variables d'environnement restent visibles dans les raisons d'indisponibilité (utile en démo, pas un secret). |
| B3 | Basse | Corrigé | En production, démarrage refusé si SECRET_KEY absente/faible (32 car., au moins 10 caractères différents), DATABASE_URL absente, SQLite, ou mot de passe d'exemple ; /docs et /openapi.json désactivés (testé). APP_ENV vaut toujours `development` par défaut : à définir au déploiement. |
| B4 | Basse | Non corrigé (frontend) | CSP/HSTS : configuration Next.js. |
| B5 | Basse | Non corrigé (frontend) | safeNext. |
| B6 | Basse | Non corrigé (frontend) | Barrière CSRF. |
| B7 | Basse | Non corrigé (frontend) | dev-mock. |
| B8 | Basse | Atténué | Mot de passe 10 caractères minimum (inscription et changement). Message d'inscription neutre, mais l'inscription renvoie directement un jeton : un refus reste distinguable d'un succès. Énumération seulement freinée par la limite par IP ; la vraie correction exige une vérification d'email (non disponible). Le frontend valide encore 8 caractères (à aligner). |
| B9 | Basse | Non corrigé | max_length dans le contrat figé : décision du chef d'équipe. |
| B10 | Basse | Atténué | Bornes hautes dans requirements*.txt et `backend/constraints.txt` (versions exactes testées, appliqué via `-c`). pymupdf4llm/pymupdf_layout non ajoutés (aucun import). Pas de hashes ni de pip-audit (outils non installés, hors ligne). Licence AGPL notée dans docs/LIMITES.md. |
| I1 | Info | Non corrigé (exploitation) | Ne jamais committer .env ; régénérer la clé si le dossier a été partagé. |

## Constats

### H1 - Haute - Aucune limitation de débit ni verrouillage (confirmé)
- backend/app/api/routes/auth.py:13-20, backend/app/services/auth_service.py:37-47 ; aucune occurrence de rate-limit dans backend/app.
- Attaque : brute force de mots de passe sur /auth/login sans freinage ; inscription illimitée ; chaque tentative coûte un hash argon2 (CPU), donc DoS par volume.
- Correctif : limiter par IP + email (ex. slowapi ou reverse proxy) : 5 échecs/15 min puis délai croissant ; limiter /auth/register ; limiter /generations et l'upload par utilisateur.

### M1 - Moyenne - Budget du moteur API partagé, sans quota par utilisateur (confirmé)
- backend/app/ai/api_engine/quotas.py:17-47, backend/app/ai/registry.py:60-70, backend/app/ai/api_engine/engine.py:49.
- Attaque : inscription ouverte, un compte enchaîne des générations (50 items) jusqu'au plafond global (token_cap 1 M) : coût sur la clé du propriétaire, et 429 pour tous les autres.
- Correctif : quota quotidien par user_id en base (générations/jour, tokens/jour) ; inscription sur invitation si besoin.

### M2 - Moyenne - Limite de décompression OOXML trop haute (confirmé par lecture ; exploitation non testée)
- backend/app/services/upload_validation.py:22-24 et 84 (500 Mo décompressés, ratio 200), puis python-docx charge tout le XML : backend/app/documents/extraction/docx.py:176.
- Attaque : un .docx de ~2,5 Mo déclarant 500 Mo de XML consomme plusieurs Go de RAM dans la tâche de fond (même processus que l'API) : arrêt du service.
- Correctif : plafonner à ~50 Mo décompressés et ratio max 30 ; limiter la taille de chaque entrée ; idéalement extraire dans un sous-processus avec limite mémoire/temps. Même remarque (supposition) pour PyMuPDF, parseur natif dans le processus API.

### M3 - Moyenne - Génération synchrone longue : épuisement du pool de threads (confirmé)
- backend/app/api/routes/generations.py:25-28 ; backend/app/ai/api_engine/client.py:191-225 (timeout 60 s x 3 essais + attente, par lot).
- Attaque : quelques dizaines de requêtes /generations simultanées bloquent les threads (40 par défaut) et la session BD : tout le site se fige.
- Correctif : file de tâches (tâche de fond + statut "processing") ou limite d'une génération active par utilisateur.

### M4 - Moyenne - Le plugin custom exécute du code Python de ml/ sans contrôle d'intégrité (confirmé ; pas de vecteur distant trouvé)
- backend/app/ai/custom_engine/adapter.py:141-152 (manifest le plus récent par mtime), 188-195 (sys.path.insert(0, ml) puis import_module et appel du loader).
- Points positifs : l'entrypoint doit être un fichier existant dans ml/ (adapter.py:154-161, test "os.system" refusé) ; poids/tokenizer sans "..". Aucun upload utilisateur n'écrit dans ml/.
- Risque : quiconque peut écrire dans ml/checkpoints/ (dépôt compromis, volume partagé) dépose un manifest plus récent et exécute du code dans le processus API. sys.path.insert(0, ml) peut aussi masquer des modules (ml/tests, ml/scripts) : supposition.
- Correctif : sha256 des poids et du module dans une liste blanche côté serveur (pas dans le manifest) ; en production, choisir le modèle par QRYA_CUSTOM_MODEL_DIR explicite plutôt que "le plus récent" ; sys.path.append au lieu de insert(0) ; ml/ en lecture seule pour l'utilisateur du service.

### B1 - Basse - weights_only : conforme, une réserve (confirmé)
- ml/qrya_gpt/checkpoint.py:46-51 : torch.load(..., weights_only=True) avec safe_globals limité à TorchVersion. Aucun autre pickle/eval/exec dans backend/app et ml/. Réserve : ml/requirements.txt:5 "torch>=2.6" est une borne basse ; épingler.

### B2 - Basse - Messages d'erreur moteur renvoyés au client (confirmé)
- backend/app/ai/custom_engine/adapter.py:196-198 inclut str(exc) (chemins disque possibles) ; relayé par backend/app/services/generation_service.py:213-217 et 71-83. Détails fournisseur (300 car.) via client.py:243-251 ; noms de variables d'environnement dans les raisons d'indisponibilité (api_engine/config.py:41-44).
- Correctif : message générique au client, détail dans les logs.

### B3 - Basse - Valeurs par défaut non sûres si APP_ENV oublié (confirmé)
- backend/app/core/config.py:33, 67-79 : APP_ENV vaut "development" par défaut : /docs et /openapi.json exposés (main.py:31-35), SECRET_KEY aléatoire par processus (plusieurs workers = 401 aléatoires), aucun contrôle de DATABASE_URL (le mot de passe d'exemple "change-me-local-only" de .env.example passerait).
- Correctif : refuser le démarrage si SECRET_KEY est vide hors développement explicite ; en production refuser SQLite et les mots de passe d'exemple.

### B4 - Basse - Pas de CSP ni HSTS (confirmé)
- frontend/next.config.ts:4-9 (nosniff, X-Frame-Options, Referrer-Policy présents). Aucun XSS trouvé : aucun dangerouslySetInnerHTML/innerHTML dans frontend/src, React échappe tout. C'est de la défense en profondeur.
- Correctif : Content-Security-Policy (script-src self avec nonce) et Strict-Transport-Security en production.

### B5 - Basse - Redirection ouverte possible dans safeNext (supposition, non testée)
- frontend/src/components/auth-form.tsx:13-16 : rejette les chemins commençant par deux slashes ou slash+antislash, mais pas "/" suivi d'une tabulation puis "/evil.com" ; les navigateurs retirent la tabulation, ce qui donne "//evil.com" (lien /login?next=/%09/evil.com).
- Correctif : valider avec new URL(next, window.location.origin).origin === window.location.origin et ne garder que pathname + search.

### B6 - Basse - Barrière CSRF permissive (confirmé, atténué)
- frontend/src/lib/server/session.ts:44-55 : accepte une requête sans Sec-Fetch-Site ni Origin, et fait confiance à x-forwarded-host. Atténué par SameSite=Lax + cookie __Host- (session.ts:12, 30) et par l'absence de changement d'état en GET.
- Correctif : refuser les écritures sans Origin ; n'utiliser x-forwarded-host que derrière un proxy de confiance.

### B7 - Basse - dev-mock écoute sur toutes les interfaces (confirmé)
- frontend/dev-mock/server.mjs:307 (listen(PORT) sans hôte) ; garde-fou seulement sur NODE_ENV (lignes 17-20). Non importé par frontend/src.
- Correctif : listen(PORT, "127.0.0.1").

### B8 - Basse - Énumération d'emails et politique de mot de passe (confirmé)
- backend/app/services/auth_service.py:24-25 (409 email_taken) ; backend/app/schemas/auth.py:21 (8 caractères mini, pas de vérification de mots de passe compromis).
- Correctif : message neutre + vérification d'email ; minimum 10 à 12 caractères.

### B9 - Basse - Sorties IA sans plafond de taille (confirmé)
- backend/app/contracts/generation.py (explanation, content, back sans max_length) : un moteur ou un prompt détourné peut gonfler la base.
- Correctif : max_length (ex. 2000) dans le contrat (contrat figé : à valider avec le chef).

### B10 - Basse - Dépendances (non vérifié)
- backend/requirements*.txt : bornes ">=" sans fichier de verrouillage ni hashes ; pymupdf4llm et pymupdf_layout sont installés dans .venv mais absents des requirements ; PyMuPDF est sous licence AGPL (point de licence, pas de sécurité). Installé : fastapi 0.165.0, starlette 1.10.0, PyJWT 2.15.1, python-multipart 0.0.34, argon2-cffi 25.1.0, next 16.5.0, torch 2.15.0+cpu ; je ne peux pas confirmer l'absence de CVE hors ligne.
- Correctif : pip-compile --generate-hashes, pip-audit, npm audit en CI ; lancer le skill supply-chain-risk-auditor.

### I1 - Info - Fichier .env réel présent
- .env à la racine contient une SECRET_KEY réelle (valeur non reproduite ici). Il est bien ignoré par .gitignore:1-3, mais le dossier n'est pas un dépôt git : impossible de vérifier l'historique. Ne jamais le committer ; régénérer la clé si le dossier a été partagé.

## Points vérifiés conformes (confirmé par lecture)
- Auth : argon2id, hash factice (temps constant), HS256 fixé, exp/iat/sub exigés, token_version (logout et changement de mot de passe révoquent) - core/security.py, core/deps.py.
- Isolation : chaque service filtre par user_id (course/document/generation/attempt, chunks, stats) ; 404 et non 403 ; tests d'isolation présents.
- Upload : extension en liste blanche, magic bytes, taille en flux, nom nettoyé, clé de stockage générée par le serveur (UUID) + regex + is_relative_to ; aucune extraction d'archive sur disque ; aucun endpoint de téléchargement des fichiers bruts ; stockage hors zone publique.
- Export : CSV neutralise = + - @ tab CR (export_service.py:13-23) ; nom de fichier assaini.
- Erreurs et logs : format uniforme sans trace (core/errors.py), journal d'accès sans query ni en-têtes ; clé API en SecretStr, repr=False, masquée dans les erreurs ; base_url https obligatoire ; redirections non suivies.
- Prompt-injection : documents dans un bloc à nonce aléatoire, marqueurs neutralisés, consigne système explicite ; sorties validées (schéma, source existante, doublons). Portée limitée : chaque génération n'utilise que les documents de l'utilisateur.
- Proxy Next : hôte fixé par l'environnement (pas de SSRF), segments "." et ".." refusés et encodeURIComponent, redirect manual, en-tête Authorization jamais repris du client, cookie httpOnly + Secure + SameSite=Lax + préfixe __Host- en production, JWT jamais exposé au JavaScript.
- docker-compose.yml : seul Postgres, publié sur 127.0.0.1, identifiants obligatoires via .env.
- CORS : origines explicites, allow_credentials=False, "*" refusé en production.

## Priorités
1. H1 limitation de débit. 2. M1/M3 quotas et file de génération. 3. M2 limites d'archives. 4. M4 intégrité des plugins. 5. B3, B4 avant mise en ligne.
