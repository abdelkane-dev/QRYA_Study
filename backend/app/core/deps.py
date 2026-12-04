"""Dépendances FastAPI : session BD, configuration, stockage, utilisateur authentifié."""
from __future__ import annotations

from typing import Annotated, Iterator

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.errors import UnauthorizedError
from app.core.security import decode_access_token
from app.models import User
from app.storage import FileStorage

_bearer = HTTPBearer(auto_error=False, description="Jeton JWT obtenu via /auth/login")


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_sessionmaker(request: Request) -> sessionmaker[Session]:
    return request.app.state.sessionmaker


def get_db(request: Request) -> Iterator[Session]:
    db = request.app.state.sessionmaker()
    try:
        yield db
    finally:
        db.close()


def get_storage(request: Request) -> FileStorage:
    return request.app.state.storage


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise UnauthorizedError()
    payload = decode_access_token(settings, credentials.credentials)
    if payload is None:
        raise UnauthorizedError("Jeton invalide ou expiré.", code="invalid_token")
    user = db.get(User, str(payload["sub"]))
    if user is None or not user.is_active or user.token_version != payload["ver"]:
        raise UnauthorizedError("Jeton invalide ou expiré.", code="invalid_token")
    return user


DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]
SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
StorageDep = Annotated[FileStorage, Depends(get_storage)]
SessionFactory = Annotated[sessionmaker[Session], Depends(get_sessionmaker)]
