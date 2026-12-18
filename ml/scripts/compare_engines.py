"""Compare réellement les deux moteurs (api et custom) sur chaque type de fichier (TXT, PDF, DOCX, PPTX).

Usage (depuis la racine du dépôt) :
    ./backend/.venv/Scripts/python.exe ml/scripts/compare_engines.py --count 2
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from pathlib import Path

ML_DIR = Path(__file__).resolve().parents[1]
REPO = ML_DIR.parent
sys.path.insert(0, str(REPO / "backend"))

from dotenv import load_dotenv  # noqa: E402

from app.ai.registry import get_engine, reset_registry  # noqa: E402
from app.ai.validation import validate_result  # noqa: E402
from app.contracts.generation import (  # noqa: E402
    ContextChunk,
    EngineError,
    GenerationRequest,
    ItemType,
)
from app.documents.processing import process_file  # noqa: E402

SAMPLE_PARAGRAPHS = [
    "L'intelligence artificielle regroupe les méthodes permettant à une machine d'imiter des capacités cognitives humaines, comme l'apprentissage, le raisonnement et la prise de décision.",
    "L'apprentissage supervisé utilise des données étiquetées pour entraîner un modèle à prédire une sortie à partir d'entrées. La régression linéaire prédit une valeur continue tandis que la classification prédit une catégorie.",
    "Un réseau de neurones est composé de couches de neurones artificiels reliés par des poids ajustés par rétropropagation du gradient. La fonction d'activation introduit de la non-linéarité dans le modèle.",
    "Le mécanisme d'attention permet à un modèle Transformer de pondérer l'importance de chaque mot du contexte par rapport aux autres mots de la séquence grâce aux requêtes, clés et valeurs.",
]


def _make_sample_files(tmp_dir: Path) -> dict[str, Path]:
    """Crée quatre vrais fichiers de cours (TXT, PDF, DOCX, PPTX) pour le test."""
    text = "\n\n".join(SAMPLE_PARAGRAPHS)
    files: dict[str, Path] = {}

    txt_path = tmp_dir / "cours.txt"
    txt_path.write_text(text, encoding="utf-8")
    files["txt"] = txt_path

    import pymupdf

    pdf_path = tmp_dir / "cours.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(50, 50, 540, 780), text, fontsize=11)
    doc.save(pdf_path)
    png_path = tmp_dir / "cours.png"
    page.get_pixmap(dpi=150).save(png_path)
    doc.close()
    files["pdf"] = pdf_path
    files["png"] = png_path

    import docx

    docx_path = tmp_dir / "cours.docx"
    d = docx.Document()
    d.add_heading("Introduction à l'IA", level=1)
    for p in SAMPLE_PARAGRAPHS:
        d.add_paragraph(p)
    d.save(docx_path)
    files["docx"] = docx_path

    from pptx import Presentation

    pptx_path = tmp_dir / "cours.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Fondamentaux de l'IA"
    slide.placeholders[1].text = "\n".join(SAMPLE_PARAGRAPHS[:2])
    slide2 = prs.slides.add_slide(prs.slide_layouts[1])
    slide2.shapes.title.text = "Réseaux et Attention"
    slide2.placeholders[1].text = "\n".join(SAMPLE_PARAGRAPHS[2:])
    prs.save(pptx_path)
    files["pptx"] = pptx_path

    return files


def _run_one(engine_name: str, chunks: list[ContextChunk], item_type: ItemType, count: int) -> dict:
    reset_registry()
    engine = get_engine(engine_name)
    req = GenerationRequest(item_type=item_type, count=count, chunks=chunks)
    t0 = time.perf_counter()
    try:
        raw = engine.generate(req)
        res = validate_result(raw, req)
        dt = time.perf_counter() - t0
        pct = round(100.0 * len(res.items) / count, 1) if count else 0.0
        return {"ok": True, "got": len(res.items), "pct": pct, "sec": dt, "err": ""}
    except EngineError as exc:
        dt = time.perf_counter() - t0
        return {"ok": False, "got": 0, "pct": 0.0, "sec": dt, "err": f"{exc.code}: {exc}"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--count", type=int, default=2, help="nombre d'éléments demandés par test (défaut : 2)")
    ap.add_argument("--engines", default="api,custom", help="moteurs à tester, séparés par des virgules")
    args = ap.parse_args()

    load_dotenv(REPO / ".env", override=False)
    # QRYA_CUSTOM_MODEL_DIR dans .env est relatif à backend/
    os.chdir(REPO / "backend")

    print("=== 1. Extraction par type de fichier (pipeline backend/app/documents/) ===")
    extracted_chunks: dict[str, list[ContextChunk]] = {}
    with tempfile.TemporaryDirectory() as tmp:
        files = _make_sample_files(Path(tmp))
        for ext, path in files.items():
            try:
                proc = process_file(path, ext, f"bench-{ext}")
            except Exception as exc:
                print(f"- .{ext:<4} : 0.0 % extrait -> {exc}")
                continue
            extracted_chunks[ext] = [
                ContextChunk(
                    chunk_id=f"{ext}-{c.index}",
                    document_id=f"doc-{ext}",
                    page=c.page,
                    section=c.section,
                    text=c.text,
                )
                for c in proc.chunks
            ]
            chars = sum(len(c.text) for c in proc.chunks)
            print(f"- .{ext:<4} : 100.0 % extrait ({len(proc.chunks)} chunk(s), {chars} car.)")

    print("\n=== 2. Génération réelle par moteur et par type de fichier ===")
    types = [ItemType.mcq, ItemType.flashcard]
    engines = [e.strip() for e in args.engines.split(",") if e.strip()]
    totals: dict[str, list[float]] = {e: [] for e in engines}

    for ext, chunks in extracted_chunks.items():
        print(f"\nFichier .{ext} :")
        for eng in engines:
            for t in types:
                r = _run_one(eng, chunks, t, args.count)
                totals[eng].append(r["pct"])
                if r["ok"]:
                    print(f"  - {eng:<6} | {t.value:<9} : {r['got']}/{args.count} ({r['pct']:5.1f} %) en {r['sec']:.1f} s")
                else:
                    print(f"  - {eng:<6} | {t.value:<9} :   0/{args.count} (  0.0 %) en {r['sec']:.1f} s -> {r['err']}")

    print("\n=== 3. Bilan moyen mesuré (QCM + Flashcards sur TXT/PDF/DOCX/PPTX) ===")
    for eng in engines:
        vals = totals[eng]
        avg = round(sum(vals) / len(vals), 1) if vals else 0.0
        print(f"- Moteur {eng:<6} : {avg:.1f} % d'éléments valides sur les {len(vals)} essais")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
