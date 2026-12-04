from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.schemas.common import ORMModel

PASSWORD_MIN_LENGTH = 10  # audit B8 : 10 caractères minimum


def _clean_name(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    return v or None


class RegisterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)
    full_name: str | None = Field(default=None, max_length=120)

    _name = field_validator("full_name")(_clean_name)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.strip().lower()


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.strip().lower()


class UserOut(ORMModel):
    id: str
    email: str
    full_name: str | None
    created_at: datetime


class UserUpdateOut(UserOut):
    """Réponse de PATCH /me.

    Si le mot de passe a changé, tous les jetons existants sont révoqués (autres sessions
    déconnectées) et un jeton FRAIS est renvoyé pour la session courante : `access_token`,
    `token_type`, `expires_in` sont alors renseignés. Sinon ces trois champs valent null.
    """

    access_token: str | None = None
    token_type: str | None = None
    expires_in: int | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class UserUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = None
    current_password: str | None = Field(default=None, max_length=128)
    new_password: str | None = Field(default=None, min_length=PASSWORD_MIN_LENGTH, max_length=128)

    _name = field_validator("full_name")(_clean_name)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str | None) -> str | None:
        return v.strip().lower() if v else v

    @model_validator(mode="after")
    def _need_current(self) -> "UserUpdateIn":
        if (self.email is not None or self.new_password is not None) and not self.current_password:
            raise ValueError("current_password requis pour changer l'email ou le mot de passe")
        return self
