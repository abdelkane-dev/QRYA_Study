"""Vérifie qu'un modèle déposé dans ml/checkpoints/ respecte le contrat de branchement.

Usage (depuis la racine du dépôt) :
    .venv-ml\\Scripts\\python ml\\scripts\\check_plugin.py                       # détection automatique
    .venv-ml\\Scripts\\python ml\\scripts\\check_plugin.py --model-dir ml\\checkpoints\\mon-modele

Étapes : manifest.json valide -> fichiers présents -> entrypoint trouvé -> dépendances installées
-> chargement du plugin -> génération RÉELLE sur un passage d'exemple pour chaque type déclaré,
validée par le contrat du backend (via le vrai adaptateur CustomEngine).
Affiche OK / ERREUR et renvoie le code 0 si tout est conforme, 1 sinon.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ML_DIR = Path(__file__).resolve().parents[1]
REPO = ML_DIR.parent
sys.path.insert(0, str(REPO / "backend"))

from app.ai.custom_engine.adapter import CustomEngine, ManifestError, load_manifest  # noqa: E402
from app.contracts.generation import (  # noqa: E402
    ContextChunk,
    EngineError,
    GenerationRequest,
    GenerationResult,
)

# Passage d'ENTRÉE pour le test (donnée d'exemple, pas une sortie du modèle).
SAMPLE = ("La variance est la moyenne des carrés des écarts à la moyenne. L'écart-type est la racine carrée "
          "de la variance. L'écart-type mesure la dispersion des valeurs autour de la moyenne. Une série "
          "homogène possède un petit écart-type.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model-dir", default=None, help="dossier du modèle (défaut : détection automatique)")
    ap.add_argument("--count", type=int, default=2)
    args = ap.parse_args()

    engine = CustomEngine(model_dir=args.model_dir, ml_dir=ML_DIR)
    errors = 0

    def ok(msg):
        print(f"[OK]     {msg}")

    def ko(msg):
        nonlocal errors
        errors += 1
        print(f"[ERREUR] {msg}")

    # 1. manifest
    try:
        model_dir, manifest = engine._resolve()
        load_manifest(model_dir)
        ok(f"manifest.json valide : {manifest.name}@{manifest.version} (format {manifest.format}) dans {model_dir}")
    except ManifestError as e:
        ko(str(e))
        print("\nRésultat : NON CONFORME (voir ml/PLUGIN_GUIDE.md)")
        return 1

    # 2. disponibilité (entrypoint, dépendances)
    available, reason = engine.is_available()
    if not available:
        ko(reason)
        print("\nRésultat : NON CONFORME")
        return 1
    ok(f"entrypoint « {manifest.entrypoint} » trouvé, dépendances {manifest.requires or '[]'} installées")

    # 3. génération réelle par type déclaré
    chunk = ContextChunk(chunk_id="check-1", document_id="check-doc", page=1, text=SAMPLE)
    for t in manifest.item_types:
        req = GenerationRequest(item_type=t, count=args.count, chunks=[chunk])
        t0 = time.perf_counter()
        try:
            res = engine.generate(req)
        except EngineError as e:
            ko(f"{t.value} : EngineError code={e.code} — {e}")
            continue
        dt = time.perf_counter() - t0
        if not isinstance(res, GenerationResult) or res.engine != "custom" or not res.items:
            ko(f"{t.value} : résultat non conforme")
            continue
        ok(f"{t.value} : {len(res.items)}/{args.count} item(s) valide(s) en {dt:.1f} s — modèle {res.model}")
        print("         exemple :", res.items[0].model_dump(exclude={"source"}))

    print(f"\nRésultat : {'CONFORME' if errors == 0 else f'NON CONFORME ({errors} erreur(s))'}")
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
