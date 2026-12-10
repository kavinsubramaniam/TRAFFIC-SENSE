"""
MODULE: conftest.py

Purpose:
    Gateway test setup: test JWT settings and a fake downstream service.

    The environment variables are set before app is imported, because
    validate_user.py reads and checks them at import time.

Responsibilities:
    - Set test JWT settings and service ports before the app is imported.
    - Sign test tokens (make_token).
    - Replace the downstream services with a recording fake (downstream).
    - Provide a test client for the gateway (client).
"""

import os
from datetime import datetime, timedelta, timezone

os.environ.update({
    "SECRET_KEY": "test-secret-key-that-is-long-enough-123",
    "ALGORITHM": "HS256",
    "JWT_ISSUER": "trafficsense-user-service",
    "JWT_AUDIENCE": "trafficsense-api-gateway",
    "ENVIRONMENT": "local",
    "USER_SERVICE_PORT": "8001",
    "CHALLAN_SERVICE_PORT": "8005",
    "INFERENCE_SERVICE_PORT": "8004",
})

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from jose import jwt  # noqa: E402

from app import app  # noqa: E402


def make_token(user_id="3", role="citizen", minutes=60, audience=None, secret=None, **extra) -> str:
    """
    Purpose:
        Sign a test JWT the way the user service does.

    Inputs:
        user_id:
            The user_id claim.

        role:
            The role claim; None leaves it out.

        minutes:
            Lifetime; a negative value gives an expired token.

        audience:
            Overrides the aud claim (to test a wrong audience).

        secret:
            Overrides the signing key (to test a forged token).

        **extra:
            Additional claims.

    Process:
        1. Build the claims: user_id, role, issuer, audience and expiry, plus
           any extras.
        2. Drop claims set to None (to test missing claims).
        3. Sign them with HS256 using the test secret or the given one.

    Output:
        The encoded token, ready to set as the access_token cookie.
    """
    claims = {
        "user_id": user_id,
        "role": role,
        "iss": os.environ["JWT_ISSUER"],
        "aud": audience or os.environ["JWT_AUDIENCE"],
        "exp": datetime.now(timezone.utc) + timedelta(minutes=minutes),
        **extra,
    }
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, secret or os.environ["SECRET_KEY"], algorithm="HS256")


@pytest.fixture
def downstream():
    """
    Purpose:
        Replace the services with a fake that records each forwarded request.

    Inputs:
        None.

    Process:
        1. Create an empty list of seen requests.
        2. Install an httpx client whose MockTransport records each request and
           answers 200.
        3. Return the list so tests can inspect what was forwarded.

    Output:
        The list of httpx requests the gateway sent, in order.
    """
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """
        Purpose:
            Record the forwarded request and answer 200 with a Set-Cookie header.

        Inputs:
            request:
                The request the gateway forwarded.

        Process:
            1. Append the request to the seen list.
            2. Answer 200 with the URL echoed back and a Set-Cookie header.

        Output:
            A 200 response echoing the URL, with a Set-Cookie header.
        """
        seen.append(request)
        return httpx.Response(200, json={"url": str(request.url)}, headers={"set-cookie": "a=1"})

    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return seen


@pytest.fixture
def client(downstream):
    """
    Purpose:
        Return a test client for the gateway (lifespan skipped, so the fake
        client above is used).

    Inputs:
        downstream:
            The fake services fixture (installs the mock HTTP client).

    Process:
        1. Create a TestClient without entering the lifespan, so the mock
           client stays in place.

    Output:
        Yields the test client.
    """
    return TestClient(app)  # lifespan skipped: the mock client above is used
