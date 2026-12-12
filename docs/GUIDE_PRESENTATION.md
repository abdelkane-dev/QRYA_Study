# Guide de soutenance — QRYA Study Studio (de l'entrée à la sortie)

Ce guide permet d'expliquer **étape par étape** devant l'enseignant comment les données entrent, sont transformées et ressortent dans le code réel, en suivant exactement le fil des **deux schémas de présentation** (pipeline global 1→8 et pipeline IA détaillé 1→12).

---

## Correspondance rapide : Slides → Code réel

| Étape des slides | Rôle sur les données | Fichiers / fonctions exactes |
|---|---|---|
| **1. Import du document** | Upload sécurisé, contrôle format/taille/octets, hash SHA-256 | `frontend/src/components/document-uploader.tsx` → `backend/app/api/routes/documents.py` → `backend/app/services/upload_validation.py` → `backend/app/services/document_service.py` (`create_document`) |
| **2. Prétraitement** | Extraction texte (PDF/DOCX/PPTX/TXT ou Gemini médias), nettoyage NFKC, découpage en passages (~800 car.) | `backend/app/core/sandbox.py` → `backend/app/documents/processing.py` (`process_file`) → `extraction/`, `cleaning.py`, `chunking.py` |
| **3. Tokenisation (Lab 1)** | Découpage en sous-mots et encodage `texte → IDs entiers` sans `<unk>` | `ml/qrya_gpt/tokenizer.py` (`BPETokenizer.train`, `encode`, `decode`) |
| **4. Embeddings** | Conversion de chaque ID entier en vecteur dense + position | `ml/qrya_gpt/model.py` (`GPTModel.tok_emb`, `GPTModel.pos_emb`) |
| **5. Mécanisme d'Attention (Lab 2)** | Scores `Q·K / √d_head`, masque causal (`-inf`), `softmax`, somme pondérée des `V` | `ml/qrya_gpt/model.py` (`CausalMultiHeadAttention.forward`) |
| **6. Transformer & GPT (Lab 3)** | Empilement de `N` blocs (LayerNorm → Attention → Résiduel → LayerNorm → MLP GELU → Résiduel) | `ml/qrya_gpt/model.py` (`TransformerBlock`, `FeedForward`, `LayerNorm`, `GELU`, `GPTModel`) |
| **7. Génération & deux moteurs** | Sélection BM25 des passages + génération autorégressive (QLoRA Colab ou API Gemini) + validation | `backend/app/documents/retrieval.py` (`Bm25Retriever`) → `backend/app/ai/registry.py` (`ApiEngine` ou `CustomEngine` → `ml/quiz_qlora/plugin.py`) → `backend/app/ai/validation.py` (`validate_result`) |
| **8. Résultat final & suivi** | Quiz (réponses masquées), correction serveur, flashcards, résumé, progression, export | `backend/app/services/generation_service.py`, `quiz_service.py` (`grade_item`, `submit_attempt`), `export_service.py`, `stats_service.py` |

> **Précision honnête pour l'oral** : les slides mentionnent `Streamlit` et `PostgreSQL` comme pile conceptuelle initiale. Dans le projet final livré, l'interface web est construite avec **Next.js 16 + TypeScript** (`frontend/`), et la base fonctionne sur **SQLite** en local (avec schéma et migrations Alembic prêts pour **PostgreSQL** via `docker-compose.yml`).

---

## Étape 1 — Import du document (l'entrée des données)

1. **Côté interface** (`frontend/src/components/document-uploader.tsx`) :
   - L'étudiant dépose un fichier. `validate()` vérifie l'extension et la taille max (`MAX_UPLOAD_MB = 20 Mo`, ou `MAX_MEDIA_UPLOAD_MB = 14 Mo` pour images/audio/vidéo) avant même l'envoi réseau.
   - `uploadDocumentWithProgress()` (`frontend/src/lib/api.ts`) envoie un `multipart/form-data` vers `/api/proxy/courses/{id}/documents`.
2. **Proxy Next.js** (`frontend/src/app/api/proxy/[...path]/route.ts`) :
   - Lit le JWT stocké dans le **cookie `httpOnly`** (le JavaScript du navigateur ne voit jamais le token), vérifie l'en-tête `Origin` / `Sec-Fetch-Site` (anti-CSRF), ajoute `Authorization: Bearer <jwt>` et transmet au backend FastAPI.
