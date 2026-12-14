"""DCR compatibility: Gemini CLI, Gemini Web (Custom Apps) and claude.ai shapes."""

import os
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import ASGITransport, AsyncClient

from mcp_bridge.register_compat import normalise_registration

LOOPBACK = "http://localhost:7777/oauth/callback"
LOOPBACK_IP = "http://127.0.0.1:43123/oauth/callback"
GOOGLE = [
    "https://oauth-redirect.googleusercontent.com/r/user_bound_custom-mcp-abc123",
    "https://oauth-redirect.googleusercontent.com/a/user_bound_custom-mcp-abc123",
]
CHALLENGE = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


@pytest.fixture
def app(tmp_path):
    os.environ["BEARER_TOKEN"] = "test-token-123"
    os.environ["ALLOWED_DIRS_RAW"] = "/tmp"
    os.environ["BLOCKED_COMMANDS_RAW"] = ""
    os.environ["HOST"] = "127.0.0.1"
    os.environ["PORT"] = "9999"
    os.environ["PUBLIC_URL"] = "http://localhost:9999"
    os.environ["LOG_DIR"] = str(tmp_path)  # never touch the live token store
    os.environ["STATIC_CLIENT_IDS_RAW"] = ""

    import mcp_bridge.config as cfg

    cfg._settings = None
    from mcp_bridge.server import create_app

    app, _ = create_app()
    yield app
    for key in ("PUBLIC_URL", "LOG_DIR", "STATIC_CLIENT_IDS_RAW"):
        os.environ.pop(key, None)
    cfg._settings = None


def _client(app):
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


# --- pure function ---------------------------------------------------------


def test_normalise_leaves_complete_request_alone():
    doc = {"redirect_uris": [LOOPBACK], "scope": "mcp:tools",
           "grant_types": ["authorization_code", "refresh_token"]}
    assert normalise_registration(dict(doc)) == (doc, False)


def test_normalise_ignores_non_objects():
    assert normalise_registration([1, 2]) == ([1, 2], False)


# --- /register through the real app ---------------------------------------


@pytest.mark.parametrize("scope_field", [
    {"scope": "mcp:tools"}, {}, {"scope": ""}, {"scope": "   "}, {"scope": None},
])
async def test_register_scope_variants_get_mcp_tools(app, scope_field):
    async with _client(app) as c:
        r = await c.post("/register", json={"redirect_uris": [LOOPBACK], **scope_field})
    assert r.status_code == 201, r.text
    assert r.json()["scope"] == "mcp:tools"


@pytest.mark.parametrize("grant_field", [
    {}, {"grant_types": ["authorization_code"]},
    {"grant_types": ["authorization_code", "refresh_token"]},
])
async def test_register_grant_type_variants(app, grant_field):
    async with _client(app) as c:
        r = await c.post("/register", json={"redirect_uris": [LOOPBACK], **grant_field})
    assert r.status_code == 201, r.text
    assert set(r.json()["grant_types"]) == {"authorization_code", "refresh_token"}


async def test_register_gemini_cli_shape(app):
    """Exactly what gemini-cli 0.43 sends when no scopes are configured."""
    async with _client(app) as c:
        r = await c.post("/register", json={
            "client_name": "Gemini CLI MCP Client",
            "redirect_uris": [LOOPBACK_IP],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": "",
        })
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["scope"] == "mcp:tools"
    assert data.get("client_secret") is None  # public client


async def test_register_gemini_web_shape(app):
    async with _client(app) as c:
        r = await c.post("/register", json={
            "client_name": "Gemini", "redirect_uris": GOOGLE,
            "grant_types": ["authorization_code"],
        })
    assert r.status_code == 201, r.text
    assert len(r.json()["redirect_uris"]) == len(GOOGLE)


async def test_register_unknown_scope_still_rejected(app):
    async with _client(app) as c:
        r = await c.post("/register", json={"redirect_uris": [LOOPBACK], "scope": "admin"})
    assert r.status_code == 400


# --- long state, end to end -----------------------------------------------


async def test_8192_byte_state_survives_authorize_and_approve(app):
    state = "s" * 8192
    async with _client(app) as c:
        reg = await c.post("/register", json={
            "redirect_uris": GOOGLE, "grant_types": ["authorization_code"],
            "token_endpoint_auth_method": "none",
        })
        cid = reg.json()["client_id"]
        r = await c.get("/authorize", params={
            "client_id": cid, "redirect_uri": GOOGLE[0], "response_type": "code",
            "code_challenge": CHALLENGE, "code_challenge_method": "S256",
            "scope": "mcp:tools", "state": state,
        })
        assert r.status_code == 302, r.text
        code = parse_qs(urlparse(r.headers["location"]).query)["code"][0]
        r = await c.post("/approve", data={"code": code, "secret": "test-token-123"})
    assert r.status_code == 302
    target = urlparse(r.headers["location"])
    assert target.netloc == "oauth-redirect.googleusercontent.com"
    assert parse_qs(target.query)["state"][0] == state


# --- public client (Gemini CLI) can actually redeem its code ----------------


async def test_public_client_full_flow_to_token(app):
    import base64, hashlib

    verifier = "v" * 64
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).rstrip(b"=").decode()
    async with _client(app) as c:
        reg = await c.post("/register", json={
            "redirect_uris": [LOOPBACK_IP],
            "grant_types": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_method": "none", "scope": "",
        })
        cid = reg.json()["client_id"]
        r = await c.get("/authorize", params={
            "client_id": cid, "redirect_uri": LOOPBACK_IP, "response_type": "code",
            "code_challenge": challenge, "code_challenge_method": "S256",
            "scope": "mcp:tools", "state": "abc",
        })
        assert r.status_code == 302, r.text
        code = parse_qs(urlparse(r.headers["location"]).query)["code"][0]
        r = await c.post("/approve", data={"code": code, "secret": "test-token-123"})
        final = parse_qs(urlparse(r.headers["location"]).query)["code"][0]
        r = await c.post("/token", data={
            "grant_type": "authorization_code", "code": final, "client_id": cid,
            "redirect_uri": LOOPBACK_IP, "code_verifier": verifier,
        })
        assert r.status_code == 200, r.text
        tokens = r.json()
        r = await c.post("/token", data={
            "grant_type": "refresh_token", "client_id": cid,
            "refresh_token": tokens["refresh_token"],
        })
    assert r.status_code == 200, r.text
