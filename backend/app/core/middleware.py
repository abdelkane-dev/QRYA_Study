"""Middlewares ASGI : limite de taille du corps des requêtes, journal d'accès sans données sensibles."""
from __future__ import annotations

import json
import logging
import time

from app.core.errors import error_body

access_logger = logging.getLogger("qrya.access")


class _BodyTooLarge(Exception):
    pass


class BodySizeLimitMiddleware:
    """Refuse (413) les corps trop gros, même sans Content-Length (envoi « chunked »)."""

    def __init__(self, app, upload_limit: int, default_limit: int = 2 * 1024 * 1024):
        self.app = app
        self.upload_limit = upload_limit + 1024 * 1024  # marge pour l'enveloppe multipart
        self.default_limit = default_limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = self.upload_limit if scope["path"].endswith("/documents") else self.default_limit
        headers = dict(scope.get("headers") or [])
        length = headers.get(b"content-length")
        if length is not None:
            try:
                if int(length) > limit:
                    return await self._reject(send)
            except ValueError:
                return await self._reject(send, 400, "bad_request", "En-tête Content-Length invalide.")

        received = 0
        started = False

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise _BodyTooLarge()
            return message

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLarge:
            if not started:
                await self._reject(send)

    @staticmethod
    async def _reject(send, status=413, code="payload_too_large", message="Requête trop volumineuse."):
        body = json.dumps(error_body(code, message)).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"),
                                (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


class AccessLogMiddleware:
    """Méthode, chemin (sans query string), statut, durée. Jamais de corps, d'en-tête ni de jeton."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        start = time.perf_counter()
        status_holder = {"status": 500}

        async def _send(message):
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, _send)
        finally:
            access_logger.info("%s %s -> %s (%.0f ms)", scope["method"], scope["path"], status_holder["status"],
                               (time.perf_counter() - start) * 1000)
