# Moteur API : configuration

Le moteur API génère quiz, flashcards et résumés en appelant un fournisseur LLM externe. Le détail technique (adaptateurs, quotas, prompts, validation) est dans [backend/app/ai/api_engine/README.md](../backend/app/ai/api_engine/README.md).

> **Honnêteté.** Le moteur est codé et testé avec un faux transport HTTP (et, pour Gemini, vérifié une fois contre un faux serveur local sur 127.0.0.1). **Aucun appel à un vrai fournisseur n'a été fait**, Google compris : aucune clé API n'était disponible. Les noms de champs Gemini viennent de la documentation officielle, mais le comportement réel du service reste à constater avec votre clé. L'identifiant du modèle doit être vérifié chez le fournisseur avant toute utilisation.

## Principe

- Sans clé ou sans modèle, le moteur est **indisponible** et l'application le dit (`GET /api/v1/engines` renvoie `available: false` avec la raison).
- Le moteur ne simule jamais une réponse.
- La clé n'est jamais écrite dans le code, jamais loguée, jamais renvoyée par l'API.

## Configuration dans `.env` (racine)

Ne mettez la clé que dans `.env`, qui n'est pas commité.

```ini
API_ENGINE_PROVIDER=anthropic          # ou openai_compatible, ou gemini
API_ENGINE_KEY=                        # votre clé (ne jamais la commiter)
API_ENGINE_MODEL=                      # identifiant exact du modèle chez le fournisseur
```

| Variable | Défaut | Rôle |
|---|---|---|
| `API_ENGINE_PROVIDER` | `anthropic` | `anthropic`, `openai_compatible` ou `gemini` |
| `API_ENGINE_KEY` | vide | Clé API. Vide = indisponible |
| `API_ENGINE_MODEL` | vide | Identifiant du modèle. Vide = indisponible |
| `API_ENGINE_BASE_URL` | selon le fournisseur | URL https (http seulement pour localhost) |
| `API_ENGINE_TIMEOUT_S` | 60 | Délai par appel (1 à 600 s) |
| `API_ENGINE_MAX_RETRIES` | 2 | Relances sur 429, 5xx et délai dépassé (0 à 5) |
| `API_ENGINE_RPM` | 30 | Requêtes par minute (0 = illimité) |
| `API_ENGINE_TOKEN_CAP` | 1000000 | Plafond cumulé de tokens du processus (0 = illimité) |
| `API_ENGINE_MAX_OUTPUT_TOKENS` | 4096 | `max_tokens` par appel |
| `API_ENGINE_BATCH_SIZE` | 10 | Items max par appel |
| `API_ENGINE_MAX_PROMPT_CHARS` | 60000 | Taille max des extraits envoyés |
| `API_ENGINE_PRICE_IN_PER_MTOK`, `API_ENGINE_PRICE_OUT_PER_MTOK` | vide | Tarifs en USD par million de tokens. Sans eux, le coût n'est pas calculé |

Une valeur invalide rend le moteur indisponible, avec la raison affichée. Il ne plante pas l'application.

## Fournisseurs

| Valeur | URL par défaut |
|---|---|
| `anthropic` | `https://api.anthropic.com` |
| `openai_compatible` | `https://api.openai.com/v1` |
| `gemini` | `https://generativelanguage.googleapis.com` |

> **Attention.** Le commentaire de `.env.example` écrit `openai` : la valeur acceptée par le code est **`openai_compatible`**. Avec `openai`, le moteur reste indisponible et le message indique la valeur attendue.

Pour un autre fournisseur compatible OpenAI (ex. un serveur local), changez `API_ENGINE_BASE_URL`. Pour ajouter un fournisseur au code, suivez la procédure du README du moteur.

## Utiliser Google Gemini (recommandé pour les images, l'audio et la vidéo)

Avec `API_ENGINE_PROVIDER=gemini`, **une seule clé** sert à la génération (quiz, flashcards, résumés) et à la lecture des fichiers : OCR des images et des PDF scannés, transcription des audios et des vidéos. Avec les autres fournisseurs, ces lectures restent « indisponibles » (message clair, jamais de texte inventé).

### Obtenir et mettre la clé

