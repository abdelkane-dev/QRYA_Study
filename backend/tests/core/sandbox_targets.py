"""Fonctions cibles exécutées dans le sous-processus du bac à sable — TESTS UNIQUEMENT.

Module volontairement léger (aucun import de app.*) pour que le sous-processus démarre vite.
"""
from __future__ import annotations

import time


class CodedError(Exception):
    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.message = message
        self.code = code


def echo(value):
    return {"echo": value}


def sleep_long(seconds: float = 60.0):
    time.sleep(seconds)
    return "fini"


def allocate(megabytes: int):
    block = bytearray(megabytes * 1024 * 1024)  # dépasse volontairement la limite mémoire
    block[-1] = 1
    return len(block)


def raise_coded():
    raise CodedError("Fichier corrompu (test).", "corrupt_file")
