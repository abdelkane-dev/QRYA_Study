# Brancher le modèle QLoRA dans QRYA Study Studio

**Bonne nouvelle** : la plateforme a déjà une place prévue pour un « modèle perso ». Dans le code, c'est le **moteur `custom`**, à côté du moteur `api` (Gemini). Le sélecteur en haut de l'interface permet déjà de passer de l'un à l'autre. Il manquait seulement le modèle. Ce dossier le branche, **sans modifier une seule ligne du code existant** : on ajoute seulement des fichiers.

## L'idée en une image

```
Interface QRYA ── sélecteur : [ Gemini ]  [ Modèle perso ]
                                 │              │
                     moteur « api »       moteur « custom »
                                 │              │
                          Google Gemini    ml/quiz_qlora/plugin.py ──Internet──► le guichet (Colab, GPU)
                                                                                 Qwen2.5-1.5B + QLoRA
```

Le moteur `custom` de QRYA sait déjà charger un « plugin » (voir `ml/PLUGIN_GUIDE.md`). Notre plugin ne contient pas le modèle : il **envoie le passage du cours au guichet**, récupère les questions et les met **au format de la plateforme** (le contrat `backend/app/contracts/generation.py`). Pour QRYA, c'est un moteur comme un autre.

**Pourquoi un guichet** : le modèle pèse environ 3 Go et a besoin d'un GPU pour répondre en quelques secondes. Il tourne donc sur le GPU gratuit de Google Colab (notebook 7), et non sur l'ordinateur qui fait tourner le backend.

## Ce que contient ce dossier

À copier **à la racine du dépôt QRYA** (les chemins sont les mêmes) :

| Fichier | Rôle |
| --- | --- |
| `ml/quiz_qlora/plugin.py` | Le plugin : `load()` vérifie que le guichet répond ; `generate_item()` demande les questions et les convertit au format QRYA |
| `ml/quiz_qlora/__init__.py` | Fait du dossier un module Python |
| `ml/checkpoints/quiz-qwen-qlora/manifest.json` | La carte d'identité du modèle, lue par la plateforme (nom, version, types produits, point d'entrée) |
| `ml/checkpoints/quiz-qwen-qlora/guichet.json` | Dit où se trouve le modèle (les poids sont sur Hugging Face et tournent sur le guichet). Le manifeste exige un fichier « poids » et un fichier « tokenizer » : les deux pointent vers lui |
| `backend/tests/custom_engine/test_quiz_qlora_plugin.py` | 9 tests du plugin, sans réseau |
| `env_a_ajouter.txt` | Les lignes à ajouter au fichier `.env` |

Dans `guichet.json`, remplacer `PSEUDO_HF` par le pseudo Hugging Face de l'autrice du modèle (simple information, rien ne la lit).

## Pas à pas (PowerShell, à la racine du dépôt)

### 1. Copier les fichiers

Décompresser `plateforme_QRYA_branchement.zip` à la racine du dépôt.
**Pourquoi** : la plateforme cherche les modèles dans `ml/checkpoints/` et leur code dans `ml/`.

### 2. Régler le `.env`

Ajouter à la fin du fichier `.env` (à la racine) les lignes de `env_a_ajouter.txt` :

```
QRYA_CUSTOM_MODEL_DIR=../ml/checkpoints/quiz-qwen-qlora
QUIZ_API_URL=https://mots-au-hasard.trycloudflare.com
QUIZ_API_KEY=le-mot-de-passe-du-guichet
```