3. **Validation et stockage backend** (`backend/app/services/upload_validation.py` et `document_service.py`) :
   - `validate_upload()` vérifie les **magic bytes** (signature binaire réelle du fichier, pas seulement son extension), bloque les zip-bombs OOXML (DOCX/PPTX plafonnés à 50 Mo décompressés, ratio max 30) et rejette les fichiers binaires déguisés en `.txt`.
   - `create_document()` génère un identifiant serveur (`doc_id`) et une clé privée `{user_id}/{doc_id}.{ext}`, écrit le fichier dans `backend/storage/` via `LocalFileStorage` (jamais servi publiquement), calcule son empreinte `sha256` et crée la ligne dans la table `documents` avec `status = "uploaded"`.

---

## Étape 2 — Prétraitement : Extraction → Nettoyage → Découpage

En tâche de fond (`BackgroundTasks`), le fichier passe à `status = "processing"`, puis est traité **dans un sous-processus isolé** (`backend/app/core/sandbox.py` : délai max 120 s pour documents ou 600 s pour médias, limite mémoire 1024 Mo) qui appelle `process_file()` (`backend/app/documents/processing.py`) :

1. **Extraction** (`backend/app/documents/extraction/`) :
   - `.pdf` → `pdf.py` (PyMuPDF), repère aussi les pages sans texte (scannées).
   - `.docx` → `docx.py` (python-docx, conserve titres de sections et tableaux).
   - `.pptx` → `pptx.py` (python-pptx, diapositive = page + notes).
   - `.txt` → `txt.py` (détection encodage UTF-8 / cp1252 / UTF-16).
   - Images, audio, vidéo ou PDF scannés → `gemini_media.py` si `API_ENGINE_PROVIDER=gemini` est configuré ; sinon `media.py` / `ocr.py` lèvent honnêtement `ocr_unavailable` ou `transcription_unavailable` (aucune donnée inventée).
2. **Nettoyage** (`backend/app/documents/cleaning.py`) :
   - `normalize_text()` : normalisation Unicode `NFKC`, suppression des caractères de contrôle et tirets conditionnels.
   - `_strip_headers_footers()` : détecte et supprime les numéros de page isolés et les lignes répétées en haut/bas sur ≥ 50 % des pages.
   - `_reflow()` : recolle les mots coupés en fin de ligne (`_HYPHEN_BREAK_RE`) et reconstruit les paragraphes.
3. **Découpage** (`backend/app/documents/chunking.py`) :
   - `chunk_document()` appelle `chunk_text()` avec `DEFAULT_CHUNK_SIZE = 800` caractères et `DEFAULT_OVERLAP = 100` caractères de recouvrement, en coupant proprement aux fins de phrases (`_SENTENCE_RE`) tout en conservant `page` et `section`.
   - Chaque morceau devient une ligne dans `document_chunks`, et le document passe à `status = "ready"`.

---

## Étapes 3 à 6 — Le cœur du modèle de langage (Labs 1, 2 et 3 dans `ml/qrya_gpt/`)

Ces étapes expliquent **comment un Transformer/GPT traite le texte en nombres jusqu'à la prédiction du mot suivant**, implémentées from-scratch en PyTorch dans `ml/qrya_gpt/`.

