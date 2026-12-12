"""Supabase JWT authentication.

Supports both legacy HS256 project secrets (SUPABASE_JWT_SECRET) and the newer
asymmetric signing keys published at ``{SUPABASE_URL}/auth/v1/.well-known/jwks.json``.
The accepted algorithm is chosen by which key type is configured, never by the
token alone, which prevents algorithm-confusion attacks.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings

_bearer = HTTPBearer(auto_error=False)
_ASYMMETRIC_ALGS = ["RS256", "ES256"]


@dataclass(frozen=True)
class User:
    id: str
    email: str | None = None


DEV_USER = User(id="dev-user", email="dev@localhost")


@lru_cache
def _jwks_client(supabase_url: str) -> jwt.PyJWKClient:
    url = supabase_url.rstrip("/") + "/auth/v1/.well-known/jwks.json"
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=600, timeout=5)


def _unauthorized(detail: str = "Invalid or missing credentials") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def decode_token(token: str, settings: Settings) -> dict:
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError:
        raise _unauthorized() from None
    alg = header.get("alg")
    options: Any = {"require": ["exp", "sub"]}

    try:
        if alg == "HS256" and settings.supabase_jwt_secret:
            return jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience=settings.jwt_audience,
                options=options,
                leeway=10,
            )
        if alg in _ASYMMETRIC_ALGS and settings.supabase_url:
            key = _jwks_client(settings.supabase_url).get_signing_key_from_jwt(token)
            return jwt.decode(
                token,
                key.key,
                algorithms=_ASYMMETRIC_ALGS,
                audience=settings.jwt_audience,
                issuer=settings.supabase_url.rstrip("/") + "/auth/v1",
                options=options,
                leeway=10,
            )
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Token expired") from None
    except jwt.PyJWTError:
        raise _unauthorized() from None
    raise _unauthorized("Unsupported token algorithm")


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    if settings.auth_disabled:
        return DEV_USER
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()
    claims = decode_token(credentials.credentials, settings)
    if claims.get("role") == "anon":
        raise _unauthorized("Anonymous tokens are not accepted")
    return User(id=str(claims["sub"]), email=claims.get("email"))


CurrentUser = Annotated[User, Depends(get_current_user)]
