# Moteur API (`engine="api"`)

Génère quiz, flashcards et résumés via un fournisseur LLM externe. Implémente `GenerationEngine`
(`backend/app/contracts/generation.py`, contrat figé). Sans clé : le moteur est **indisponible** et
le dit (`is_available()` -> `(False, raison)`), il ne simule jamais de réponse.

## Configuration (variables d'environnement, jamais en dur)

| Variable | Défaut | Rôle |
|---|---|---|
| `API_ENGINE_PROVIDER` | `anthropic` | `anthropic`, `openai_compatible` ou `gemini` |
| `API_ENGINE_KEY` | (vide) | clé API : jamais loguée ni renvoyée |
| `API_ENGINE_MODEL` | (vide, obligatoire) | identifiant du modèle (à vérifier dans la doc du fournisseur) |
| `API_ENGINE_BASE_URL` | selon fournisseur | https obligatoire (http seulement pour localhost) |
| `API_ENGINE_TIMEOUT_S` | 60 | timeout HTTP (1-600) |
| `API_ENGINE_MAX_RETRIES` | 2 | relances sur 429/5xx/timeout, backoff exponentiel (0-5) |
| `API_ENGINE_RPM` | 30 | requêtes/minute (0 = illimité) |
| `API_ENGINE_TOKEN_CAP` | 1000000 | plafond cumulé de tokens du processus (0 = illimité) |
| `API_ENGINE_MAX_OUTPUT_TOKENS` | 4096 | `max_tokens` par appel |
| `API_ENGINE_BATCH_SIZE` | 10 | items max par appel (les grands `count` sont découpés) |
| `API_ENGINE_MAX_PROMPT_CHARS` | 60000 | budget d'extraits envoyés |
| `API_ENGINE_PRICE_IN_PER_MTOK` / `_OUT_` | (vide) | USD / million de tokens ; sans eux `cost_usd = None` |

Valeur invalide : le moteur devient indisponible avec la raison (pas de crash).
Ajouter ces variables (sans valeur secrète) dans `.env.example`.

## Fichiers
`config.py` (env) · `quotas.py` (RPM, plafond tokens) · `client.py` (httpx, adaptateurs, retries,
`EngineError`) · `prompts.py` (anti prompt-injection) · `parsing.py` (JSON -> `GenerationResult`) ·
`engine.py` (`ApiEngine`, lots, validation). Validation commune : `app/ai/validation.py`.

## Fournisseur `gemini`
API REST native `POST {base}/v1beta/models/{model}:generateContent` ; clé dans l'en-tête `x-goog-api-key`
(jamais dans l'URL), sortie JSON via `generationConfig.responseMimeType`, usage lu dans `usageMetadata`
(tokens de réflexion comptés en sortie). Le client accepte aussi des pièces jointes inline
(`ApiClient.complete(..., attachments=(Attachment(mime, bytes),))`, Gemini seulement) : c'est ce
qu'utilise `app/documents/gemini_media.py` pour l'OCR et la transcription. Guide : `docs/MOTEUR_API.md`.

## Sécurité
Les extraits sont placés dans un bloc `<<<DONNEES_NON_FIABLES id=NONCE>>>` (nonce aléatoire par
prompt) ; le prompt système ordonne d'ignorer toute instruction qu'ils contiennent. Les sources
citées par le modèle sont vérifiées contre `request.chunks` (refs inventées retirées + warning).

## Ajouter un fournisseur
1. Dans `client.py`, écrire une classe avec `build_request(config, system, user) -> HttpRequestSpec`,
   `parse_response(data) -> Completion` et `error_message(data)`.
2. L'enregistrer : `ADAPTERS["mon_fournisseur"] = MonAdapter()` (ou `register_adapter`).
3. Ajouter son nom dans `PROVIDERS` et `DEFAULT_BASE_URLS` de `config.py`.
4. Écrire un test avec `httpx.MockTransport` (voir `backend/tests/ai/test_engine_api_client.py`).

## Tests
`.venv-ai\Scripts\python -m pytest backend/tests/ai` (depuis la racine, ou `cd backend`). Le faux
transport n'existe que dans les tests ; aucun test n'appelle un vrai fournisseur.