- `QRYA_CUSTOM_MODEL_DIR` : dit à la plateforme **quel** modèle utiliser. Sans cette ligne, elle prend le dossier le plus récent de `ml/checkpoints/`, ce qui pourrait changer le jour où un autre modèle est déposé. **Attention au `../`** : le chemin est lu depuis le dossier `backend/`, là où on lance le backend. Sans lui, la plateforme répond « manifest.json absent dans quiz-qwen-qlora/ ».
- `QUIZ_API_URL` : l'adresse du guichet. **Elle change à chaque fois que le guichet est rallumé** : l'autrice l'envoie, et on la remplace ici.
- `QUIZ_API_KEY` : le mot de passe du guichet (le `.env` n'est jamais envoyé sur Git, il est dans `.gitignore`).

### 3. Vérifier le branchement

```powershell
backend\.venv\Scripts\python ml\scripts\check_plugin.py --model-dir ml\checkpoints\quiz-qwen-qlora
```

- **Ce que fait la commande** : c'est le script de vérification **déjà fourni par la plateforme**. Il lit le manifeste, trouve le plugin, puis fait une **vraie génération** de QCM et de cartes sur un passage d'exemple, validée par le contrat.
- **Pourquoi `backend\.venv`** : notre plugin n'a besoin que de `httpx` et `pydantic`, déjà installés pour le backend. Pas besoin de `torch`.
- **Le script ne lit pas le `.env`**. Dans le même terminal, donner d'abord l'adresse et le mot de passe :
  ```powershell
  $env:QUIZ_API_URL="https://mots-au-hasard.trycloudflare.com"; $env:QUIZ_API_KEY="le-mot-de-passe"
  ```
- **Résultat attendu** : `[OK]` sur chaque ligne puis `Résultat : CONFORME`. Le message « QRYA_CUSTOM_PLUGIN_SHA256 non défini » est un simple avertissement en développement (voir l'étape 6).

### 4. Lancer les tests

```powershell
cd backend
.venv\Scripts\python -m pytest tests\custom_engine -q
```

- **Ce que fait la commande** : lance les tests du moteur custom, ceux qui existaient et les 9 nouveaux. Le guichet y est imité, donc pas besoin qu'il soit allumé.
- **Résultat attendu** : `34 passed`. La suite complète du backend (`pytest`) donne `381 passed`.

### 5. Redémarrer le backend et choisir le moteur

```powershell
cd backend
.venv\Scripts\uvicorn app.main:app --reload
```

- **Pourquoi redémarrer** : le backend lit le `.env` et charge le plugin **au démarrage**. Il faut donc redémarrer **chaque fois que l'adresse du guichet change**.
- **Vérifier** : `http://127.0.0.1:8000/api/v1/engines` doit montrer `custom` disponible, avec `model = quiz-qwen-qlora@1.0.0`.
- **Dans l'interface** : le moteur custom devient sélectionnable dans la barre du haut. On peut alors générer le même cours avec Gemini puis avec le modèle perso, et comparer.

### 6. (Production seulement) La liste blanche d'intégrité

En production (`APP_ENV=production`), la plateforme refuse un plugin dont elle ne connaît pas l'empreinte. Calculer les empreintes :

```powershell
cd backend
.venv\Scripts\python -m app.ai.custom_engine.adapter hashes ..\ml\checkpoints\quiz-qwen-qlora
```

puis copier la ligne `QRYA_CUSTOM_PLUGIN_SHA256=…` affichée dans le `.env`. Inutile pour la démo en développement.

## Ce que le modèle sait faire

| Type QRYA | Géré | Remarque |
| --- | --- | --- |
| `mcq` (QCM) | Oui | Toujours 4 options et une seule bonne réponse |
| `flashcard` (cartes) | Oui | Recto, verso |
| `true_false`, `open`, `summary` | Non | La plateforme affiche clairement « Le modèle perso ne sait pas produire le type … » |

- **Langue** : français.
- **Nombre** : demander **8 éléments au plus** par génération avec le modèle perso. Chaque élément demande environ 10 à 15 secondes au guichet, et l'interface abandonne au bout de 180 secondes (`TIMEOUT_MS` dans `frontend/src/app/api/proxy/[...path]/route.ts`).
- **Explications** : quand le modèle n'en écrit pas, le plugin met « La bonne réponse est « … » » (QCM) ou « Carte écrite par le modèle à partir du passage du cours. » (cartes), parce que le contrat exige une explication non vide. Le plugin n'invente jamais de question ni de réponse.
- La plateforme ajoute d'elle-même l'avertissement « qualité limitée » sur les résultats du modèle perso.

## Problèmes fréquents

| Ce qu'on voit | Cause probable | Solution |
| --- | --- | --- |
| « Chargement du modèle perso impossible (RuntimeError) » | Guichet éteint, adresse d'hier, ou mauvais mot de passe. Le détail est dans le terminal du backend | Rallumer le guichet (notebook 7), mettre la nouvelle adresse dans le `.env`, redémarrer le backend |
| « Le modèle perso n'a produit aucun élément valide » | Le guichet s'est éteint pendant la journée (Colab coupé) | Même solution |
| « Le service a mis trop de temps à répondre » | Trop d'éléments demandés d'un coup | Demander 8 éléments au plus |
| « ne sait pas produire le type » | Vrai/faux, question ouverte ou résumé demandé | Choisir QCM ou cartes |
| `custom` indisponible dans `/engines` | `.env` sans `QRYA_CUSTOM_MODEL_DIR`, ou fichiers mal copiés | Refaire les étapes 1 et 2, puis l'étape 3 |

## Ce qui a été vérifié

Sur une copie du dépôt QRYA avec ces fichiers ajoutés :
- `ml/scripts/check_plugin.py` affiche **CONFORME**, contre un vrai guichet dont le modèle était imité ;
- `pytest tests/custom_engine` : **34 réussis** ;
- `pytest` (tout le backend) : **381 réussis**.

Pas vérifié ici : le vrai modèle Qwen derrière un vrai tunnel, et l'interface Next.js dans un navigateur.
