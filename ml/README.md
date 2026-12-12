# QRYA-GPT — modèle perso (point de départ pour l'entraînement)

> **Statut honnête (2 déc. 2026) : le modèle n'est PAS entraîné pour la génération pédagogique.**
> L'emplacement d'accueil est prêt : l'adaptateur backend détecte automatiquement un modèle déposé dans
> `ml/checkpoints/<nom>/manifest.json` (voir **[PLUGIN_GUIDE.md](PLUGIN_GUIDE.md)**). Tant qu'aucun modèle
> n'est déposé, le moteur `custom` est « indisponible » avec une raison claire et ne produit **rien**.
> L'entraînement et l'intégration réelle sont confiés au coéquipier ; le code ci-dessous est son point de départ.

## Ce qui existe vraiment

| Élément | État |
|---|---|
| Tokenizer BPE niveau octet (`qrya_gpt/tokenizer.py`), jetons spéciaux de format, JSON | fait + testé |
| GPT décodeur (`model.py`) : plongements jeton + position, blocs pré-LayerNorm, attention causale multi-têtes, résiduel, MLP GELU, dropout, weight tying ; presets `tiny` (~0,97 M param. avec vocab 1024) / `small` (~2,9 M) | fait + testé |
| Données (`dataset.py`, `scripts/build_dataset.py`) : corpus + paires synthétiques, split train/val par section, graine | fait + exécuté |
| Entraînement (`train.py`) : AdamW, warmup + cosinus, clipping, perte masquée, validation, checkpoints (config + tokenizer + métriques + date), reprise `--resume`, journal CSV, écriture de `manifest.json` | fait ; testé sur mini-lots ; étape `pretrain` exécutée une fois (essai) ; étape `instruct` **jamais menée à terme** |
| Génération (`generate.py`) : température, top-k, top-p, décodage libre et décodage contraint par grammaire | fait ; testé sur un modèle non entraîné (mécanique seulement) |
| Évaluation (`evaluate.py`) : perplexité, % sorties valides (vrai contrat backend), F1, taux de copie, temps, taille → `ml/reports/*.json|md` | écrit, **non exécuté sur un modèle instruct** (aucun n'existe) |
| Plugin de référence (`qrya_gpt/plugin.py`) et vérificateur (`scripts/check_plugin.py`) | faits ; vérificateur exécuté : signale « aucun modèle déposé » |
| Adaptateur backend (`backend/app/ai/custom_engine/adapter.py`) | fait + testé (16 tests, avec et sans torch) |

### Essai de pré-entraînement (seul calcul réel effectué, interrompu ensuite par changement de mission)
- Preset `tiny`, **967 936 paramètres**, vocab 1024, contexte 352, fenêtres de 128 jetons, lots de 16, CPU 4 cœurs **saturé par d'autres processus** (~2 s/pas).
- 400 pas (~16 min) sur le corpus seulement : perte val **4,364** au mieux (perplexité ≈ **78,6**) au pas 300 ; perte train (EMA) 2,73 au pas 400 → le modèle sur-apprend vite (corpus minuscule).
- Fichiers : `checkpoints/qrya-gpt-pretrain/` (pas de `manifest.json` : **ignoré par l'application**, il ne sait pas produire de quiz). Le dossier `checkpoints/qrya-gpt-instruct/` est vide (run instruct arrêté avant le premier pas évalué).

## Provenance des données (aucune donnée « réelle » prétendue)
- `data/corpus/*.txt` : **70 sections de vulgarisation en français rédigées localement pour ce projet** (par l'assistant de code, à la demande de l'utilisateur) — data science, informatique, sciences, société, histoire du Mali. Aucun texte téléchargé. Taille : ~31 500 caractères, ~5 000 mots. Contenu général non relu par un expert : peut contenir des imprécisions.
- `data/processed/instruct_*.jsonl` : **paires SYNTHÉTIQUES produites par règles** (gabarits) à partir des phrases définitoires du corpus (« X est Y », « X mesure Y »…) : QCM (distracteurs = autres définitions), vrai/faux (prédicat échangé), question ouverte, flashcard, résumé extractif. 2 852 exemples train / 254 val (graine 42, split par section : 60 sections train / 10 val). Détails et empreintes des fichiers : `data/processed/stats.json`.

## Installation (Windows, CPU)
```powershell
python -m venv .venv-ml                      # à la racine du dépôt (ignoré par git : .venv-ml/.gitignore)
.venv-ml\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv-ml\Scripts\python -m pip install -r ml\requirements.txt
```
Versions testées : torch 2.15.0+cpu, pydantic 2.14.4, pytest 9.2.0, numpy 2.5.5, psutil 7.2.2, Python 3.13.7.

## Entraîner (pas à pas, depuis la racine)
```powershell
$env:PYTHONPATH="ml"
# 1. données + tokenizer (≈10 s)
.venv-ml\Scripts\python ml\scripts\build_dataset.py --seed 42 --vocab-size 1024
# 2. pré-entraînement sur le corpus
.venv-ml\Scripts\python -m qrya_gpt.train --stage pretrain --preset tiny --context-length 352 --block-size 128 --max-steps 400 --warmup 40 --run-name qrya-gpt-pretrain
# 3. adaptation pédagogique (perte masquée sur la cible) ; écrit manifest.json à la fin
.venv-ml\Scripts\python -m qrya_gpt.train --stage instruct --init-from ml/checkpoints/qrya-gpt-pretrain/ckpt_best.pt --max-steps 1000 --warmup 50 --eval-every 100 --max-minutes 45 --run-name qrya-gpt-instruct
#    (reprise après interruption : même commande + --resume)
# 4. évaluation -> ml/reports/eval_qrya-gpt-instruct.{json,md}
.venv-ml\Scripts\python -m qrya_gpt.evaluate --checkpoint ml/checkpoints/qrya-gpt-instruct/ckpt_best.pt --per-task 20
# 5. vérification du branchement
.venv-ml\Scripts\python ml\scripts\check_plugin.py
```
Repères mesurés sur cette machine (i5-1135G7, chargée) : ~1,3–2,5 s par pas pour `tiny`, lots de 16. `instruct` : 2 852 exemples, ~246 000 jetons cibles par époque.

## Tests
```powershell
.venv-ml\Scripts\python -m pytest ml\tests -q                       # 24 tests (exécutés : 24 passent)
cd backend; ..\.venv-ml\Scripts\python -m pytest tests\custom_engine -q   # 16 tests (exécutés : 16 passent, aussi dans backend\.venv sans torch)
```
Couvrent : aller-retour du tokenizer (accents, emoji), jetons spéciaux non interprétés dans un texte non fiable, forme des tenseurs, masque causal (pas de fuite du futur), équivalence attention explicite/fusionnée, weight tying, masque de perte, surapprentissage d'un mini-lot (la perte baisse), planning du taux d'apprentissage, sauvegarde/rechargement de checkpoint, grammaire des sorties, adaptateur (sans modèle = indisponible, manifest invalide = erreur claire, plugin valide/invalide).

## Distinction honnête
1. **Architecture GPT construite** : oui, complète et testée (tokenizer BPE, attention causale, blocs Transformer pré-LN).
2. **Entraînement effectif** : seulement un essai de pré-entraînement de 400 pas (chiffres ci-dessus). Aucun modèle capable de générer des quiz n'a été entraîné.
3. **Adaptation à la génération pédagogique** : données, perte masquée, décodage structuré et évaluation sont prêts, **mais non exécutés à terme**.

## Limites attendues (même après entraînement)
Un modèle de ~1 M de paramètres appris sur ~5 000 mots et des gabarits ne « comprend » pas un cours : au mieux il recopie des phrases du passage dans le bon format. Il produira des distracteurs peu pertinents et des erreurs, et n'est **pas comparable** à un modèle commercial. Le décodage contraint garantit l'ordre des balises, pas la justesse du contenu. La difficulté demandée n'est pas modélisée. Pistes : corpus libre de droits plus grand (documenter la provenance), preset `small`, plus de pas, KV-cache pour accélérer la génération.
