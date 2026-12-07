# Tester mon modèle moi-même dans la plateforme QRYA (Windows)

**But** : faire tourner la plateforme de ton collègue sur **ton** ordinateur, choisir « Modèle QRYA » en haut de l'écran, et voir **ton** modèle écrire des QCM sur un de tes cours.

**Durée** : environ 30 minutes la première fois (surtout des installations), 5 minutes les fois suivantes.

## Comment les morceaux s'emboîtent

```
Ton navigateur  ──►  Interface QRYA (Next.js, ton PC, port 3000)
                          │
                          ▼
                     Backend QRYA (FastAPI, ton PC, port 8000) ── moteur « custom » = le plugin
                          │
                          ▼  par Internet (tunnel)
                     Ton guichet (Google Colab, GPU) ── ton modèle Qwen + QLoRA
```

Trois choses tournent en même temps : **ton guichet** (dans Colab), **le backend** (un terminal) et **l'interface** (un autre terminal).

## Ce qu'il te faut

| Quoi | Pourquoi | Où le trouver |
| --- | --- | --- |
| **Python 3.13** | Le backend de QRYA est écrit en Python | [python.org/downloads](https://www.python.org/downloads/) : coche **« Add python.exe to PATH »** pendant l'installation |
| **Node.js 22** | L'interface de QRYA est écrite en JavaScript (Next.js) | [nodejs.org](https://nodejs.org) : version 22 « LTS » |
| **Le code de QRYA** | La plateforme de ton collègue | le zip `QRYA_Study-main.zip`, à décompresser par exemple dans `Documents\QRYA_Study-main` |
| **Le branchement** | La prise qui relie QRYA à ton modèle | `plateforme_QRYA_branchement.zip` |
| **Un compte Google** | Pour allumer ton guichet sur Colab | le même que d'habitude |

Pour vérifier que Python et Node sont bien installés, ouvre **PowerShell** (touche Windows, tape « PowerShell ») et tape :

```powershell
python --version
node --version
```

- **Ce que font les commandes** : elles affichent la version installée.
- **Ce que tu dois voir** : `Python 3.13.…` et `v22.…`. Si tu vois « n'est pas reconnu », l'installation n'a pas été ajoutée au PATH : réinstalle en cochant la case.

## Étape 1 : allumer ton guichet (Colab)

Ouvre `07_allumer_le_guichet.ipynb` dans Colab (GPU T4) et lance les cellules dans l'ordre. À la fin, tu as :
- une **adresse** du type `https://mots-au-hasard.trycloudflare.com` ;
- ton **mot de passe** du guichet (par exemple `quiz-2026-pfe`).

**Garde l'onglet Colab ouvert** pendant tout le test.

## Étape 2 : ajouter le branchement à QRYA

1. Ouvre le dossier `QRYA_Study-main` (celui qui contient `backend`, `frontend`, `ml`, `docs`).
2. Décompresse `plateforme_QRYA_branchement.zip` **dans ce dossier**. Windows te demande peut-être de fusionner les dossiers `ml` et `backend` : réponds **oui**.

**Pourquoi** : la plateforme cherche les modèles dans `ml\checkpoints\` et leur code dans `ml\`. Les fichiers du zip ont déjà ces chemins.

**Vérifier** : tu dois avoir `ml\quiz_qlora\plugin.py` et `ml\checkpoints\quiz-qwen-qlora\manifest.json`.

## Étape 3 : régler le fichier `.env`

Dans PowerShell, va dans le dossier de QRYA (adapte le chemin) :

```powershell
cd $HOME\Documents\QRYA_Study-main
copy .env.example .env
notepad .env
```

- `cd` : « change de dossier », pour que les commandes suivantes s'appliquent à QRYA.
- `copy .env.example .env` : crée ton fichier de réglages à partir du modèle fourni par ton collègue.
- `notepad .env` : l'ouvre dans le Bloc-notes.

Dans le Bloc-notes :

1. **Base de données** : trouve la ligne qui commence par `DATABASE_URL=` et ajoute un `#` devant. Elle devient `# DATABASE_URL=…`.
   **Pourquoi** : sans cette ligne, QRYA range ses données dans un simple fichier (SQLite). Pas besoin d'installer PostgreSQL ni Docker.
2. **Ton modèle** : colle **à la fin** le contenu de `env_a_ajouter.txt`, puis remplace l'adresse et le mot de passe par ceux de l'étape 1 :
   ```
   QRYA_CUSTOM_MODEL_DIR=../ml/checkpoints/quiz-qwen-qlora
   QUIZ_API_URL=https://mots-au-hasard.trycloudflare.com
   QUIZ_API_KEY=quiz-2026-pfe
   ```
3. **(Facultatif) Gemini**, pour comparer dans la même interface : remplis ces lignes déjà présentes dans le fichier. Demande la clé et le modèle à ton collègue :
   ```
   API_ENGINE_PROVIDER=gemini
   API_ENGINE_KEY=la-cle-gemini
   API_ENGINE_MODEL=gemini-3.5-flash-lite
   ```
4. Enregistre (Ctrl + S) et ferme.

## Étape 4 : installer et lancer le backend (terminal 1)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m alembic upgrade head
```

- `python -m venv .venv` : crée un **environnement virtuel**. C'est une boîte à outils Python **réservée à QRYA**, pour ne pas mélanger ses bibliothèques avec celles de ton ordinateur. Une seule fois.
- `pip install -r requirements.txt` : installe dans cette boîte toutes les bibliothèques dont le backend a besoin (FastAPI, SQLAlchemy, httpx…). 2 à 5 minutes, une seule fois.
- `alembic upgrade head` : crée les **tables** de la base de données (utilisateurs, cours, documents, générations…). Une seule fois, ou après une mise à jour du code de ton collègue.

**Vérifier le branchement**, avec le script fourni par la plateforme :

```powershell
$env:QUIZ_API_URL="https://mots-au-hasard.trycloudflare.com"; $env:QUIZ_API_KEY="quiz-2026-pfe"
.venv\Scripts\python ..\ml\scripts\check_plugin.py --model-dir ..\ml\checkpoints\quiz-qwen-qlora
```

- La 1re ligne donne l'adresse et le mot de passe **à ce terminal** (le script ne lit pas le `.env`).
- Le script vérifie le manifeste et le plugin, puis demande à **ton vrai modèle** des QCM et des cartes sur un petit texte de statistiques.
- **Attendu** : des lignes `[OK]`, des exemples de questions écrites par ton modèle, puis `Résultat : CONFORME`.

**Lancer le backend** :

```powershell
.venv\Scripts\python -m uvicorn app.main:app --reload
```

- `uvicorn` allume le serveur du backend sur `http://127.0.0.1:8000`. Il lit le `.env` et branche ton modèle **au démarrage**.
- **Laisse ce terminal ouvert** : s'il est fermé, la plateforme s'arrête.
- **Vérifier** : ouvre `http://127.0.0.1:8000/api/v1/health` dans ton navigateur. Tu dois voir `{"status":"ok"}`.

## Étape 5 : installer et lancer l'interface (terminal 2)

Ouvre un **deuxième** PowerShell :

```powershell
cd $HOME\Documents\QRYA_Study-main\frontend
npm install
copy .env.example .env.local
npm run dev
```

- `npm install` : télécharge les bibliothèques de l'interface (Next.js, React…) dans `node_modules`. 2 à 5 minutes, une seule fois.
- `copy .env.example .env.local` : indique à l'interface où trouver le backend (`http://localhost:8000`). Une seule fois.
- `npm run dev` : allume l'interface sur `http://localhost:3000`. **Laisse ce terminal ouvert aussi.**

## Étape 6 : tester dans le navigateur

1. Ouvre **http://localhost:3000** et **crée un compte** (il reste sur ton ordinateur).
2. **Mes cours** → crée un cours (par exemple « Biologie ») → **ajoute un document** : un PDF avec du texte sélectionnable, ou un `.txt`. Attends qu'il soit « prêt ».
3. En haut à droite, **Générer avec** : clique sur **Modèle QRYA**. C'est ton modèle (« IA en ligne », c'est Gemini).
4. **Réviser → Créer une révision** :
   - Étape 1 : coche ton document → **Continuer** ;
   - Étape 2 : choisis **QCM** ou **Flashcards**. Pas « Fiche de révision complète » : elle demande aussi des résumés et des vrai/faux, que ton modèle ne sait pas faire ;
   - Étape 3 : **5** questions, vérifie que **Modèle QRYA** est coché → **Générer**.
