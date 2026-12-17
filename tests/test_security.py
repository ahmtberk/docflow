from datetime import timedelta
from secrets import token_urlsafe

import jwt
import pytest

from app.security import hash_password, issue_token, read_token, verify_password


def test_hash():
    pw = token_urlsafe()
    hashed = hash_password(pw)
    assert pw not in hashed
    assert hashed != hash_password(pw)
    assert verify_password(pw, hashed)
    assert not verify_password(pw + "!", hashed)
    assert not verify_password(pw, "legacy-plaintext")


def test_roundtrip():
    key = token_urlsafe(48)
    token = issue_token(12, key)
    assert read_token(token, key) == 12
    assert token != issue_token(12, key)


def test_expiration():
    key = token_urlsafe(48)
    with pytest.raises(jwt.ExpiredSignatureError):
        read_token(issue_token(12, key, timedelta(seconds=-2)), key)


def test_wrong_key():
    with pytest.raises(jwt.InvalidSignatureError):
        read_token(issue_token(1, token_urlsafe(48)), token_urlsafe(48))


@pytest.mark.parametrize("user_id", [0, -1, 2**31])
def test_wrong_id(user_id):
    key = token_urlsafe(48)
    with pytest.raises(jwt.InvalidTokenError):
        read_token(issue_token(user_id, key), key)
