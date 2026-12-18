"""Serveur FastAPI (« guichet ») exposant le modèle Qwen2.5-1.5B + QLoRA à QRYA Study Studio."""
from __future__ import annotations

import os
import threading
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

from modele import ChargeurModele, charger_depuis_env

_ETAT: dict[str, Any] = {
    "statut_modele": "chargement",
    "modele": None,
    "erreur_chargement": None,
}
_TICKETS: dict[str, dict[str, Any]] = {}
_VERROU = threading.Lock()


def _charger_en_arriere_plan() -> None:
    try:
        chargeur = charger_depuis_env()
        _ETAT["modele"] = chargeur
        _ETAT["statut_modele"] = "pret"
    except Exception as exc:  # noqa: BLE001
        _ETAT["erreur_chargement"] = f"{exc.__class__.__name__}: {exc}"
        _ETAT["statut_modele"] = "erreur"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if _ETAT["modele"] is None and _ETAT["statut_modele"] == "chargement":
        t = threading.Thread(target=_charger_en_arriere_plan, daemon=True)
        t.start()
    yield


app = FastAPI(title="Guichet QRYA QLoRA", version="1.0.0", lifespan=lifespan)


def verifier_cle(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> None:
    cle_attendue = (os.environ.get("CLE_API") or "").strip()
    if cle_attendue and x_api_key != cle_attendue:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Clé API invalide.")


class RequeteQuizTexte(BaseModel):
    texte: str = Field(min_length=1)
    types: list[str] = Field(default_factory=lambda: ["qcm"])
    questions_par_extrait: int = Field(default=2, ge=1, le=10)
    extraits_max: int = Field(default=1, ge=1, le=20)
    titre: str = "QRYA"


def _executer_ticket(ticket_id: str, req: RequeteQuizTexte) -> None:
    modele: ChargeurModele | None = _ETAT.get("modele")
    if modele is None:
        with _VERROU:
            _TICKETS[ticket_id]["statut"] = "erreur"
            _TICKETS[ticket_id]["erreur"] = _ETAT.get("erreur_chargement") or "Modèle non chargé."
        return

    qcm: list[dict[str, Any]] = []
    cartes: list[dict[str, str]] = []
    ecartees = 0
    try:
        if "qcm" in req.types:
            qcm = modele.generer_qcm(req.texte, nb=req.questions_par_extrait)
            ecartees += max(0, req.questions_par_extrait - len(qcm))
        if "cartes" in req.types:
            cartes = modele.generer_cartes(req.texte, nb=req.questions_par_extrait)
            ecartees += max(0, req.questions_par_extrait - len(cartes))

        with _VERROU:
            _TICKETS[ticket_id].update(
                {
                    "statut": "termine",
                    "progression": {"fait": 1, "total": 1},
                    "resultat": {
                        "qcm": qcm,
                        "cartes": cartes,
                        "extraits_traites": 1,
                        "questions_ecartees": ecartees,
                    },
                    "erreur": None,
                }
            )
    except Exception as exc:  # noqa: BLE001
        with _VERROU:
            _TICKETS[ticket_id]["statut"] = "erreur"
            _TICKETS[ticket_id]["erreur"] = f"{exc.__class__.__name__}: {exc}"


@app.get("/sante")
def sante() -> dict[str, Any]:
    return {
        "modele": _ETAT["statut_modele"],
        "detail": _ETAT["erreur_chargement"],
    }


@app.post("/quiz/texte", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(verifier_cle)])
def creer_quiz_texte(req: RequeteQuizTexte) -> dict[str, Any]:
    if _ETAT["statut_modele"] != "pret":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Modèle indisponible ({_ETAT['statut_modele']}).",
        )
    ticket_id = uuid.uuid4().hex[:12]
    with _VERROU:
        _TICKETS[ticket_id] = {
            "id": ticket_id,
            "statut": "en_attente",
            "progression": {"fait": 0, "total": 1},
            "resultat": None,
            "erreur": None,
        }
    t = threading.Thread(target=_executer_ticket, args=(ticket_id, req), daemon=True)
    t.start()
    return {
        "id": ticket_id,
        "statut": "en_attente",
        "extraits": 1,
        "suivi": f"/quiz/{ticket_id}",
    }


@app.get("/quiz/{ticket_id}", dependencies=[Depends(verifier_cle)])
def lire_ticket(ticket_id: str) -> dict[str, Any]:
    with _VERROU:
        ticket = _TICKETS.get(ticket_id)
        if ticket is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket introuvable.")
        return dict(ticket)
