"""Tests du plugin « quiz_qlora » (modèle QLoRA servi par un guichet distant).

Aucun réseau : le guichet est imité avec httpx.MockTransport. On vérifie le chemin complet
(dépôt du passage, ticket, attente, conversion au contrat, réserve, erreurs) et le passage par le
vrai adaptateur CustomEngine (validation par le contrat).
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import httpx
import pytest

BACKEND = Path(__file__).resolve().parents[2]
REPO = BACKEND.parent
for p in (str(BACKEND), str(REPO / "ml")):
    if p not in sys.path:
        sys.path.append(p)

from app.ai.custom_engine.adapter import CustomEngine  # noqa: E402
from app.contracts.generation import ContextChunk, GenerationRequest, ItemType  # noqa: E402
from quiz_qlora import plugin as quiz_plugin  # noqa: E402

TEXTE = ("La variance est la moyenne des carrés des écarts à la moyenne. L'écart-type est la racine "
         "carrée de la variance. Une série homogène possède un petit écart-type.")


def faux_guichet(qcm=None, cartes=None, statut="termine", cle=None, appels=None, sante_libre=False):
    """Imite l'API du guichet (main.py) : /sante, POST /quiz/texte, GET /quiz/{id}."""
    qcm = qcm if qcm is not None else [
        {"question": "Que mesure l'écart-type ?", "choix": ["La dispersion", "La moyenne", "Le maximum", "Le mode"],
         "reponse": 0, "explication": "L'écart-type mesure la dispersion."},
        {"question": "Comment obtient-on l'écart-type ?", "choix": ["Racine de la variance", "Carré de la moyenne",
         "Somme des valeurs", "Médiane"], "reponse": 0, "explication": ""}]
    cartes = cartes if cartes is not None else [{"recto": "Variance ?", "verso": "Moyenne des carrés des écarts."}]

    def repondre(req: httpx.Request) -> httpx.Response:
        if appels is not None:
            appels.append((req.method, req.url.path))
        if req.url.path == "/sante" and sante_libre:     # comme le vrai guichet : /sante sans mot de passe
            return httpx.Response(200, json={"modele": "pret"})
        if cle and req.headers.get("X-API-Key") != cle:
            return httpx.Response(401, json={"detail": "clé"})
        if req.url.path == "/sante":
            return httpx.Response(200, json={"modele": "pret"})
        if req.method == "POST" and req.url.path == "/quiz/texte":
            corps = json.loads(req.content)
            assert corps["extraits_max"] == 1 and corps["types"] in (["qcm"], ["cartes"])
            return httpx.Response(202, json={"id": "abc", "statut": "en_attente", "extraits": 1, "suivi": "/quiz/abc"})
        if req.url.path == "/quiz/abc":
            return httpx.Response(200, json={"id": "abc", "statut": statut, "progression": {"fait": 1, "total": 1},
                                             "resultat": {"qcm": qcm, "cartes": cartes, "extraits_traites": 1,
                                                          "questions_ecartees": 0}, "erreur": None})
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(repondre), base_url="https://guichet.test")


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("QUIZ_API_URL", "https://guichet.test")
    monkeypatch.setenv("QUIZ_API_KEY", "secret")


def test_qcm_converti_au_contrat_et_reserve(env):
    appels = []
    g = quiz_plugin.load(None, {}, client=faux_guichet(cle="secret", appels=appels))
    a = g.generate_item("mcq", TEXTE)
    b = g.generate_item("mcq", TEXTE)          # vient de la réserve : pas de nouvel appel
    c = g.generate_item("mcq", TEXTE)          # réserve vide : None, pas de doublon
    assert a["options"][0] == a["correct_answer"] == "La dispersion"
    assert b["explanation"] == "La bonne réponse est « Racine de la variance »."
    assert c is None
    assert [m for m, _ in appels].count("POST") == 1


def test_carte(env):
    g = quiz_plugin.load(None, {}, client=faux_guichet(cle="secret"))
    assert g.generate_item("flashcard", TEXTE) == {"type": "flashcard", "front": "Variance ?",
                                                   "back": "Moyenne des carrés des écarts.",
                                                   "explanation": "Carte écrite par le modèle à partir du passage du cours."}


def test_type_non_gere_et_texte_court(env):
    g = quiz_plugin.load(None, {}, client=faux_guichet(cle="secret"))
    assert g.generate_item("summary", TEXTE) is None
    assert g.generate_item("mcq", "Trop court.") is None


def test_mauvaise_cle_refusee(env, monkeypatch):
    monkeypatch.setenv("QUIZ_API_KEY", "faux")
    with pytest.raises(RuntimeError, match="mot de passe"):
        quiz_plugin.load(None, {}, client=faux_guichet(cle="secret", sante_libre=True))


def test_guichet_eteint(env):
    def eteint(req):
        raise httpx.ConnectError("refusé")
    with pytest.raises(RuntimeError, match="injoignable"):
        quiz_plugin.load(None, {}, client=httpx.Client(transport=httpx.MockTransport(eteint)))


def test_url_absente(monkeypatch):
    monkeypatch.delenv("QUIZ_API_URL", raising=False)
    with pytest.raises(RuntimeError):
        quiz_plugin.load(None, {})


def test_erreur_du_guichet_donne_none(env):
    g = quiz_plugin.load(None, {}, client=faux_guichet(cle="secret", statut="erreur"))
    assert g.generate_item("mcq", TEXTE) is None


def test_qcm_mal_forme_ecarte(env):
    g = quiz_plugin.load(None, {}, client=faux_guichet(cle="secret", qcm=[{"question": "Q ?", "choix": ["a"], "reponse": 3}]))
    assert g.generate_item("mcq", TEXTE) is None


def test_par_le_vrai_adaptateur(env, tmp_path, monkeypatch):
    """Le manifeste livré + le plugin passent la validation du contrat via CustomEngine."""
    ml = tmp_path / "ml"
    shutil.copytree(REPO / "ml" / "quiz_qlora", ml / "quiz_qlora")
    shutil.copytree(REPO / "ml" / "checkpoints" / "quiz-qwen-qlora", ml / "checkpoints" / "quiz-qwen-qlora")
    client = faux_guichet(cle="secret")
    vrai_load = quiz_plugin.load
    monkeypatch.setattr(quiz_plugin, "load", lambda d, m: vrai_load(d, m, client=client))
    sys.modules.setdefault("quiz_qlora.plugin", quiz_plugin)
    engine = CustomEngine(model_dir=ml / "checkpoints" / "quiz-qwen-qlora", ml_dir=REPO / "ml")
    assert engine.is_available() == (True, "")
    assert engine.model == "quiz-qwen-qlora@1.0.0"
    req = GenerationRequest(item_type=ItemType.mcq, count=2,
                            chunks=[ContextChunk(chunk_id="c1", document_id="d1", page=2, text=TEXTE)])
    res = engine.generate(req)
    assert res.engine == "custom" and len(res.items) == 2
    assert res.items[0].source.chunk_id == "c1"
