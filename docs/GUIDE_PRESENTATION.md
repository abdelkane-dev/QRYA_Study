# Guide simple pour ta soutenance (de l'entrée à la sortie)

Ce document suit **exactement tes deux images de présentation**, en français simple, avec le trajet complet des données **fichier par fichier** (`.txt`, `.pdf`, `.docx`, `.pptx`, `.png`/`.jpg`, `.mp4`/`.mp3`) jusqu'au résultat final.

---

## Réponse rapide sur les modèles du projet (2 moteurs uniquement)

Dans la plateforme web QRYA Study Studio, il n'y a que **2 moteurs de génération** :
1. **Moteur A — IA en ligne (`api`)** : **Google Gemini** (`gemini-3.5-flash-lite`), code dans `backend/app/ai/api_engine/`.
2. **Moteur B — Modèle entraîné (`custom`)** : **Qwen2.5-1.5B + QLoRA** (`Lamana121/quiz-qwen2.5-1.5b-fr` sur GPU Google Colab), code dans `ml/quiz_qlora/plugin.py` + `api/main.py` + `api/modele.py`.

*(Précision si le prof voit le dossier `ml/qrya_gpt/` dans l'explorateur : c'est le code PyTorch d'exemple du Transformer qui était dans le dépôt de base avant l'intégration du modèle QLoRA de Colab. Il sert à illustrer le fonctionnement d'un GPT et pour les tests unitaires, il n'est pas utilisé pour générer dans l'application.)*

---

## Trajet complet d'un fichier : de l'import jusqu'au résultat (Étapes 1 → 8)

### Étape 1 — L'étudiant envoie un fichier (`frontend` → `backend/storage/`)
- **Fichiers traversés** :
  1. `frontend/src/components/document-uploader.tsx` : vérifie l'extension et la taille (20 Mo max pour documents, 14 Mo max pour médias) puis envoie vers `/api/proxy/courses/{id}/documents`.
  2. `backend/app/services/upload_validation.py` (`validate_upload`) : vérifie la signature binaire réelle du fichier (magic bytes), bloque les zip-bombs OOXML et les fichiers binaires renommés en `.txt`.
  3. `backend/app/services/document_service.py` (`create_document`) : enregistre le fichier en privé dans `backend/storage/{user_id}/{doc_id}.{ext}` et crée la fiche en base (`status = "uploaded"`).

### Étape 2 — Tous les formats deviennent du texte propre (`backend/app/documents/`)
En tâche de fond (`document_service.py` → `process_document`), le fichier passe dans un sous-processus isolé (`backend/app/core/sandbox.py`) qui appelle `process_file()` dans `backend/app/documents/processing.py` :

1. **Extraction selon le type de fichier** (`backend/app/documents/extraction/__init__.py`) :
   - **`.txt`** → `txt.py` (`extract_txt`) : lit le texte brut (UTF-8 / cp1252 / UTF-16).
   - **`.pdf`** → `pdf.py` (`extract_pdf`) : lit le texte page par page avec PyMuPDF ; si une page est scannée (< 25 caractères), il la convertit en PNG et l'envoie à l'OCR (`gemini_media.py`).
   - **`.docx`** → `docx.py` (`extract_docx`) : extrait paragraphes, titres de sections et tableaux.
   - **`.pptx`** → `pptx.py` (`extract_pptx`) : extrait le texte de chaque diapositive et les notes du présentateur.
   - **`.png` / `.jpg` / `.jpeg` / `.webp`** → `media.py` (`extract_image`) → `gemini_media.py` (`image_to_text`) : envoie l'image encodée en base64 à Gemini pour transcrire tout le texte visible (**OCR → texte**).
   - **`.mp4` / `.mov` / `.webm` / `.mp3` / `.wav` / `.m4a`** → `media.py` (`extract_media`) → `gemini_media.py` (`transcribe_segments`) : envoie le média à Gemini (≤ 14 Mo) pour obtenir la **transcription horodatée (`mm:ss–mm:ss`) en texte** (paroles + texte important à l'écran).
2. **Nettoyage** (`backend/app/documents/cleaning.py` → `clean_document`) : normalise l'Unicode, retire les numéros de page et en-têtes/pieds répétés, recolle les mots coupés.
3. **Découpage** (`backend/app/documents/chunking.py` → `chunk_document`) : coupe en morceaux d'environ **800 caractères** (recouvrement **100 caractères**) et enregistre chaque morceau dans la table `document_chunks` (`status = "ready"`).

> **Point clé à dire au prof** : À la fin de l'étape 2, **tous les formats** (PDF, Word, PowerPoint, image, vidéo, audio, texte) sont devenus la **même chose** en base de données : des passages de texte propre (`DocumentChunk`). Aucun des deux moteurs de génération ne touche directement aux fichiers binaires.

### Étapes 3 à 6 — Comment le Transformer traite ce texte (dans `ml/qrya_gpt/`)
1. **Tokenisation** (`ml/qrya_gpt/tokenizer.py` → `BPETokenizer`) : découpe la phrase en sous-mots et donne un numéro entier à chaque morceau (base 256 octets UTF-8, zéro mot inconnu).
2. **Embeddings** (`ml/qrya_gpt/model.py` → `tok_emb + pos_emb`) : transforme chaque numéro en vecteur numérique de sens + vecteur de position.
3. **Attention causale** (`ml/qrya_gpt/model.py` → `CausalMultiHeadAttention`) : calcule quels mots se relient entre eux (`Q·K / √d_head`), masque le futur (`-inf`), applique `softmax`.
4. **Blocs Transformer** (`ml/qrya_gpt/model.py` → `TransformerBlock` & `GPTModel`) : enchaîne `LayerNorm → Attention → Résiduel → LayerNorm → FeedForward (GELU) → Résiduel` pour prédire les scores du prochain token.

---

### Étape 7 — Architecture interne des 2 moteurs de génération

Quand l'étudiant clique sur **Générer** (`POST /api/v1/generations` → `backend/app/services/generation_service.py` → `create_generation`) :

**Tronc commun d'entrée :**
1. `_load_context()` lit les `DocumentChunk` (issus de TXT, PDF, DOCX, PPTX, image OCR ou vidéo/audio transcrite) en base.
2. `backend/app/documents/retrieval.py` (`select_chunks` via `Bm25Retriever` ou `spread_sample`) retient les meilleurs passages dans un budget de **12 000 caractères**.
3. `backend/app/ai/registry.py` (`get_engine`) aiguille vers **Moteur A** ou **Moteur B** :

#### Moteur A — IA en ligne (`api` — Gemini) : fichier par fichier
1. **`backend/app/ai/api_engine/engine.py`** (`ApiEngine.generate`) : vérifie le budget (`max_prompt_chars = 60 000`) et découpe le nombre d'éléments demandé en lots (`batch_size = 10`).
2. **`backend/app/ai/api_engine/prompts.py`** (`build_prompt`) : assemble les consignes pédagogiques (QCM, Vrai/Faux, Ouvertes, Flashcards ou Résumé) et place les passages du cours dans un bloc à nonce aléatoire (anti prompt-injection).
3. **`backend/app/ai/api_engine/client.py`** (`ApiClient.complete` → `GeminiAdapter`) : vérifie les quotas (`quotas.py`), envoie la requête HTTPS à **Google Gemini** (`gemini-3.5-flash-lite`) avec jusqu'à 5 relances automatiques en cas de pic `503`/`429`.
4. **`backend/app/ai/api_engine/parsing.py`** (`parse_items`) : extrait le JSON renvoyé par Gemini et le transforme en objets typés du contrat (`McqItem`, `FlashcardItem`, etc.).

#### Moteur B — Modèle QLoRA (`custom` — Colab GPU) : fichier par fichier
1. **`backend/app/ai/custom_engine/adapter.py`** (`CustomEngine.generate`) : lit `ml/checkpoints/quiz-qwen-qlora/manifest.json` (vérifie que le type demandé est `mcq` ou `flashcard`), puis `_windows()` redécoupe chaque passage en **fenêtres de 3 phrases (≤ 480 caractères)**.
2. **`ml/quiz_qlora/plugin.py`** (`GuichetQuiz.generate_item` → `_demander`) : vérifie qu'il y a au moins 80 caractères, envoie la fenêtre en HTTPS (`POST /quiz/texte`, en-tête `X-API-Key`) vers le guichet Colab et suit l'avancement via `GET /quiz/{ticket}`.
3. **Sur Google Colab (`api/main.py` → `api/modele.py`)** : le serveur FastAPI reçoit la requête, exécute le modèle entraîné **`Lamana121/quiz-qwen2.5-1.5b-fr` (Qwen2.5-1.5B + QLoRA)** sur GPU T4 pour générer 2 QCM ou 2 flashcards en JSON.
4. **`ml/quiz_qlora/plugin.py` (`_vers_contrat`) → `adapter.py`** : convertit le JSON de Colab (`choix`, `reponse`, `recto`, `verso`) au format exact du contrat QRYA et rattache la citation (`document_id`, `chunk_id`, `page`, `section`).

**Convergence finale avant sauvegarde :**
- **`backend/app/ai/validation.py`** (`validate_result`) : contrôle les sorties des **deux** moteurs (schéma Pydantic, réponse présente dans les options, suppression des doublons, vérification que les sources citées existent vraiment).
- **`backend/app/services/generation_service.py`** : enregistre le résultat en base (`generations`, `questions`, `flashcards`).

### Étape 8 — Résultat, Correction serveur & Export
- `backend/app/services/quiz_service.py` (`submit_attempt`, `grade_item`) : pendant le quiz, les réponses restent masquées (`hide_answers=true`). À la soumission, le serveur corrige, calcule la note sur 100 et met à jour `user_progress`.
- `backend/app/services/stats_service.py` : calcule les courbes `/dashboard` et `/progress`.
- `backend/app/services/export_service.py` : exporte vers **CSV**, **Anki (TSV)** ou **JSON**.

---

## Comparaison réelle mesurée par format (`ml/scripts/compare_engines.py --count 2`)

| Format d'entrée | Étape 2 (Vers texte propre) | Moteur A : Gemini (`api`) | Moteur B : QLoRA (`custom` sur Colab) |
|---|---|---|---|
| **`.txt`** | `txt.py` → **100,0 %** | QCM **100,0 %** (6,3 s) · Cartes **100,0 %** (8,4 s) | QCM **100,0 %** (21,8 s) · Cartes **100,0 %** (12,3 s) |
| **`.pdf`** | `pdf.py` (+ OCR si scan) → **100,0 %** | QCM **100,0 %** (8,9 s) · Cartes **100,0 %** (5,7 s) | QCM **100,0 %** (22,8 s) · Cartes **100,0 %** (8,0 s) |
| **`.docx`** | `docx.py` → **100,0 %** | QCM **100,0 %** (6,8 s) · Cartes **100,0 %** (2,3 s) | QCM **100,0 %** (19,8 s) · Cartes **100,0 %** (7,7 s) |
| **`.pptx`** | `pptx.py` → **100,0 %** | QCM **100,0 %** (2,5 s) · Cartes **100,0 %** (5,0 s) | QCM **100,0 %** (19,4 s) · Cartes **100,0 %** (8,9 s) |
| **`.png` / `.jpg`** | `media.py` + `gemini_media.py` (OCR) → **100,0 %** | QCM **100,0 %** (8,0 s) · Cartes **100,0 %** (8,8 s) | Sur texte OCR extrait : QCM **100,0 %** (18,7 s) · Cartes **100,0 %** (9,2 s) |
| **`.mp4` / `.mp3` (≤ 14 Mo)** | `media.py` + `gemini_media.py` (Transcription) | **Supporté** (transcription + génération) | **Compatible sur texte transcrit** (génère QCM/Cartes sur le texte) |
| **Types de sorties gérés** | — | **100 % (5/5)** : QCM, Vrai/Faux, Ouvertes, Cartes, Résumé | **40 % (2/5)** : QCM et Flashcards uniquement |
| **Moyenne globale (10 essais)** | **100,0 %** | **100,0 %** valides (~6,3 s/appel) | **100,0 %** valides sur QCM & Cartes (~14,9 s/appel) |
