"""Masquage des chemins disque dans les messages renvoyés au client (le détail reste dans les logs)."""
from __future__ import annotations

import re

MASK = "[chemin masqué]"
_STOP = r"\s'\"«»<>|,;()\[\]{}"
_PATTERNS = (
    re.compile(rf"\\\\[^{_STOP}]+"),                          # \\serveur\partage\...
    re.compile(rf"\b[A-Za-z]:[\\/][^{_STOP}]*"),              # C:\Users\... ou C:/Users/...
    re.compile(rf"(?<![\w.:/~-])~?/(?:[^/{_STOP}]+/)+[^/{_STOP}]*"),  # /home/x/..., ~/x/... (pas les URL)
)


def redact_paths(text: str | None) -> str:
    if not text:
        return ""
    for pattern in _PATTERNS:
        text = pattern.sub(MASK, text)
    return text
