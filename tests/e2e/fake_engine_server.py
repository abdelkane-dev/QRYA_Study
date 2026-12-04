"""SERVEUR DE TEST UNIQUEMENT — NE JAMAIS UTILISER EN PRODUCTION.

Lance l'API réelle (app.main) en remplaçant, dans CE processus seulement, le moteur « custom »
par le FAUX MOTEUR de `backend/tests/core/fakes_core.py` (réponses déterministes, aucun contenu IA).
Le moteur « api » reste le vrai (indisponible faute de clé), pour vérifier l'état grisé de l'interface.
Aucun fichier de `backend/app` n'est modifié : on patche `app.services.integrations` en mémoire.

Usage : python tests/e2e/fake_engine_server.py <port>
(variables d'environnement lues par l'API : DATABASE_URL, STORAGE_DIR, SECRET_KEY, ...)
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
for p in (BACKEND, BACKEND / "tests" / "core"):
    sys.path.insert(0, str(p))

import uvicorn  # noqa: E402

from app.ai.base import EngineStatus  # noqa: E402
from app.services import integrations  # noqa: E402
from fakes_core import FAKE_MODEL, FakeTestEngine  # noqa: E402

_FAKE = FakeTestEngine("custom")
_real_get_engine = integrations.get_engine
_real_list_engines = integrations.list_engines


def _get_engine(name: str):
    return _FAKE if name == "custom" else _real_get_engine(name)


def _list_engines():
    out = []
    for s in _real_list_engines():
        if s.name == "custom":
            s = EngineStatus(name="custom", available=True, reason=None, model=FAKE_MODEL)
        out.append(s)
    return out


integrations.get_engine = _get_engine
integrations.list_engines = _list_engines

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8001
    print(f"[TEST] API réelle + FAUX moteur 'custom' sur http://127.0.0.1:{port}", flush=True)
    uvicorn.run("app.main:app", host="127.0.0.1", port=port, log_level="warning", app_dir=str(BACKEND))
