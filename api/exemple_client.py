"""Client simple utilisé par le notebook Colab (cellule 6) pour tester le guichet."""
from __future__ import annotations

import os
import time
from typing import Any, Sequence

import requests


def creer_quiz(
    url_api: str,
    texte: str,
    *,
    types: Sequence[str] = ("qcm",),
    questions_par_extrait: int = 2,
    extraits_max: int = 1,
    titre: str = "Test Colab",
    delai_s: float = 120.0,
) -> dict[str, Any]:
    base = url_api.rstrip("/")
    cle = (os.environ.get("QUIZ_API_KEY") or "").strip()
    entetes = {"X-API-Key": cle} if cle else {}

    rep = requests.post(
        f"{base}/quiz/texte",
        headers=entetes,
        json={
            "texte": texte,
            "types": list(types),
            "questions_par_extrait": questions_par_extrait,
            "extraits_max": extraits_max,
            "titre": titre,
        },
        timeout=30,
    )
    rep.raise_for_status()
    ticket = rep.json()["id"]

    fin = time.monotonic() + delai_s
    while time.monotonic() < fin:
        etat = requests.get(f"{base}/quiz/{ticket}", headers=entetes, timeout=30)
        etat.raise_for_status()
        data = etat.json()
        if data["statut"] == "termine":
            return data["resultat"]
        if data["statut"] == "erreur":
            raise RuntimeError(f"Erreur du guichet : {data.get('erreur')}")
        time.sleep(1.5)
    raise TimeoutError("Le guichet n'a pas répondu dans le délai imparti.")
