"""Sign-in: verify the access token the auth provider (Supabase Auth) issues.

The browser signs in with Supabase (email magic link or GitHub) and sends its access token as
`Authorization: Bearer <token>`. The API only verifies it; it never sees a password.

Settings (environment variables):
    AUTH_JWT_SECRET   Supabase project's JWT secret (HS256 tokens). Also used for local dev tokens.
    SUPABASE_URL      if set, tokens signed with Supabase's asymmetric keys are checked against
                      <SUPABASE_URL>/auth/v1/.well-known/jwks.json
    AUTH_AUDIENCE     expected "aud" claim (Supabase: "authenticated")
    ADMIN_EMAILS      comma-separated emails that become admin on first sign-in
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

import jwt


class AuthError(Exception):
    pass


@dataclass
class AuthSettings:
    jwt_secret: str | None = None
    jwks_url: str | None = None
    audience: str = "authenticated"
    admin_emails: set[str] = field(default_factory=set)

    @classmethod
    def from_env(cls) -> AuthSettings:
        base = os.environ.get("SUPABASE_URL", "").rstrip("/")
        admins = os.environ.get("ADMIN_EMAILS", "")
        return cls(
            jwt_secret=os.environ.get("AUTH_JWT_SECRET") or None,
            jwks_url=f"{base}/auth/v1/.well-known/jwks.json" if base else None,
            audience=os.environ.get("AUTH_AUDIENCE", "authenticated"),
            admin_emails={e.strip().lower() for e in admins.split(",") if e.strip()},
        )


@dataclass
class Identity:
    sub: str
    email: str


class Verifier:
    def __init__(self, settings: AuthSettings):
        if not settings.jwt_secret and not settings.jwks_url:
            raise RuntimeError(
                "set AUTH_JWT_SECRET or SUPABASE_URL so sign-in tokens can be checked"
            )
        self.settings = settings
        self._jwks = jwt.PyJWKClient(settings.jwks_url) if settings.jwks_url else None

    def verify(self, token: str) -> Identity:
        try:
            alg = jwt.get_unverified_header(token).get("alg")
            if alg == "HS256":
                if not self.settings.jwt_secret:
                    raise AuthError("HS256 tokens are not accepted (no AUTH_JWT_SECRET)")
                key = self.settings.jwt_secret
            elif self._jwks is not None:
                key = self._jwks.get_signing_key_from_jwt(token).key
            else:
                raise AuthError(f"unsupported token algorithm {alg}")
            claims = jwt.decode(
                token,
                key,
                algorithms=["HS256", "RS256", "ES256"],
                audience=self.settings.audience,
                options={"require": ["exp", "sub"]},
            )
        except jwt.ExpiredSignatureError as e:
            raise AuthError("sign-in expired; sign in again") from e
        except jwt.PyJWTError as e:
            raise AuthError(f"invalid sign-in token: {e}") from e
        email = (claims.get("email") or "").strip().lower()
        if not email:
            raise AuthError("token has no email")
        return Identity(sub=str(claims["sub"]), email=email)


def mint_dev_token(
    email: str, secret: str, sub: str | None = None, ttl: int = 3600, audience="authenticated"
) -> str:
    """A token shaped like Supabase's, for local development and tests only."""
    now = int(time.time())
    claims = {
        "sub": sub or f"dev-{email}",
        "email": email,
        "aud": audience,
        "role": "authenticated",
        "iat": now,
        "exp": now + ttl,
    }
    return jwt.encode(claims, secret, algorithm="HS256")


if __name__ == "__main__":  # python -m api.auth you@example.com
    import sys

    secret = os.environ.get("AUTH_JWT_SECRET")
    if not secret or len(sys.argv) != 2:
        raise SystemExit("usage: AUTH_JWT_SECRET=... python -m api.auth you@example.com")
    print(mint_dev_token(sys.argv[1], secret))
