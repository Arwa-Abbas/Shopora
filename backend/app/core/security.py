"""Signed, expiring session tokens (stdlib only).

A token is ``base64url(payload).base64url(hmac_sha256(payload))`` where the payload
is ``{"sub": user_id, "exp": unix_seconds}``. It is a bearer credential for the
preview/demo sign-in: it proves the holder signed in recently, nothing more, and it
cannot be forged or extended without the server's ``AUTH_SECRET``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(payload: str, secret: str) -> str:
    return _b64(hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest())


def issue_token(user_id: str, secret: str, *, ttl_seconds: int, now: float | None = None) -> str:
    issued = time.time() if now is None else now
    payload = _b64(json.dumps({"sub": user_id, "exp": int(issued) + ttl_seconds}).encode())
    return f"{payload}.{_sign(payload, secret)}"


def verify_token(token: str, secret: str, *, now: float | None = None) -> str | None:
    """Return the user id, or ``None`` for anything malformed, forged or expired."""
    try:
        payload, signature = token.split(".", 1)
        if not hmac.compare_digest(signature, _sign(payload, secret)):
            return None
        claims = json.loads(_unb64(payload))
        subject, expires = claims["sub"], claims["exp"]
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None
    current = time.time() if now is None else now
    if not isinstance(subject, str) or not isinstance(expires, int) or current >= expires:
        return None
    return subject


# ----------------------------------------------------------------------------- passwords
# scrypt from the standard library: memory-hard, salted, no extra dependency. The stored form is
# ``scrypt$<n>$<r>$<p>$<salt>$<hash>`` so the cost can be raised later without breaking old rows.
_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str | None) -> bool:
    """Constant-time check. A missing or malformed hash is simply a failed sign-in."""
    try:
        scheme, n, r, p, salt, expected = (stored or "").split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode(), salt=_unb64(salt), n=int(n), r=int(r), p=int(p), dklen=32
        )
        return hmac.compare_digest(_b64(digest), expected)
    except (ValueError, TypeError):
        return False
