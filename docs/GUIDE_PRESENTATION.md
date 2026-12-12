# Guide simple pour ta soutenance (de l'entrée à la sortie)

Ce document suit **exactement les 8 étapes de tes deux schémas**. Pas de mots compliqués : pour chaque étape, tu as **ce que fait le code**, **un exemple concret**, **le fichier à montrer** et **la phrase prête à dire au prof**.

---

## L'idée générale en 15 secondes (avant de commencer)

> « QRYA Study Studio transforme un cours (PDF, Word, PowerPoint, texte) en quiz, flashcards et résumés. Le code nettoie et découpe le cours en morceaux, puis l'envoie au choix soit à une **IA en ligne (Gemini)**, soit au **modèle QLoRA qu'on a entraîné**, avant de vérifier automatiquement les questions et de corriger l'étudiant sur le serveur. »

---

## Le trajet d'une donnée, étape par étape

On prend l'exemple de ton schéma :
> *« L'intelligence artificielle permet aux machines d'apprendre et de prendre des décisions. »*

---

### Étape 1 — L'étudiant envoie son cours (Import)

- **Ce qui se passe** : l'étudiant glisse son fichier sur le site. Avant de l'accepter, le serveur vérifie son vrai format (pas juste le nom `.pdf` ou `.docx`), sa taille max (20 Mo), et l'enregistre dans un dossier privé (`backend/storage/`).
- **Entrée → Sortie** : un fichier `cours.pdf` → enregistré en privé + une ligne dans la base avec le statut `uploaded`.
- **Fichier à montrer** : `backend/app/services/document_service.py` (fonction `create_document`).
- **Ce que tu dis au prof** :
  > *« Quand l'étudiant dépose un fichier, on ne lui fait pas confiance aveuglément : on vérifie sa vraie signature binaire et sa taille, on le range dans un dossier privé, et on crée une fiche en base de données. »*

---

### Étape 2 — Le code lit, nettoie et découpe le cours (Prétraitement)

- **Ce qui se passe** : en arrière-plan (dans un processus séparé pour ne pas bloquer le site), le code fait 3 choses dans l'ordre :
  1. **Extraire** le texte brut du PDF, Word, PowerPoint ou TXT.
  2. **Nettoyer** les caractères bizarres, les numéros de page et les en-têtes répétés sur toutes les pages.
  3. **Découper** le texte en petits morceaux d'environ **800 caractères** (avec un petit recouvrement de **100 caractères** entre deux morceaux pour ne pas couper une idée en deux).
- **Entrée → Sortie** : un gros fichier PDF → une liste de petits morceaux propres enregistrés en base (`status = "ready"`).
- **Fichier à montrer** : `backend/app/documents/processing.py` (fonction `process_file`, qui appelle `extract` → `clean_document` → `chunk_document`).
- **Ce que tu dis au prof** :
  > *« Un cours entier est trop long pour un modèle d'IA. Donc notre fonction `process_file` extrait le texte, enlève les numéros de page et les répétitions, puis le découpe en morceaux de 800 caractères prêts pour l'IA. »*

---

### Étape 3 — Découper en morceaux de mots et transformer en chiffres (Tokenisation — Lab 1)

*(À partir d'ici jusqu'à l'étape 6, tu expliques comment fonctionne le modèle de langage avec le code PyTorch qu'on a écrit dans `ml/qrya_gpt/`.)*