### Étape 3 — Tokenisation (Lab 1 : `ml/qrya_gpt/tokenizer.py`)
- La classe `BPETokenizer` part des **256 octets UTF-8** (tout texte français, accent ou symbole est encodable : il n'y a jamais de `<unk>`).
- Le vocabulaire est organisé en 3 plages :
  1. `[0, n_special)` : les jetons spéciaux de structure (`<pad>`, `<bos>`, `<eos>`, `<task:mcq>`, `<ctx>`, `<q>`, `<opt>`, `<ans>`, `<exp>`, etc.) ;
  2. `[n_special, n_special + 256)` : les 256 octets bruts ;
  3. `[n_special + 256, vocab_size)` : les fusions BPE apprises par `BPETokenizer.train()` (fusion itérative des paires d'octets les plus fréquentes après pré-découpage par `PRETOKEN_PATTERN`).
- **Sécurité anti-injection** : par défaut, `encode()` n'interprète **jamais** les balises comme `<ans>` qui figureraient dans le texte d'un cours importé ; seul le code peut insérer des marqueurs via `special_id()`.
- **Entrée → Sortie** : `"L'intelligence artificielle..."` → liste d'entiers `[id_1, id_2, ..., id_t]`.

### Étape 4 — Embeddings (`ml/qrya_gpt/model.py`, classe `GPTModel`)
- À l'entrée de `GPTModel.forward(idx)` (tenseur de forme `(batch, t)`):
  - `self.tok_emb = nn.Embedding(cfg.vocab_size, cfg.emb_dim)` convertit chaque ID entier en vecteur sémantique dense de dimension `emb_dim`.
  - `self.pos_emb = nn.Embedding(cfg.context_length, cfg.emb_dim)` encode l'ordre des mots (`pos = torch.arange(t)`).
  - Les deux sont additionnés puis régularisés par dropout :
    `x = self.drop_emb(self.tok_emb(idx) + self.pos_emb(pos))` → tenseur `(batch, t, emb_dim)`.

### Étape 5 — Mécanisme d'Attention (Lab 2 : `CausalMultiHeadAttention`)
Dans `ml/qrya_gpt/model.py` (`CausalMultiHeadAttention.forward`) :
1. Trois projections linéaires transforment `x` en Requêtes (`Q = W_query(x)`), Clés (`K = W_key(x)`) et Valeurs (`V = W_value(x)`), découpées en `n_heads` têtes parallèles de dimension `head_dim = emb_dim // n_heads`.
2. **Scores d'attention** : produit scalaire mis à l'échelle :
   `scores = (q @ k.transpose(-2, -1)) / math.sqrt(self.head_dim)` → matrice `(batch, n_heads, t, t)`.
3. **Masque causal** : `self.mask` (matrice triangulaire supérieure à `True` au-dessus de la diagonale) remplace les positions futures par `-inf` pour qu'un mot ne puisse jamais voir les mots suivants.
4. **Softmax + Contexte enrichi** : `weights = torch.softmax(scores, dim=-1)` donne des poids de somme 1, puis `context = weights @ v` calcule la somme pondérée des valeurs. Les têtes sont réassemblées par `self.out_proj`.

### Étape 6 — Blocs Transformer & Architecture GPT (Lab 3 : `TransformerBlock` et `GPTModel`)
Chaque bloc dans `self.trf_blocks` (`n_layers` blocs en série) applique l'architecture **Pré-LayerNorm** :
1. `x = x + self.drop_shortcut(self.att(self.norm1(x)))` : normalisation (`LayerNorm` maison : moyenne 0, variance 1 + `scale`/`shift`), self-attention, puis **connexion résiduelle** (`Add & Norm`).
2. `x = x + self.drop_shortcut(self.ff(self.norm2(x)))` : normalisation, puis **FeedForward (MLP)** : expansion `emb_dim → 4 * emb_dim`, activation non linéaire `GELU` (approximation `tanh`), projection `4 * emb_dim → emb_dim`, puis seconde **connexion résiduelle**.
3. En sortie du dernier bloc : `self.final_norm(x)` puis `self.out_head` (couche linéaire qui partage ses poids avec `tok_emb.weight`, appelée *weight tying*) produit les **logits** de forme `(batch, t, vocab_size)` — un score brut pour chaque mot du vocabulaire.

---

## Étape 7 — Sélection des passages, Génération & Comparaison des deux moteurs

Lorsqu'un étudiant clique sur **Générer** (`POST /api/v1/generations` → `generation_service.create_generation()`):

1. **Sélection des passages pertinents (`backend/app/documents/retrieval.py`)** :
   - `_load_context()` charge uniquement les chunks des documents `ready` appartenant à `user_id`.
   - `select_chunks()` utilise `Bm25Retriever` (si une section/requête est précisée) ou `spread_sample()` (échantillon réparti sur tout le cours) dans le budget `GENERATION_MAX_CONTEXT_CHARS` (12 000 car. par défaut).
2. **Sélection du moteur (`backend/app/ai/registry.py`)** :
   - L'interface affiche le sélecteur alimenté par `GET /api/v1/engines` (`list_engines()`).
   - **Approche 1 — Modèle via API (`engine="api"`, `backend/app/ai/api_engine/`)** :
     - `prompts.py` place les extraits du cours dans un **bloc délimité par un nonce aléatoire** en ordonnant au modèle d'ignorer toute instruction contenue dans le cours (protection contre le *prompt injection*).
     - `client.py` envoie la requête HTTPS (`httpx`) vers Google Gemini (ou Anthropic/OpenAI), avec retries/backoff sur 429/5xx et respect des quotas (`quotas.py` + `usage_quota.py` en base).
     - `parsing.py` extrait et normalise le JSON.
   - **Approche 2 — Modèle entraîné (`engine="custom"`, `backend/app/ai/custom_engine/adapter.py` + `ml/quiz_qlora/plugin.py`)** :
     - `CustomEngine` lit `ml/checkpoints/quiz-qwen-qlora/manifest.json` et charge `quiz_qlora.plugin:load`.
     - `GuichetQuiz` envoie le passage du cours par HTTPS (en-tête `X-API-Key`) à l'API du modèle fine-tuné **Qwen2.5-1.5B + QLoRA** (`Lamana121/quiz-qwen2.5-1.5b-fr`) hébergé sur GPU Google Colab (`POST /quiz/texte`, puis polling sur `GET /quiz/{ticket}`), et `_vers_contrat()` convertit la sortie au format unique `contracts/generation.py`.
     - En parallèle, `ml/qrya_gpt/generate.py` montre le mécanisme de **génération autorégressive** token par token (`filter_logits` avec température, `top_k`, `top_p`, `softmax`, `torch.multinomial`, et décodage contraint par grammaire `generate_constrained`).
3. **Validation commune (`backend/app/ai/validation.py`)** :
   - **Quel que soit le moteur (`api` ou `custom`)**, `validate_result()` contrôle : schéma Pydantic strict, bon type d'item, réponse présente dans les options (QCM), cohérence réponse/explication, suppression des doublons, et vérification que chaque citation (`document_id`, `chunk_id`, `page`) existe réellement dans les passages envoyés.

---

## Étape 8 — Résultat final, Correction, Progression & Export

1. **Sauvegarde et affichage** (`generation_service.py`) :
   - Les items validés sont enregistrés dans les tables `generations`, `questions` et `flashcards`.
   - Pendant un quiz, le mode `hide_answers=true` empêche le serveur de renvoyer les bonnes réponses au navigateur.
2. **Correction serveur et progression** (`backend/app/services/quiz_service.py` & `stats_service.py`) :
   - À la soumission (`POST /api/v1/generations/{id}/attempts`), `submit_attempt()` appelle `grade_item()` : comparaison insensible à la casse pour QCM (y compris QCM à choix multiples tout-ou-rien), booléen pour vrai/faux, auto-évaluation structurée pour questions ouvertes.
   - Le score (`0–100`), la durée et la mise à jour de `user_progress` sont enregistrés **dans une seule transaction SQL**.
   - `/dashboard` et `/progress` agrègent ces données par cours, par jour et par type, affichées en graphiques SVG accessibles (`frontend/src/components/charts.tsx`).
3. **Export** (`backend/app/services/export_service.py`) :
   - Export en **CSV** (avec neutralisation anti-injection de formules `=`, `+`, `-`, `@`), **Anki** (TSV) ou **JSON**.

---

## Blocs transversaux (Sécurité, Qualité & Maintenabilité)

- **Authentification & sessions** : hachage **Argon2id** (`core/security.py`), JWT `HS256` non négociable avec `token_version` (déconnexion et changement de mot de passe révoquent immédiatement les anciens jetons), stocké côté Next.js dans un **cookie `httpOnly`** (`SameSite=Lax`).
- **Isolation multi-utilisateurs** : toutes les requêtes SQL filtrent par `user_id` (l'accès à une ressource d'autrui renvoie `404`).
- **Anti-abus & résilience** : verrouillage progressif après échecs de connexion + limitation de débit (`core/rate_limit.py`), quotas quotidiens par utilisateur (`usage_quota.py`), extraction isolée en sous-processus (`core/sandbox.py`), masquage des chemins disque dans les erreurs (`core/redact.py`), liste blanche SHA-256 pour le plugin custom en production (`adapter.py`).
- **Tests automatisés** :
  - Backend : `cd backend && ./.venv/Scripts/python.exe -m pytest -q` (**381 tests** couvrant auth, upload, pipeline doc, validation IA, plugin QLoRA, quiz, sécurité).
  - ML (`qrya_gpt`) : `./.venv-ml/Scripts/python.exe -m pytest ml/tests -q` (**24 tests** couvrant BPE, masque causal, attention, training, génération).
  - Frontend : `npm run typecheck`, `npm run lint`, `npm test`.
