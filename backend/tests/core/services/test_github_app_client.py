"""Cerebro GitHub App client: app JWT, installation lookup and narrowed tokens."""

import base64
import json
import logging
from datetime import UTC, datetime

import httpx
import jwt
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from app.config import get_settings
from app.core.services.github_app_client import (
    CEREBRO_APP_PERMISSIONS,
    GITHUB_API,
    GithubAppClient,
    GithubAppError,
    cerebro_app_client,
)

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
TOKEN = "ghs_test" + "a" * 32


@pytest.fixture(scope="module")
def private_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="module")
def private_pem(private_key: rsa.RSAPrivateKey) -> str:
    return private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


@pytest.fixture(scope="module")
def public_key(private_key: rsa.RSAPrivateKey) -> rsa.RSAPublicKey:
    return private_key.public_key()


@pytest_asyncio.fixture
async def client(private_pem: str):
    async with httpx.AsyncClient(timeout=10) as http:
        yield GithubAppClient("12345", private_pem, http)


def test_app_jwt_claims(client: GithubAppClient, public_key: rsa.RSAPublicKey) -> None:
    token = client.app_jwt(now=NOW)
    claims = jwt.decode(
        token, public_key, algorithms=["RS256"], options={"verify_exp": False, "verify_iat": False}
    )
    assert claims["iss"] == "12345"
    assert claims["exp"] - claims["iat"] == 600
    assert claims["iat"] == int(NOW.timestamp()) - 60
    assert jwt.get_unverified_header(token)["alg"] == "RS256"


@pytest.mark.asyncio
async def test_repo_token_narrows_to_one_repo(respx_mock, client: GithubAppClient) -> None:
    lookup = respx_mock.get(f"{GITHUB_API}/repos/acme/app/installation").respond(
        200, json={"id": 7}
    )
    route = respx_mock.post(f"{GITHUB_API}/app/installations/7/access_tokens").respond(
        201, json={"token": TOKEN, "expires_at": "2026-12-04T13:00:00Z"}
    )
    tok = await client.repo_token("acme/app")
    body = json.loads(route.calls[0].request.content)
    assert body == {"repositories": ["app"], "permissions": CEREBRO_APP_PERMISSIONS}
    assert tok is not None
    assert tok.token == TOKEN
    assert TOKEN not in repr(tok)
    assert tok.expires_at == datetime(2026, 12, 4, 13, 0, tzinfo=UTC)
    for call in (lookup.calls[0], route.calls[0]):
        assert call.request.headers["Authorization"].startswith("Bearer ")
        assert call.request.headers["Accept"] == "application/vnd.github+json"
        assert call.request.headers["X-GitHub-Api-Version"] == "2022-11-28"


@pytest.mark.asyncio
async def test_not_installed_returns_none(respx_mock, client: GithubAppClient) -> None:
    respx_mock.get(f"{GITHUB_API}/repos/acme/app/installation").respond(404)
    token_route = respx_mock.post(url__regex=r".*/access_tokens")
    assert await client.installation_id("acme/app") is None
    assert await client.repo_token("acme/app") is None
    assert not token_route.called


@pytest.mark.asyncio
@pytest.mark.parametrize("repo", ["", "acme", "acme/app/extra", "acme/../x", "a b/c"])
async def test_malformed_repo_never_calls_github(
    respx_mock, client: GithubAppClient, repo: str
) -> None:
    assert await client.repo_token(repo) is None
    assert not respx_mock.calls


@pytest.mark.asyncio
async def test_github_5xx_raises_app_error_without_secrets(
    respx_mock, client: GithubAppClient, private_pem: str
) -> None:
    respx_mock.get(f"{GITHUB_API}/repos/acme/app/installation").respond(200, json={"id": 7})
    respx_mock.post(f"{GITHUB_API}/app/installations/7/access_tokens").respond(
        502, json={"message": "bad gateway", "token": TOKEN}
    )
    with pytest.raises(GithubAppError) as exc_info:
        await client.repo_token("acme/app")
    text = str(exc_info.value) + repr(exc_info.value)
    assert "502" in text
    assert TOKEN not in text
    assert "PRIVATE KEY" not in text
    assert private_pem.splitlines()[1] not in text


