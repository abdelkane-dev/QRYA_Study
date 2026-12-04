from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ConflictError, UnauthorizedError
from app.core.security import create_access_token, hash_password, needs_rehash, verify_password
from app.models import User
from app.schemas.auth import RegisterIn, TokenOut, UserOut, UserUpdateIn, UserUpdateOut

logger = logging.getLogger("qrya.auth")


def _token_response(settings: Settings, user: User) -> TokenOut:
    token, expires_in = create_access_token(settings, user.id, user.token_version)
    return TokenOut(access_token=token, expires_in=expires_in, user=UserOut.model_validate(user))


# Message volontairement neutre (audit B8). L'inscription renvoie directement un jeton, donc un
# refus reste distinguable d'un succès : l'énumération est seulement freinée (limite par IP sur
# /auth/register). Une vraie protection exige une vérification d'email (non disponible).
_REGISTER_REFUSED = ("Inscription impossible avec cette adresse. Si vous avez déjà un compte, "
                     "connectez-vous ; sinon, utilisez une autre adresse.")


def register(db: Session, settings: Settings, data: RegisterIn) -> TokenOut:
    if db.scalar(select(User.id).where(User.email == data.email)):
        raise ConflictError(_REGISTER_REFUSED, code="email_taken")
    user = User(email=data.email, password_hash=hash_password(data.password), full_name=data.full_name)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError(_REGISTER_REFUSED, code="email_taken")
    logger.info("Nouveau compte créé (user_id=%s)", user.id)
    return _token_response(settings, user)


def login(db: Session, settings: Settings, email: str, password: str) -> TokenOut:
    user = db.scalar(select(User).where(User.email == email))
    # verify_password est appelé même si l'utilisateur n'existe pas (temps constant).
    ok = verify_password(password, user.password_hash if user else None)
    if not ok or user is None or not user.is_active:
        logger.info("Échec de connexion")
        raise UnauthorizedError("Email ou mot de passe incorrect.", code="invalid_credentials")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        db.commit()
    return _token_response(settings, user)


def logout(db: Session, user: User) -> None:
    # Invalide tous les jetons déjà émis pour cet utilisateur.
    user.token_version += 1
    db.commit()


def update_me(db: Session, settings: Settings, user: User, data: UserUpdateIn) -> UserUpdateOut:
    fields = data.model_fields_set
    if data.current_password is not None and (data.email is not None or data.new_password is not None):
        if not verify_password(data.current_password, user.password_hash):
            raise UnauthorizedError("Mot de passe actuel incorrect.", code="invalid_credentials")
    if "full_name" in fields:
        user.full_name = data.full_name
    if data.email is not None and data.email != user.email:
        if db.scalar(select(User.id).where(User.email == data.email, User.id != user.id)):
            raise ConflictError("Un compte existe déjà avec cet email.", code="email_taken")
        user.email = data.email
    if data.new_password is not None:
        user.password_hash = hash_password(data.new_password)
        user.token_version += 1  # déconnecte les autres sessions
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("Un compte existe déjà avec cet email.", code="email_taken")
    db.refresh(user)
    out = UserUpdateOut.model_validate(user)
    if data.new_password is not None:
        # Les anciens jetons sont révoqués (token_version incrémenté) ; la session courante reçoit
        # un jeton frais signé avec la nouvelle version.
        token, expires_in = create_access_token(settings, user.id, user.token_version)
        out.access_token, out.token_type, out.expires_in = token, "bearer", expires_in
    return out
