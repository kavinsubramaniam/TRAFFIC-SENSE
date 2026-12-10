"""
MODULE: test_gateway.py

Purpose:
    Gateway tests: authentication, identity forwarding, public routes and guards.

    Run from services/api_gateway: python -m pytest
    The downstream services are replaced by an httpx MockTransport (conftest.py),
    so the tests check exactly what the gateway would send to a service.

Responsibilities:
    - Check that protected routes need a valid cookie and invalid tokens are
      refused.
    - Check that only the verified identity is forwarded, never client headers.
    - Check public routes, the upload block and unknown services.
    - Check the request guards: bad paths, cross-site writes and body size.
"""

import pytest

from conftest import make_token


def test_health(client):
    """The health route answers without a cookie."""
    assert client.get("/health").json()["status"] == "ok"


def test_protected_route_without_cookie_is_401(client, downstream):
    """A protected route without a cookie is refused and never forwarded."""
    assert client.get("/challan_service/challans").status_code == 401
    assert downstream == []  # nothing reached the service


@pytest.mark.parametrize("token", [
    make_token(minutes=-1),                      # expired
    make_token(audience="someone-else"),         # wrong audience
    make_token(secret="forged-secret-key-xyz"),  # wrong signature
    make_token(role=None),                       # missing role
    "not-a-jwt",
])
def test_invalid_tokens_are_401(client, downstream, token):
    """Expired, wrong-audience, forged, role-less and malformed tokens are all refused."""
    client.cookies.set("access_token", token)
    assert client.get("/challan_service/challans").status_code == 401
    assert downstream == []


def test_valid_cookie_forwards_verified_identity(client, downstream):
    """A valid cookie forwards the token's identity, never the client's spoofed headers."""
    client.cookies.set("access_token", make_token(user_id="3", role="citizen"))
    response = client.get("/challan_service/challans?x=1",
                          headers={"X-User-Role": "admin", "X-User-Id": "1"})  # spoof attempt
    assert response.status_code == 200
    forwarded = downstream[0]
    assert forwarded.url == "http://localhost:8005/challan_service/challans?x=1"
    assert forwarded.headers["X-User-Id"] == "3"
    assert forwarded.headers["X-User-Role"] == "citizen"  # client's spoofed headers were dropped


def test_public_route_forwards_without_identity(client, downstream):
    """Login is forwarded without identity headers, and the service's Set-Cookie reaches the browser."""
    response = client.post("/user_service/login", json={"driving_license_number": "AB123456"},
                           headers={"X-User-Role": "admin"})
    assert response.status_code == 200
    assert "X-User-Role" not in downstream[0].headers
    assert response.headers["set-cookie"] == "a=1"  # Set-Cookie from the service reaches the browser


def test_evidence_is_no_longer_public(client, downstream):
    """Evidence images need a signed-in user."""
    assert client.get("/inference_service/evidence?evidence_url=x").status_code == 401


def test_video_upload_through_gateway_is_rejected(client, downstream):
    """Video uploads sent to the gateway are refused (they go directly to inference)."""
    client.cookies.set("access_token", make_token(role="admin"))
    response = client.post("/inference_service/process/video", files={"file": ("a.mp4", b"x")})
    assert response.status_code == 400 and "directly" in response.json()["detail"]
    assert downstream == []


def test_unknown_service_is_404(client):
    """A path whose first segment is not a known service gets 404."""
    client.cookies.set("access_token", make_token())
    assert client.get("/payments/anything").status_code == 404


def test_service_host_comes_from_env(monkeypatch):
    """In Docker each <SERVICE>_HOST is the compose service name on the private network."""
    from utils.forward_request import get_service_url

    monkeypatch.delenv("CHALLAN_SERVICE_HOST", raising=False)
    assert get_service_url("challan_service", "8005") == "http://localhost:8005"
    monkeypatch.setenv("CHALLAN_SERVICE_HOST", "challan_service")
    assert get_service_url("challan_service", "8005") == "http://challan_service:8005"


# Request guards

@pytest.mark.parametrize("path", ["/challan_service/../user_service/profile", "/user_service//profile",
                                  "/user_service/./profile"])
def test_dot_and_empty_segments_are_refused(path):
    """Paths with '.', '..' or empty segments are refused with 400."""
    # Called directly: the test client normalizes "." and ".." before sending,
    # but a raw client (curl --path-as-is) does not.
    from fastapi import HTTPException
    from utils.request_guards import check_path
    with pytest.raises(HTTPException) as exc:
        check_path(path)
    assert exc.value.status_code == 400


def test_empty_segment_request_is_refused(client, downstream):
    """A '//' path is refused before it reaches a service."""
    client.cookies.set("access_token", make_token())
    assert client.get("/user_service//profile").status_code == 400 and downstream == []


def test_cross_site_write_is_refused(client, downstream):
    """A PUT from another website's origin is refused with 403."""
    client.cookies.set("access_token", make_token(role="admin"))
    response = client.put("/challan_service/violation_status", json={}, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403 and downstream == []


def test_frontend_origin_write_is_allowed(client, downstream):
    """A PUT from the frontend's origin is forwarded."""
    client.cookies.set("access_token", make_token(role="admin"))
    response = client.put("/challan_service/violation_status", json={}, headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 200


def test_oversized_body_is_refused(client, downstream):
    """A body over MAX_BODY_BYTES is refused with 413 and not forwarded."""
    from utils.request_guards import MAX_BODY_BYTES
    response = client.post("/user_service/login", content=b"x" * (MAX_BODY_BYTES + 1))
    assert response.status_code == 413 and downstream == []


def test_unknown_role_in_token_is_401(client, downstream):
    """A validly signed token with a role the system never issues is refused."""
    client.cookies.set("access_token", make_token(role="superuser"))
    assert client.get("/user_service/profile").status_code == 401