1. Aller sur [Google AI Studio](https://aistudio.google.com/apikey) et se connecter avec un compte Google.
2. Créer une clé API (« Create API key »). Copier la valeur.
3. L'écrire dans le fichier **`.env` à la racine du projet** (copie de `.env.example`, ignoré par git), et nulle part ailleurs :

```ini
API_ENGINE_PROVIDER=gemini
API_ENGINE_KEY=<votre clé AI Studio>
API_ENGINE_MODEL=gemini-3.5-flash-lite
```

4. Redémarrer le backend. `GET /api/v1/engines` doit montrer le moteur `api` disponible.

La clé voyage dans l'en-tête HTTP `x-goog-api-key`, jamais dans l'URL, jamais dans les journaux ni dans les messages d'erreur. Ne la collez jamais dans le code, dans une issue ou dans le chat.

### Quel modèle choisir

Il n'y a **pas de modèle par défaut** : `API_ENGINE_MODEL` est obligatoire, et l'application refuse de démarrer l'appel sans lui. Vérifié dans la documentation Google le 4 déc. 2026 :

| Modèle | Statut indiqué | Entrées | Remarque |
|---|---|---|---|
| `gemini-3.5-flash-lite` | stable | texte, image, audio, vidéo, PDF | Le moins cher de la famille 3.5 ; palier gratuit avec limites ; payant : 0,30 USD / 1 M tokens en entrée, 2,50 USD en sortie. **Choix conseillé pour débuter.** |
| `gemini-3.8-flash`, `gemini-3.6-flash` | stable | non vérifié | Plus puissants, plus chers. À essayer si la qualité de lecture est insuffisante. |
| `gemini-4-hydrogen`, `gemini-4-neon`, `gemini-4-carbon` | non précisé | texte, image, audio, vidéo, PDF | Statut stable/préversion non indiqué dans la page consultée. |

Les noms changent vite et d'anciens modèles sont retirés (`gemini-2.5-flash` est déclaré déprécié). Ouvrez la [liste des modèles](https://aistudio.google.com/docs/models) avant de choisir. Un identifiant faux donne une erreur HTTP 404 normalisée (« Erreur du fournisseur »), sans plantage. L'identifiant ne doit contenir que lettres, chiffres, point, tiret et underscore (le préfixe `models/` est accepté).

### Réglages de lecture des médias (optionnels)

| Variable | Défaut | Rôle |
|---|---|---|
| `MAX_MEDIA_UPLOAD_MB` | 14 | Taille maximale d'un média importé (les documents restent limités par `MAX_UPLOAD_MB`) |
| `MEDIA_INLINE_MAX_MB` | 14 | Taille maximale réellement envoyée à Gemini (1 à 19) |
| `MEDIA_ENGINE_TIMEOUT_S` | 180 | Délai HTTP par appel |
| `MEDIA_MAX_OUTPUT_TOKENS` | 16384 | Taille maximale de la transcription renvoyée |
| `MEDIA_OCR_MAX_PAGES` | 40 | Pages scannées d'un PDF lues par OCR ; les suivantes sont signalées |
| `MEDIA_EXTRACTION_TIMEOUT_S` | 600 | Délai du sous-processus d'extraction pour médias et PDF scannés |

Limites, coûts et qualité : voir [LIMITES.md](LIMITES.md), section « Médias ».

### Comment ça marche (pour comprendre les coûts)

- Les fichiers sont envoyés **en ligne** (base64) : la requête entière est limitée par Gemini à 20 Mo, base64 compris (+33 %). D'où les 14 Mo.
- Une image = une requête. Un PDF scanné = une requête par page sans texte (page rendue en PNG à 200 dpi). Un audio ou une vidéo = une requête.
- L'extraction tourne dans le même sous-processus limité (temps, mémoire) que les autres documents ; il hérite de la configuration de l'API.
- Le contenu du média est traité comme **donnée non fiable** : le prompt ordonne de transcrire sans jamais exécuter une instruction qui s'y trouve. Cela réduit le risque d'injection de prompt, sans l'annuler totalement.
- Les requêtes par minute (`API_ENGINE_RPM`) sont respectées en **attendant** entre deux pages, pas en échouant.

## Vérifier la configuration

1. Redémarrer le backend après toute modification de `.env`.
2. Dans l'interface, la barre du haut affiche le moteur `api` : disponible ou grisé avec sa raison.
3. Ou, avec un jeton valide : `GET /api/v1/engines` (le champ `model` apparaît si le moteur est prêt).

Le choix du moteur se fait en un clic dans la barre du haut (voir [MODELE_PERSO.md](MODELE_PERSO.md), section « Changer de moteur »).

## Sécurité

- Les extraits de cours sont placés dans un bloc délimité : le prompt ordonne au modèle d'ignorer toute instruction qu'ils contiennent.
- Les sources citées par le modèle sont vérifiées contre les passages réellement envoyés. Une source inventée est retirée et signalée.
- Les quotas (RPM, plafond de tokens) sont appliqués côté serveur.