- **Ce qui se passe** : un modèle ne comprend pas les lettres, il ne comprend que les **nombres**. Le tokenizer découpe la phrase en petits bouts de mots (**tokens**) et associe un **numéro (ID)** à chacun grâce à un dictionnaire appris (méthode BPE, qui part des 256 octets donc aucun mot n'est jamais inconnu).
- **Entrée → Sortie** :
  - Entrée : `"L'intelligence artificielle..."`
  - Tokens : `["L'", "intelligence", "artificielle", ...]`
  - IDs (entiers) : `[101, 3527, 873, ...]`
- **Fichier à montrer** : `ml/qrya_gpt/tokenizer.py` (classe `BPETokenizer`, méthodes `train` et `encode`).
- **Ce que tu dis au prof** :
  > *« Comme dans le Lab 1, notre `BPETokenizer` découpe la phrase en sous-mots et remplace chaque morceau par un identifiant numérique entier. Comme on part des 256 octets, même les accents français passent sans erreur. »*

---

### Étape 4 — Donner du sens aux numéros (Embeddings)

- **Ce qui se passe** : un simple numéro (`3527`) ne dit pas si deux mots se ressemblent. Le modèle transforme donc chaque numéro en une **liste de nombres décimaux** (un **vecteur**), et ajoute un deuxième vecteur qui indique **la position du mot dans la phrase** (1er mot, 2e mot...).
- **Entrée → Sortie** :
  - Entrée : IDs `[101, 3527, 873]`
  - Sortie : un vecteur pour chaque mot, ex. `[0.12, -0.03, ...]` + sa position.
- **Fichier à montrer** : `ml/qrya_gpt/model.py` (dans `GPTModel` : `self.tok_emb` + `self.pos_emb`).
- **Ce que tu dis au prof** :
  > *« Chaque identifiant devient un vecteur numérique grâce à `tok_emb`, auquel on ajoute `pos_emb` pour que le modèle sache dans quel ordre arrivent les mots. »*

---

### Étape 5 — Repérer les mots importants entre eux (Attention — Lab 2)

- **Ce qui se passe** : chaque mot regarde les mots qui le précèdent pour comprendre le contexte (par exemple, relier *« machines »* à *« apprendre »* et *« décisions »*).
  - Le modèle calcule un **score** entre les mots (produit scalaire Requête × Clé),
  - **Cache les mots du futur** (masque triangulaire à `-inf` pour que le modèle ne triche pas en lisant la suite),
  - Applique `softmax` pour transformer les scores en pourcentages (somme = 100 %),
  - Mélange les vecteurs selon ces pourcentages.
- **Entrée → Sortie** : des vecteurs isolés → des vecteurs **enrichis par le contexte** de la phrase.
- **Fichier à montrer** : `ml/qrya_gpt/model.py` (classe `CausalMultiHeadAttention`, méthode `forward`).
- **Ce que tu dis au prof** :
  > *« Dans `CausalMultiHeadAttention`, on calcule qui est relié à qui avec Q, K et V. On met un masque causal pour bloquer les mots futurs, et softmax donne le poids de chaque mot précédent. »*

---

### Étape 6 — Passer dans les couches du modèle (Transformer Block — Lab 3)

- **Ce qui se passe** : le texte traverse plusieurs **blocs Transformer** empilés les uns après les autres. Chaque bloc fait toujours la même boucle :
  1. `LayerNorm` (remet les nombres à une échelle stable),
  2. `Attention` (comprendre les liens entre mots),
  3. `Add` (garde l'information d'origine grâce à la connexion résiduelle),
  4. `LayerNorm` puis `FeedForward` (petit réseau de neurones avec activation `GELU` pour réfléchir sur chaque mot),
  5. `Add` (garde encore l'information précédente).
- **Entrée → Sortie** : les vecteurs passent de bloc en bloc et deviennent à la fin un **score pour chaque mot possible du vocabulaire** (`out_head`).
- **Fichier à montrer** : `ml/qrya_gpt/model.py` (classe `TransformerBlock` et `GPTModel`).
- **Ce que tu dis au prof** :
  > *« Chaque `TransformerBlock` enchaîne normalisation, attention, connexion résiduelle, réseau FeedForward avec GELU, puis encore résiduelle. À la fin, la tête linéaire donne un score pour chaque mot du dictionnaire. »*

---

### Étape 7 — Prédire le texte et choisir entre nos 2 moteurs (Génération)

- **Comment le modèle écrit** : il regarde les scores de tous les mots, garde les plus probables (par exemple `quiz` = 0,45, `flashcard` = 0,30...), choisit le mot suivant, l'ajoute à la phrase, et recommence mot par mot (voir `ml/qrya_gpt/generate.py`).
- **Comment notre application l'utilise concrètement** (`POST /api/v1/generations`) :
  1. Le backend choisit les meilleurs morceaux du cours (`Bm25Retriever` dans `backend/app/documents/retrieval.py`).
  2. L'utilisateur choisit en haut de l'écran entre **deux moteurs branchés sur le même contrat** (`backend/app/ai/registry.py`) :
     - **IA en ligne (`api`)** : appelle Google Gemini via Internet (`backend/app/ai/api_engine/engine.py`). Rapide, gère QCM, vrai/faux, questions ouvertes, flashcards et résumés.
     - **Modèle QRYA (`custom`)** : appelle **le modèle entraîné par mon coéquipier** (`Qwen2.5-1.5B + QLoRA`), qui tourne sur GPU Google Colab et répond via le plugin `ml/quiz_qlora/plugin.py`. Gère QCM et flashcards.
  3. **Contrôle qualité automatique** (`backend/app/ai/validation.py`, fonction `validate_result`) : avant d'afficher quoi que ce soit, le serveur vérifie que la réponse est bien dans les options, enlève les doublons et vérifie que les sources citées existent vraiment dans le cours.
- **Ce que tu dis au prof** :
  > *« L'application sépare complètement la plateforme des modèles : les deux moteurs reçoivent exactement les mêmes morceaux de cours et renvoient le même format. Avant de sauvegarder, `validate_result` vérifie qu'il n'y a ni doublon ni fausse source. »*

---

### Étape 8 — Le résultat final pour l'étudiant

- **Ce qui se passe** :
  - L'étudiant reçoit son **Quiz**, ses **Flashcards** ou son **Résumé**.
  - Pendant le quiz, les bonnes réponses restent cachées sur le serveur (`hide_answers=true`).
  - Quand il valide, c'est **le serveur** qui corrige, calcule la note sur 100 et met à jour les graphiques de progression (`quiz_service.py` → `submit_attempt`).
  - Il peut aussi exporter ses révisions en **CSV**, **Anki** ou **JSON** (`export_service.py`).
- **Fichier à montrer** : `backend/app/services/quiz_service.py` (`grade_item` et `submit_attempt`).
- **Ce que tu dis au prof** :
  > *« La correction se fait côté serveur pour éviter la triche, la note met à jour automatiquement les statistiques de progression, et l'étudiant peut exporter son quiz vers Anki ou CSV. »*

---

## Les 4 encadrés du bas de ton schéma (à résumer à la fin)

1. **Architecture globale** :
   - Interface web en **Next.js** (`frontend/`, port `3000`) → Serveur **Python FastAPI** (`backend/`, port `8080`) → Base de données (**SQLite** en local, prête pour **PostgreSQL** via Docker).
   - *(Précision orale si le prof demande pourquoi le schéma dit Streamlit : on a finalement choisi Next.js pour avoir une vraie interface moderne et sécurisée avec cookies.)*
2. **Technologies clés** : Python, PyTorch (Labs 1–3 + QLoRA), FastAPI, Next.js / TypeScript, SQLite / PostgreSQL.
3. **Sécurité & Qualité** :
   - Mots de passe hachés (Argon2), jeton de connexion protégé dans un cookie `httpOnly` (le navigateur ne le lit pas), chaque utilisateur ne voit que ses propres cours, et **405 tests automatisés** (381 backend + 24 ML).
4. **Deux approches de modèle** :
   - **API (Gemini)** : rapide et polyvalent (dépend d'Internet et d'une clé).
   - **Modèle entraîné (Qwen2.5-1.5B QLoRA)** : entraîné sur notre tâche de quiz, connecté en direct via Colab, avec le même contrat de sortie que Gemini.
