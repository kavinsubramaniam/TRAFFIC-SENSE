"""
MODULE: test_auth_flow.py

Purpose:
    User service tests: login cookies, generic errors, logout, profile and token claims.

    Run from services/user_service: python -m pytest

Responsibilities:
    - Check login cookies and the generic error message.
    - Check logout and the role check on /profile.
    - Check the claims and signature of issued tokens.
    - Check the constant-time staff login.
"""

from jose import jwt

from conftest import FakeDAO
from services import UserService
from utils.jwt_auth import ALGORITHM, JWT_AUDIENCE, SECRET_KEY, create_access_token

import pytest
from fastapi import HTTPException


def decode(token: str) -> dict:
    """
    Purpose:
        Decode a token with the test settings (raises if the signature is wrong).

    Inputs:
        token:
            An encoded JWT.

    Process:
        1. Decode it with the test secret, algorithm and audience; raise if the
           signature is wrong.

    Output:
        The token's claims.
    """
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM], audience=JWT_AUDIENCE)


def test_citizen_login_sets_httponly_cookie(client):
    """Citizen login sets an HTTP-only, SameSite=Lax cookie and returns only ID and role."""
    response = client.post("/user_service/login", json={"driving_license_number": "AB123456"})
    assert response.status_code == 200
    assert response.json() == {"user_id": "3", "role": "citizen"}  # no token, no personal data
    cookie = response.headers["set-cookie"]
    assert "access_token=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie


def test_staff_login(client):
    """Staff login with the right password returns the admin identity."""
    response = client.post("/user_service/staff/login", json={"email": "admin@trafficsense.in", "password": "password123"})
    assert response.status_code == 200 and response.json() == {"user_id": "1", "role": "admin"}


@pytest.mark.parametrize("path,body", [
    ("/user_service/login", {"driving_license_number": "ZZ999999"}),
    ("/user_service/staff/login", {"email": "admin@trafficsense.in", "password": "wrong"}),
    ("/user_service/staff/login", {"email": "nobody@trafficsense.in", "password": "password123"}),
])
def test_bad_credentials_are_401_with_generic_message(client, path, body):
    """Unknown licence, wrong password and unknown email all give the same 401 message."""
    response = client.post(path, json=body)
    assert response.status_code == 401 and response.json()["detail"] == "Invalid credentials"


def test_logout_clears_cookie(client):
    """Logout overwrites the cookie with an empty, already-expired one."""
    response = client.post("/user_service/logout")
    assert response.status_code == 200
    assert 'access_token=""' in response.headers["set-cookie"] and "Max-Age=0" in response.headers["set-cookie"]


def test_profile_reads_gateway_identity(client):
    """Profile returns the identity the gateway forwarded."""
    response = client.get("/user_service/profile", headers={"X-User-Id": "3", "X-User-Role": "citizen"})
    assert response.json() == {"user_id": "3", "role": "citizen"}


def test_profile_requires_identity(client):
    """Profile needs gateway headers (401) and a person's role (403 for 'service')."""
    assert client.get("/user_service/profile").status_code == 401
    assert client.get("/user_service/profile", headers={"X-User-Id": "x", "X-User-Role": "service"}).status_code == 403


def test_token_claims():
    """The token carries exactly user_id, role, exp, iss and aud."""
    token, identity = UserService(FakeDAO()).login_citizen_service("AB123456")
    claims = decode(token)
    assert claims["user_id"] == "3" and claims["role"] == "citizen"
    assert claims["iss"] == "trafficsense-user-service" and "exp" in claims
    assert set(claims) == {"user_id", "role", "exp", "iss", "aud"}


def test_create_access_token_is_signed():
    """A token cannot be decoded with a different secret."""
    token = create_access_token({"user_id": "1", "role": "admin"})
    with pytest.raises(Exception):
        jwt.decode(token, "wrong-secret", algorithms=["HS256"], audience=JWT_AUDIENCE)


def test_login_service_raises_on_unknown_citizen():
    """UserService raises 401 for an unknown licence number."""
    with pytest.raises(HTTPException) as exc:
        UserService(FakeDAO()).login_citizen_service("nope")
    assert exc.value.status_code == 401


def test_unknown_email_still_checks_a_password_hash(client, monkeypatch):
    """An unknown email still runs one bcrypt check (dummy hash), so timing reveals nothing."""
    import services
    calls = []
    real_verify = services.verify_password
    monkeypatch.setattr(services, "verify_password", lambda pw, h: calls.append(h) or real_verify(pw, h))
    response = client.post("/user_service/staff/login", json={"email": "nobody@trafficsense.in", "password": "x"})
    assert response.status_code == 401 and calls == [services.DUMMY_PASSWORD_HASH]
