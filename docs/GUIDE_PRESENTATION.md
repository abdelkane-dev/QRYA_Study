# Guide simple pour ta soutenance (de l'entrée à la sortie)

Ce document suit **les 8 étapes de tes deux schémas**, en français simple, avec **le nom exact des dossiers et fichiers** à montrer au professeur.

---

## Où se trouve quoi dans le projet ?

| Rôle | Dossier et fichiers principaux |
|---|---|
| **Site web (Interface utilisateur)** | `frontend/src/app/` (pages Next.js + proxy sécurisé) et `frontend/src/components/` |
| **Serveur principal (API & logique)** | `backend/app/main.py`, `backend/app/api/routes/`, `backend/app/services/` |
| **Lecture et nettoyage des fichiers** | `backend/app/documents/` (`processing.py`, `extraction/`, `cleaning.py`, `chunking.py`, `retrieval.py`) |
| **Modèle 1 : IA en ligne (`api` — Gemini)** | `backend/app/ai/api_engine/` (`config.py`, `prompts.py`, `client.py`, `parsing.py`, `engine.py`, `quotas.py`) |
| **Modèle 2 : Modèle entraîné (`custom` — QLoRA)** | `ml/quiz_qlora/plugin.py` (connecteur Colab) + `ml/checkpoints/quiz-qwen-qlora/` (`manifest.json`, `guichet.json`), chargé par `backend/app/ai/custom_engine/adapter.py` |
| **Modèle GPT PyTorch from-scratch** | `ml/qrya_gpt/` (`tokenizer.py`, `model.py`, `dataset.py`, `train.py`, `generate.py`) + essai CPU dans `ml/checkpoints/qrya-gpt-pretrain/` |
| **Contrôle qualité des questions** | `backend/app/ai/validation.py` |
| **Tests automatisés et comparaison** | `backend/tests/`, `ml/tests/`, `tests/e2e/`, `ml/scripts/compare_engines.py` |

---

## Le trajet d'une donnée, étape par étape

Exemple concret : *« L'intelligence artificielle permet aux machines d'apprendre et de prendre des décisions. »*

### Étape 1 — L'étudiant envoie son cours (Import)
- **Ce qui se passe** : l'utilisateur dépose un fichier sur le site. Le serveur vérifie son vrai format (signature binaire, pas juste l'extension) et sa taille (20 Mo max pour les documents, 14 Mo pour les médias), puis le range dans le dossier privé `backend/storage/`.
- **Entrée → Sortie** : fichier `cours.pdf` → stocké en privé + fiche créée en base (`status = "uploaded"`).
- **Fichier à montrer** : `backend/app/services/document_service.py` (`create_document`) et `backend/app/services/upload_validation.py`.

### Étape 2 — Extraction, nettoyage et découpage (Prétraitement)
- **Ce qui se passe** : dans un sous-processus isolé (`backend/app/core/sandbox.py`), `process_file()` fait 3 étapes :
  1. **Extraction** (`backend/app/documents/extraction/`) : lit le texte des `.pdf`, `.docx`, `.pptx`, `.txt` (et via `gemini_media.py` pour images, audio, vidéo et PDF scannés si Gemini est configuré).
  2. **Nettoyage** (`cleaning.py`) : normalise les caractères, retire les numéros de page et les en-têtes/pieds répétés, recolle les mots coupés.
  3. **Découpage** (`chunking.py`) : coupe en morceaux d'environ **800 caractères** avec un recouvrement de **100 caractères** pour garder le contexte.
- **Entrée → Sortie** : document brut → liste de morceaux propres en base (`document_chunks`, `status = "ready"`).
- **Fichier à montrer** : `backend/app/documents/processing.py` (`process_file`).

### Étape 3 — Tokenisation (Texte → Nombres)
- **Ce qui se passe** : un modèle de langage ne lit que des nombres. Le tokenizer découpe la phrase en sous-mots (**tokens**) et associe un **identifiant entier** à chacun. Notre tokenizer BPE part des **256 octets UTF-8**, donc aucun mot ni accent français n'est jamais « inconnu ».
- **Entrée → Sortie** : `"L'intelligence artificielle..."` → `["L'", "intelligence", "artificielle", ...]` → `[101, 3527, 873, ...]`.
- **Fichier à montrer** : `ml/qrya_gpt/tokenizer.py` (`BPETokenizer.train` et `encode`).

### Étape 4 — Embeddings (Nombres → Vecteurs de sens)
- **Ce qui se passe** : chaque identifiant entier est converti en un **vecteur numérique** qui représente son sens (`tok_emb`), auquel on ajoute un vecteur qui indique **la position du mot dans la phrase** (`pos_emb`).
- **Entrée → Sortie** : `[101, 3527, 873]` → vecteurs `[0.12, -0.03, ...]` + position.
- **Fichier à montrer** : `ml/qrya_gpt/model.py` (`GPTModel.tok_emb` et `GPTModel.pos_emb`).

### Étape 5 — Mécanisme d'Attention (Comprendre les liens entre mots)
- **Ce qui se passe** : chaque mot regarde les mots précédents pour comprendre le contexte. Le modèle calcule des scores entre mots (Requête × Clé), **masque les mots du futur** (masque causal) pour ne pas tricher, transforme les scores en probabilités (`softmax`) et combine les valeurs (`V`).
- **Entrée → Sortie** : vecteurs isolés → vecteurs enrichis par le contexte de la phrase.
- **Fichier à montrer** : `ml/qrya_gpt/model.py` (`CausalMultiHeadAttention.forward`).

