"""Helpers de test (noms uniques pour éviter les collisions avec les autres suites)."""
from __future__ import annotations

import json

FAKE_KEY = "sk-test-NOT-A-REAL-KEY-123456"


def mcq_json(n: int = 2, *, source_chunk: str = "c1") -> str:
    items = [
        {
            "type": "mcq",
            "question": f"Quel organite produit l'énergie, variante {i} ?",
            "options": ["La mitochondrie", "Le noyau", "Le ribosome", "Le lysosome"],
            "correct_answer": "La mitochondrie",
            "explanation": "La mitochondrie produit l'ATP, l'énergie de la cellule.",
            "difficulty": "medium",
            "source": {
                "document_id": "d1",
                "chunk_id": source_chunk,
                "page": 1,
                "quote": "produit l'énergie de la cellule",
            },
        }
        for i in range(n)
    ]
    questions = [
        "Quel organite produit l'énergie de la cellule ?",
        "Sous quelle forme l'énergie cellulaire est-elle libérée ?",
        "Quel compartiment contient l'ADN d'une cellule eucaryote ?",
        "Quelle molécule transporte l'énergie chimique utilisable ?",
        "Où se déroule la respiration cellulaire aérobie ?",
    ]
    for i, it in enumerate(items):
        it["question"] = questions[i % len(questions)] + ("" if i < len(questions) else f" (variante {i})")
    return json.dumps({"title": "Biologie cellulaire", "items": items}, ensure_ascii=False)
