# Modèle perso (`custom`) : modèle entraîné QLoRA et modèle GPT PyTorch

La plateforme QRYA Study Studio expose deux moteurs dans `GET /api/v1/engines` :
- **`api`** (« IA en ligne ») : Gemini, Anthropic ou fournisseur compatible OpenAI ;
- **`custom`** (« Modèle QRYA ») : chargé dynamiquement par `backend/app/ai/custom_engine/adapter.py` via un `manifest.json` dans `ml/checkpoints/<nom>/`.

Ce dossier `ml/` contient deux volets complémentaires :
1. **`ml/quiz_qlora/plugin.py` + `ml/checkpoints/quiz-qwen-qlora/`** (**modèle entraîné du coéquipier**, actif) : connecte QRYA à `Lamana121/quiz-qwen2.5-1.5b-fr` (Qwen2.5-1.5B + fine-tuning QLoRA) hébergé sur GPU Google Colab derrière un tunnel Cloudflare.
2. **`ml/qrya_gpt/`** (**modèle GPT PyTorch from-scratch**) : `tokenizer.py` (BPE niveau octet), `model.py` (embeddings, attention causale multi-têtes, blocs Transformer pré-LN), `train.py` et `generate.py` (décodage contraint). Essai de pré-entraînement dans `ml/checkpoints/qrya-gpt-pretrain/`.

---

## 1. Utiliser le modèle QLoRA entraîné (`quiz-qwen-qlora`)

### Architecture de connexion

```text
Interface QRYA ── sélecteur : [ IA en ligne (Gemini) ]  [ Modèle QRYA (custom) ]
                                        │                         │
                                        ▼                         ▼
                                 Google Gemini         ml/quiz_qlora/plugin.py
                                                                  │ (HTTPS + X-API-Key)
                                                                  ▼
                                                       Guichet FastAPI (Colab GPU T4)
                                                       Qwen2.5-1.5B + QLoRA
```

### Étape 1 — Allumer le guichet sur Colab
1. Ouvrir `allumer_le_guichet.ipynb` dans Google Colab (**Exécution → Modifier le type d'exécution → GPU T4**).
2. Exécuter les cellules 1 à 7 :
   - la cellule 1 installe les paquets et redémarre volontairement la session ;
   - la cellule 4 télécharge `Lamana121/quiz-qwen2.5-1.5b-fr` (~3 Go) et lance le serveur FastAPI local ;
   - les cellules 5 et 7 affichent l'adresse publique `https://....trycloudflare.com` et la clé `quiz-2026-pfe`.
3. Garder l'onglet Colab ouvert pendant toute la démonstration.

### Étape 2 — Configurer `.env` à la racine
```env
QRYA_CUSTOM_MODEL_DIR=../ml/checkpoints/quiz-qwen-qlora
QUIZ_API_URL=https://ton-adresse.trycloudflare.com
QUIZ_API_KEY=quiz-2026-pfe
# QUIZ_API_DELAI=120
```
- `QRYA_CUSTOM_MODEL_DIR` est lu depuis `backend/` (d'où `../`).
- `QUIZ_API_URL` change à chaque redémarrage de Colab ; redémarrer `uvicorn` après chaque modification.

### Étape 3 — Vérifier le branchement et tester
```bash
# Depuis la racine (Git Bash)
QUIZ_API_URL="https://ton-adresse.trycloudflare.com" QUIZ_API_KEY="quiz-2026-pfe" \
  ./backend/.venv/Scripts/python.exe ml/scripts/check_plugin.py --model-dir ml/checkpoints/quiz-qwen-qlora

# Tests unitaires (sans réseau, guichet simulé)
cd backend && ./.venv/Scripts/python.exe -m pytest tests/custom_engine -q
```

### Capacités et limites de `quiz-qwen-qlora`
- **Types gérés** : `mcq` (QCM à 4 options, 1 bonne réponse) et `flashcard` (recto/verso).
- **Types non gérés** : `true_false`, `open`, `summary` (refus propre par l'interface).
- **Volume conseillé** : **5 à 8 éléments max** par génération (~10–15 s/élément ; le proxy frontend coupe à 180 s).
- **Explications** : si le modèle n'en renvoie pas, le plugin complète avec un texte factuel minimal exigé par le contrat, sans jamais inventer de question ni de réponse.

---

## 2. Le modèle PyTorch from-scratch (`ml/qrya_gpt/`)

Détails d'entraînement et de benchmark dans [ml/README.md](../ml/README.md) et contrat de plugin dans [ml/PLUGIN_GUIDE.md](../ml/PLUGIN_GUIDE.md).

```bash
# Tests unitaires ML (tokenizer, modèle, génération contrainte, entraînement)
./.venv-ml/Scripts/python.exe -m pytest ml/tests -q
```

---

## 3. Alterner entre les deux moteurs dans l'interface

1. Le sélecteur en haut à droite interroge `GET /api/v1/engines` toutes les 60 s et mémorise le choix dans `localStorage`.
2. Chaque moteur indisponible reste visible mais grisé avec la raison exacte au survol.
3. `POST /api/v1/generations` reçoit `engine: "api"` ou `"custom"`, applique la même validation (`backend/app/ai/validation.py`) et enregistre les résultats dans la même base : on peut ainsi générer deux quiz sur le même cours (un avec Gemini, un avec QLoRA) et les comparer dans l'historique.