5. Attends **1 à 2 minutes** : la plateforme envoie les passages de ton cours à ton guichet sur Colab. Tu arrives sur le quiz, avec la mention « Modèle QRYA (quiz-qwen-qlora@1.0.0) » et un encadré « Remarques du contrôle qualité ».
6. **Pour comparer** : refais la même chose avec **IA en ligne** (si tu as mis la clé Gemini). Tu as alors les deux quiz du même cours côte à côte dans **Réviser**.

J'ai fait exactement ce parcours (compte, cours, document, Modèle QRYA, 5 QCM) sur une copie de QRYA avec un guichet imité : le quiz s'affiche bien avec le nom de ton modèle.

## Les fois suivantes

Pas d'installation. Juste :
1. Rallumer le guichet (notebook 7) ;
2. mettre **la nouvelle adresse** dans le `.env` (`QUIZ_API_URL=`), parce qu'elle change à chaque fois ;
3. terminal 1 : `cd …\QRYA_Study-main\backend` puis `.venv\Scripts\python -m uvicorn app.main:app --reload` ;
4. terminal 2 : `cd …\QRYA_Study-main\frontend` puis `npm run dev`.

## Si ça ne marche pas

| Ce que tu vois | Pourquoi | Que faire |
| --- | --- | --- |
| « Modèle QRYA » grisé, avec « manifest.json absent » au survol | Chemin du modèle faux dans le `.env` | Vérifie le `../` au début de `QRYA_CUSTOM_MODEL_DIR=../ml/checkpoints/quiz-qwen-qlora` |
| « Chargement du modèle perso impossible » | Guichet éteint, adresse d'hier ou mauvais mot de passe. Le détail est dans le terminal 1 | Vérifie l'onglet Colab, l'adresse et le mot de passe dans le `.env`, puis relance le backend (Ctrl + C, puis la commande uvicorn) |
| « Le modèle perso ne sait pas produire le type … » | Résumé, vrai/faux, question ouverte ou fiche complète | Choisis QCM ou Flashcards |
| « Le service a mis trop de temps à répondre » | Trop de questions d'un coup (l'interface attend 3 minutes au plus) | Demande 5 à 8 questions |
| Moins de questions que demandé | Cours court : ton modèle écrit 2 questions par passage, et la plateforme retire les doublons | Normal. Prends un cours plus long pour en avoir plus |
| « Le serveur QRYA ne répond pas » | Le backend (terminal 1) est arrêté | Relance-le |
| `python` ou `npm` « n'est pas reconnu » | Python ou Node pas installé, ou pas dans le PATH | Réinstalle en cochant « Add to PATH », puis rouvre PowerShell |