@pytest.mark.asyncio
async def test_installation_lookup_error_raises(respx_mock, client: GithubAppClient) -> None:
    respx_mock.get(f"{GITHUB_API}/repos/acme/app/installation").respond(401)
    with pytest.raises(GithubAppError):
        await client.installation_id("acme/app")


@pytest.mark.asyncio
async def test_token_response_without_token_raises(respx_mock, client: GithubAppClient) -> None:
    respx_mock.get(f"{GITHUB_API}/repos/acme/app/installation").respond(200, json={"id": 7})
    respx_mock.post(f"{GITHUB_API}/app/installations/7/access_tokens").respond(201, json={})
    with pytest.raises(GithubAppError):
        await client.repo_token("acme/app")


def _configure(monkeypatch: pytest.MonkeyPatch, app_id: str, key_b64: str) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "cerebro_github_app_id", app_id)
    monkeypatch.setattr(settings, "cerebro_github_app_private_key_b64", key_b64)


@pytest.mark.asyncio
@pytest.mark.parametrize(("app_id", "key"), [("", ""), ("12345", ""), ("", "a2V5")])
async def test_factory_none_when_unconfigured(
    monkeypatch: pytest.MonkeyPatch, app_id: str, key: str
) -> None:
    _configure(monkeypatch, app_id, key)
    async with httpx.AsyncClient() as http:
        assert cerebro_app_client(http) is None


@pytest.mark.asyncio
async def test_factory_builds_client_from_base64_pem(
    monkeypatch: pytest.MonkeyPatch, private_pem: str, public_key: rsa.RSAPublicKey
) -> None:
    _configure(monkeypatch, "12345", base64.b64encode(private_pem.encode()).decode())
    async with httpx.AsyncClient() as http:
        app_client = cerebro_app_client(http)
        assert app_client is not None
        claims = jwt.decode(
            app_client.app_jwt(), public_key, algorithms=["RS256"], options={"verify_iat": False}
        )
        assert claims["iss"] == "12345"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "key_b64",
    ["%%%not-base64%%%", base64.b64encode(b"-----BEGIN PRIVATE KEY-----\nnope\n").decode()],
)
async def test_factory_none_and_logged_when_key_invalid(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, key_b64: str
) -> None:
    _configure(monkeypatch, "12345", key_b64)
    with caplog.at_level(logging.DEBUG):
        async with httpx.AsyncClient() as http:
            assert cerebro_app_client(http) is None
    assert "github_app_misconfigured" in caplog.text
    assert key_b64 not in caplog.text
    assert "nope" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "content",
    [b"<html>nope</html>", b"[1, 2]", b'"text"'],
)
async def test_success_with_non_object_body_raises_app_error(
    respx_mock, client: GithubAppClient, content: bytes
) -> None:
    respx_mock.get(f"{GITHUB_API}/repos/acme/app/installation").respond(200, content=content)
    with pytest.raises(GithubAppError) as lookup_exc:
        await client.installation_id("acme/app")
    assert "nope" not in str(lookup_exc.value)

    respx_mock.get(f"{GITHUB_API}/repos/acme/app/installation").respond(200, json={"id": 7})
    respx_mock.post(f"{GITHUB_API}/app/installations/7/access_tokens").respond(201, content=content)
    with pytest.raises(GithubAppError):
        await client.repo_token("acme/app")


@pytest.mark.asyncio
async def test_factory_rejects_non_rsa_key(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    ec_pem = (
        ec.generate_private_key(ec.SECP256R1())
        .private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        .decode()
    )
    _configure(monkeypatch, "12345", base64.b64encode(ec_pem.encode()).decode())
    with caplog.at_level(logging.DEBUG):
        async with httpx.AsyncClient() as http:
            assert cerebro_app_client(http) is None
    assert "github_app_misconfigured" in caplog.text
    assert "BEGIN" not in caplog.text
