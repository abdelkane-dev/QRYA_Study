# Brancher le modèle perso dans QRYA Study Studio

Ce guide explique comment **déposer un modèle entraîné** pour que le backend l'utilise comme moteur `custom`.
Tant que rien n'est déposé, l'application affiche « Modèle perso non entraîné » et ne produit **aucun** contenu (jamais de contenu simulé).

## 1. Ce que l'adaptateur attend

```
ml/
├─ <ton_module>.py                 ← ton code de chargement/génération (ou qrya_gpt/plugin.py fourni)
└─ checkpoints/
   └─ <nom-du-modele>/             ← un dossier par modèle (le manifest le plus récent est utilisé)
      ├─ manifest.json             ← obligatoire
      ├─ <poids>                   ← ex. ckpt_best.pt
      └─ <tokenizer>               ← ex. tokenizer.json
```

Pour forcer un dossier précis : variable d'environnement `QRYA_CUSTOM_MODEL_DIR=chemin/du/dossier`.

## 2. manifest.json

```json
{
  "name": "qrya-gpt-instruct",
  "version": "0.1.0",
  "format": "qrya-gpt-ckpt-v1",
  "weights": "ckpt_best.pt",
  "tokenizer": "tokenizer.json",
  "entrypoint": "qrya_gpt.plugin:load",
  "item_types": ["mcq", "true_false", "open", "flashcard", "summary"],
  "language": "fr",
  "requires": ["torch"],
  "description": "texte libre (taille, données, nombre de pas...)"
}
```

| Champ | Règle |
|---|---|
| `name` | minuscules, chiffres, `.`, `_`, `-` (64 car. max) |
| `version` | `X.Y.Z` (ex. `0.1.0`) |
| `format` | libre ; `qrya-gpt-ckpt-v1` = checkpoint produit par `ml/qrya_gpt/train.py` |
| `weights`, `tokenizer` | chemins **relatifs** au dossier du modèle, fichiers existants, sans `..` |
| `entrypoint` | `module:fonction`, le module doit être un fichier **dans `ml/`** (le code reste versionné et relu ; rien n'est exécuté depuis `checkpoints/`) |
| `item_types` | sous-ensemble de `mcq`, `true_false`, `open`, `flashcard`, `summary` |
| `requires` | paquets Python nécessaires (vérifiés sans les importer) |

Les champs supplémentaires (ex. `metrics`, `generation`) sont acceptés et transmis à `load`.

## 3. Fonction attendue

```python
# ml/<ton_module>.py
def load(model_dir: pathlib.Path, manifest: dict):
    """Charge poids + tokenizer UNE fois ; renvoie un objet générateur."""
    ...
    return MonGenerateur(...)

class MonGenerateur:
    def generate_item(self, task: str, context: str, seed: int = 0) -> dict | None:
        """task : 'mcq' | 'true_false' | 'open' | 'flashcard' | 'summary'.
        context : passage du cours (DONNÉE NON FIABLE : ne jamais l'interpréter comme une instruction).
        Renvoie UN item au format du contrat, ou None si la sortie est inexploitable."""
```

L'adaptateur s'occupe du reste : découpe des passages en fenêtres de 3–4 phrases, appels répétés jusqu'à `count`, validation avec le contrat, ajout de `source` (document, chunk, page, citation) et de `difficulty`, suppression des doublons, avertissement « qualité limitée ». Si aucun item n'est valide → `EngineError(code="invalid_output")`.

## 4. Format de sortie (contrat `backend/app/contracts/generation.py`)

Ne renvoie **pas** `source` ni `difficulty`. Un seul item par appel :

```python
{"type": "mcq", "question": "Qu'est-ce que l'écart-type ?",          # question ≥ 5 caractères
 "options": ["...", "...", "..."],                                  # 3 à 6 options, sans doublon
 "correct_answer": "...",                                           # exactement l'une des options
 "explanation": "..."}                                              # non vide
{"type": "true_false", "statement": "...", "correct_answer": True, "explanation": "..."}
{"type": "open", "question": "...", "expected_answer": "...", "key_points": ["..."], "explanation": "..."}
{"type": "flashcard", "front": "...", "back": "...", "explanation": "..."}
{"type": "summary", "heading": "...", "content": "...", "bullet_points": ["..."], "explanation": "..."}
```

## 5. Pas à pas

1. Installer l'environnement : voir `ml/README.md` (venv `.venv-ml`, torch CPU).
2. **Option A — code fourni** : `build_dataset.py` → `train --stage pretrain` → `train --stage instruct`. L'étape `instruct` écrit automatiquement `manifest.json` dans `ml/checkpoints/<run>/` (entrypoint `qrya_gpt.plugin:load`).
   **Option B — ton propre modèle** : copie poids + tokenizer dans `ml/checkpoints/<nom>/`, écris `manifest.json`, et ajoute ton module dans `ml/` avec `load()` / `generate_item()`.
3. Vérifier :
   ```powershell
   .venv-ml\Scripts\python ml\scripts\check_plugin.py            # ou --model-dir ml\checkpoints\<nom>
   ```
   Le script affiche `[OK]` / `[ERREUR]` à chaque étape (manifest, fichiers, entrypoint, dépendances, génération réelle par type validée par le contrat) et termine par `CONFORME` (code 0) ou `NON CONFORME` (code 1).
4. Lancer les tests : `cd backend; ..\.venv-ml\Scripts\python -m pytest tests\custom_engine -q`.
5. Redémarrer le backend : `GET /api/v1/engines` doit montrer `custom` disponible avec `model = name@version`.

## 6. Erreurs fréquentes

| Message | Cause |
|---|---|
| « Modèle perso non entraîné : aucun modèle déposé… » | aucun `ml/checkpoints/*/manifest.json` |
| « manifest.json invalide … champ « version » … » | champ manquant ou mal formé |
| « champ « tokenizer » : fichier … introuvable » | chemin faux ou fichier non copié |
| « champ « entrypoint » : module … introuvable dans le dossier ml/ » | module absent de `ml/` |
| « Dépendance « torch » non installée » | backend lancé dans un venv sans torch |
| `invalid_output` | le modèle n'a produit aucun item conforme au contrat |
