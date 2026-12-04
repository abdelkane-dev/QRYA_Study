from __future__ import annotations

from fastapi import APIRouter, Request, status

from app.core.deps import CurrentUser, DbSession, SettingsDep
from app.core.errors import UnauthorizedError
from app.core.rate_limit import Rule, client_ip
from app.schemas.auth import LoginIn, RegisterIn, TokenOut, UserOut, UserUpdateIn, UserUpdateOut
from app.schemas.common import Message
from app.services import auth_service

router = APIRouter(tags=["auth"])


@router.post("/auth/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(data: RegisterIn, request: Request, db: DbSession, settings: SettingsDep):
    ip = client_ip(request, settings.trusted_proxies) or "proxy-sans-ip"
    request.app.state.rate_limiter.check("register", ip, Rule.parse(settings.RATE_LIMIT_REGISTER),
                                         "Trop d'inscriptions depuis cette adresse.")
    return auth_service.register(db, settings, data)


@router.post("/auth/login", response_model=TokenOut)
def login(data: LoginIn, request: Request, db: DbSession, settings: SettingsDep):
    guard = request.app.state.login_guard
    # IP inconnue (proxy de confiance sans X-Forwarded-For) : seul le compteur par email s'applique.
    ip = client_ip(request, settings.trusted_proxies)
    guard.check(ip, data.email)  # verrouillé : 429 sans vérifier le mot de passe (pas de coût argon2)
    try:
        token = auth_service.login(db, settings, data.email, data.password)
    except UnauthorizedError:
        guard.record_failure(ip, data.email)
        raise
    guard.record_success(data.email)
    return token


@router.post("/auth/logout", response_model=Message)
def logout(user: CurrentUser, db: DbSession):
    auth_service.logout(db, user)
    return Message(message="Déconnecté : tous vos jetons ont été invalidés.")


@router.get("/me", response_model=UserOut)
def get_me(user: CurrentUser):
    return user


@router.patch("/me", response_model=UserUpdateOut)
def update_me(data: UserUpdateIn, user: CurrentUser, db: DbSession, settings: SettingsDep):
    """Met à jour le profil. Changement de mot de passe : jeton frais renvoyé (voir UserUpdateOut)."""
    return auth_service.update_me(db, settings, user, data)
