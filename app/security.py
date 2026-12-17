from datetime import datetime, timedelta, timezone
from secrets import token_hex

import jwt
from pwdlib import PasswordHash
from pwdlib.exceptions import PwdlibError

password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    try:
        return password_hash.verify(password, encoded)
    except (PwdlibError, ValueError):
        # Some early demo accounts had placeholder hashes.
        return False


def issue_token(
    user_id: int, key: str, lifetime: timedelta = timedelta(minutes=30)
) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user_id),
            "iss": "docflow",
            "aud": "docflow-api",
            "iat": now,
            "exp": now + lifetime,
            "jti": token_hex(16),
        },
        key,
        algorithm="HS256",
    )


def read_token(token: str, key: str) -> int:
    payload = jwt.decode(
        token,
        key,
        algorithms=["HS256"],
        issuer="docflow",
        audience="docflow-api",
        options={"require": ["sub", "iat", "exp", "jti"]},
    )
    subject = payload["sub"]
    if (
        not subject.isascii()
        or not subject.isdecimal()
        or len(subject) > 10
        or not 0 < int(subject) <= 2147483647
    ):
        raise jwt.InvalidTokenError("Invalid user ID")
    return int(subject)