### Étape 6 — Blocs Transformer & Architecture GPT
- **Ce qui se passe** : les vecteurs traversent plusieurs blocs identiques empilés (`TransformerBlock`). Chaque bloc enchaîne : normalisation (`LayerNorm`) → attention → connexion résiduelle → normalisation → réseau `FeedForward` (`GELU`) → connexion résiduelle. La couche finale donne un score pour chaque mot possible du vocabulaire.
- **Entrée → Sortie** : vecteurs de contexte → scores (probabilités) du prochain token.
- **Fichier à montrer** : `ml/qrya_gpt/model.py` (`TransformerBlock` et `GPTModel`).

### Étape 7 — Génération et choix entre les deux moteurs
- **Sélection des passages** : `Bm25Retriever` (`backend/app/documents/retrieval.py`) choisit les passages les plus pertinents du cours dans la limite de caractères autorisée.
- **Les deux moteurs interchangeables** (`backend/app/ai/registry.py`) :
  - **IA en ligne (`api`)** : `backend/app/ai/api_engine/engine.py` envoie le texte (protégé contre l'injection de prompt) à **Google Gemini**.
  - **Modèle entraîné (`custom`)** : `backend/app/ai/custom_engine/adapter.py` charge `ml/quiz_qlora/plugin.py`, qui envoie le passage au modèle **Qwen2.5-1.5B + QLoRA** (`Lamana121/quiz-qwen2.5-1.5b-fr`) tournant sur GPU Colab.
- **Contrôle qualité commun** : `validate_result()` (`backend/app/ai/validation.py`) vérifie le format, supprime les doublons et vérifie que chaque source citée vient bien du cours.

### Étape 8 — Résultat final, Correction & Suivi
- **Quiz et correction** : pendant le quiz, les bonnes réponses sont cachées côté serveur (`hide_answers=true`). À la validation, `submit_attempt()` (`backend/app/services/quiz_service.py`) corrige sur le serveur, calcule la note sur 100 et met à jour les statistiques (`stats_service.py`).
- **Export** : `export_service.py` permet d'exporter en CSV, Anki ou JSON.

---

## Comparaison réelle des 2 modèles (par type de fichier et de sortie)

### 1. Capacités par type de fichier et de sortie (d'après le code)

| Critère | IA en ligne (`api` — Gemini) `backend/app/ai/api_engine/` | Modèle entraîné (`custom` — QLoRA) `ml/quiz_qlora/` |
|---|---|---|
| **Fichiers `.txt`, `.pdf` (texte), `.docx`, `.pptx`** | **100 %** (extraction `backend/app/documents/`) | **100 %** (même extraction texte avant appel) |
| **Images, Audio, Vidéo, PDF scannés** | **Supporté** (via `gemini_media.py` si clé Gemini active) | **0 %** (accepte uniquement du texte extrait) |
| **Types de sorties générées** | **100 % (5/5)** : QCM, Vrai/Faux, Ouvertes, Flashcards, Résumé | **40 % (2/5)** : QCM (`mcq`) et Flashcards (`flashcard`) uniquement |

### 2. Mesure réelle sur fichiers de test (`ml/scripts/compare_engines.py --count 2`)

Mesure effectuée en conditions réelles avec le pipeline complet (`process_file` → moteur → `validate_result`) sur 4 fichiers créés (`.txt`, `.pdf`, `.docx`, `.pptx`), en demandant 2 QCM et 2 Flashcards par fichier (16 éléments demandés par moteur) :

| Type de fichier | Extraction | Gemini (`api` — `gemini-3.5-flash-lite`) | QLoRA (`custom` — `quiz-qwen-qlora`) |
|---|---|---|---|
| **`.txt`** (799 car.) | **100,0 %** | QCM : **100,0 %** (2/2 en 2,6 s) · Flashcards : **100,0 %** (2/2 en 9,8 s) | *Non mesuré (guichet Colab éteint : `QUIZ_API_URL` vide)* |
| **`.pdf`** (796 car.) | **100,0 %** | QCM : **100,0 %** (2/2 en 16,1 s) · Flashcards : **100,0 %** (2/2 en 1,4 s) | *Non mesuré (guichet Colab éteint)* |
| **`.docx`** (899 car.) | **100,0 %** | QCM : **100,0 %** (2/2 en 1,8 s) · Flashcards : **100,0 %** (2/2 en 1,6 s) | *Non mesuré (guichet Colab éteint)* |
| **`.pptx`** (837 car.) | **100,0 %** | QCM : **100,0 %** (2/2 en 1,8 s) · Flashcards : **100,0 %** (2/2 en 1,4 s) | *Non mesuré (guichet Colab éteint)* |
| **Moyenne globale** | **100,0 %** | **100,0 %** d'éléments valides (8/8 essais réussis) | *À mesurer dès que Colab est allumé* |

**Pour obtenir les % réels du modèle QLoRA face à Gemini dès que tu allumes Colab (`allumer_le_guichet.ipynb`) :**
```bash
# 1. Mets l'URL trycloudflare.com dans .env (ligne QUIZ_API_URL=...)
# 2. Lance le comparateur réel :
cd ~/Documents/QRYA_Study
./backend/.venv/Scripts/python.exe ml/scripts/compare_engines.py --count 2
```
