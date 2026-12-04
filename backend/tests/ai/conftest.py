"""Fixtures partagées des tests du moteur IA. Aucun appel réseau : le faux transport httpx
(MockTransport) n'existe que dans ces tests."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.ai.api_engine.config import ApiEngineConfig  # noqa: E402
from app.contracts.generation import ContextChunk, GenerationRequest, ItemType  # noqa: E402

from helpers_ai import FAKE_KEY  # noqa: E402


@pytest.fixture
def chunks() -> list[ContextChunk]:
    return [
        ContextChunk(
            chunk_id="c1",
            document_id="d1",
            page=1,
            section="Cellule",
            text="La mitochondrie est l'organite qui produit l'énergie de la cellule sous forme d'ATP.",
        ),
        ContextChunk(
            chunk_id="c2",
            document_id="d1",
            page=2,
            text="Le noyau contient l'ADN et contrôle l'activité de la cellule eucaryote.",
        ),
    ]


@pytest.fixture
def make_request(chunks):
    def _make(item_type: ItemType = ItemType.mcq, count: int = 2, **kw) -> GenerationRequest:
        return GenerationRequest(item_type=item_type, count=count, chunks=kw.pop("chunks", chunks), **kw)

    return _make


@pytest.fixture
def config() -> ApiEngineConfig:
    return ApiEngineConfig.from_env(
        {
            "API_ENGINE_PROVIDER": "anthropic",
            "API_ENGINE_KEY": FAKE_KEY,
            "API_ENGINE_MODEL": "test-model",
            "API_ENGINE_MAX_RETRIES": "2",
            "API_ENGINE_RPM": "0",
        }
    )
