"""Interface de stockage privé des fichiers importés (local aujourd'hui, S3 demain)."""
from __future__ import annotations

import re
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Protocol

# Clés générées par le serveur uniquement : "<uuid>/<uuid>.<ext>". Jamais dérivées du nom du fichier.
KEY_RE = re.compile(r"^[0-9a-f-]{36}/[0-9a-f-]{36}\.(pdf|txt|docx|pptx|png|jpg|jpeg|webp|mp3|wav|m4a|mp4|mov|webm)$")


class StorageError(Exception):
    pass


def check_key(key: str) -> str:
    if not KEY_RE.fullmatch(key):
        raise StorageError("clé de stockage invalide")
    return key


class FileStorage(Protocol):
    def save(self, key: str, data: bytes) -> None: ...

    def open_local_path(self, key: str) -> AbstractContextManager[Path]:
        """Contexte donnant un chemin local lisible (copie temporaire pour un stockage distant)."""
        ...

    def delete(self, key: str) -> None: ...

    def exists(self, key: str) -> bool: ...
