# Modèle perso (QRYA-GPT) : entraîner et brancher

> **Statut : le modèle n'est pas entraîné pour la génération pédagogique.** Tant qu'aucun modèle n'est déposé, le moteur `custom` est indisponible et ne produit rien. Voir [LIMITES.md](LIMITES.md).

Ce document explique le circuit : entraînement, dépôt, branchement, puis changement de moteur dans l'interface. Le détail technique est dans [ml/README.md](../ml/README.md) (entraînement) et [ml/PLUGIN_GUIDE.md](../ml/PLUGIN_GUIDE.md) (branchement).

## 1. Qui fait quoi

- **Le coéquipier** entraîne le modèle (étapes dans `ml/`) et produit un dossier de checkpoint.
- **Le backend** détecte ce dossier automatiquement et l'utilise comme moteur `custom`.
- **Aucun code d'entraînement ne se trouve dans `backend/`.**

## 2. Entraîner (résumé)

Environnement CPU, depuis la racine du dépôt (détail dans [ml/README.md](../ml/README.md)) :

```powershell
python -m venv .venv-ml
.venv-ml\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv-ml\Scripts\python -m pip install -r ml\requirements.txt
```

Étapes principales :

1. `ml\scripts\build_dataset.py` : données et tokenizer.
2. `qrya_gpt.train --stage pretrain` : pré-entraînement sur le corpus.
3. `qrya_gpt.train --stage instruct` : adaptation pédagogique. **Cette étape écrit `manifest.json` à la fin.**
4. `qrya_gpt.evaluate` : évaluation, rapports dans `ml/reports/`.

## 3. Dépôt du modèle

Le backend cherche `ml/checkpoints/<nom>/manifest.json`. Pour forcer un dossier précis, définir `QRYA_CUSTOM_MODEL_DIR`.

Autres variables reconnues par le code :

| Variable | Rôle |
|---|---|
| `QRYA_ML_DIR` | Dossier `ml/` (défaut : `<dépôt>/ml`) |
| `QRYA_CUSTOM_MODEL_DIR` | Dossier du modèle à utiliser |

> `.env.example` contient une ligne `QRYA_CUSTOM_CHECKPOINT` : **aucun code ne la lit**. Utilisez `QRYA_CUSTOM_MODEL_DIR`.

## 4. Vérifier le branchement

```powershell
.venv-ml\Scripts\python ml\scripts\check_plugin.py
```

Le script affiche `[OK]` ou `[ERREUR]` pour chaque étape (manifest, fichiers, point d'entrée, dépendances, génération réelle validée par le contrat). Il termine par `CONFORME` (code 0) ou `NON CONFORME` (code 1).

Aujourd'hui, il affiche « NON CONFORME — aucun modèle déposé », ce qui est le résultat attendu.

## 5. Brancher dans le backend

1. Redémarrer le backend.
2. Vérifier : `GET /api/v1/engines` doit montrer `custom` disponible, avec `model = nom@version`.
3. Dans l'interface, le moteur `custom` devient sélectionnable dans la barre du haut. Aucun changement de code n'est nécessaire.

Les tests de l'adaptateur se lancent avec :

```powershell
cd backend
..\.venv-ml\Scripts\python -m pytest tests\custom_engine -q
```

Le contrat du manifest et du format de sortie est décrit dans [PLUGIN_GUIDE.md](../ml/PLUGIN_GUIDE.md).

## 6. Changer de moteur en un clic

C'est le même mécanisme pour les deux moteurs :

1. **Barre du haut** : le sélecteur de moteur est toujours visible.
2. **Données** : il lit `GET /api/v1/engines` toutes les 60 secondes.
3. **Moteur indisponible** : il reste visible, grisé, avec sa raison au survol. Il ne peut pas être choisi.
4. **Choix mémorisé** : le choix est gardé dans le `localStorage` du navigateur.
5. **Assistant** : ce choix est le moteur par défaut de l'assistant de génération. On peut le changer pour une génération précise.
6. **Côté serveur** : `POST /api/v1/generations` reçoit `engine: "api"` ou `"custom"`. Si le moteur est indisponible, la réponse est `409 engine_unavailable` avec le motif.

Le moteur `custom` n'apparaîtra donc comme utilisable qu'une fois un modèle valide déposé.
