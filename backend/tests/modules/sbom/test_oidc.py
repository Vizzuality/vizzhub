"""Tests for GitHub OIDC verification."""

import time
from types import SimpleNamespace
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.modules.sbom.services import oidc
from app.modules.sbom.services.oidc import OidcError, verify_github_oidc

OWNER_ID = 4242


@pytest.fixture(scope="module")
def rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(autouse=True)
def patched(monkeypatch: pytest.MonkeyPatch, rsa_key: rsa.RSAPrivateKey) -> None:
    monkeypatch.setattr(
        oidc,
        "get_settings",
        lambda: SimpleNamespace(sbom_allowed_owner_ids=[OWNER_ID], sbom_oidc_audience="vizzhub"),
    )
    monkeypatch.setattr(
        oidc._jwks_client,
        "get_signing_key_from_jwt",
        lambda _t: SimpleNamespace(key=rsa_key.public_key()),
    )


def _token(key: rsa.RSAPrivateKey, **overrides: Any) -> str:
    claims: dict[str, Any] = {
        "iss": oidc.GITHUB_OIDC_ISSUER,
        "aud": "vizzhub",
        "exp": int(time.time()) + 300,
        "repository": "acme/widget",
        "repository_id": "123",
        "repository_owner_id": str(OWNER_ID),
        "sha": "abc123",
        "ref": "refs/heads/main",
        "run_id": "99",
        "environment": "production",
    }
    claims.update(overrides)
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm="RS256")


@pytest.mark.asyncio
async def test_valid_token_returns_claims(rsa_key: rsa.RSAPrivateKey) -> None:
    claims = await verify_github_oidc(_token(rsa_key))
    assert claims.repository == "acme/widget"
    assert claims.repository_id == 123
    assert claims.repository_owner_id == OWNER_ID
    assert claims.environment == "production"
    assert claims.workflow_run_url == "https://github.com/acme/widget/actions/runs/99"


@pytest.mark.asyncio
async def test_wrong_audience_rejected(rsa_key: rsa.RSAPrivateKey) -> None:
    with pytest.raises(OidcError) as exc:
        await verify_github_oidc(_token(rsa_key, aud="other"))
    assert exc.value.reason == "wrong_audience"


@pytest.mark.asyncio
async def test_expired_rejected(rsa_key: rsa.RSAPrivateKey) -> None:
    with pytest.raises(OidcError) as exc:
        await verify_github_oidc(_token(rsa_key, exp=int(time.time()) - 10))
    assert exc.value.reason == "expired"


@pytest.mark.asyncio
async def test_owner_not_in_allowlist_rejected(rsa_key: rsa.RSAPrivateKey) -> None:
    with pytest.raises(OidcError) as exc:
        await verify_github_oidc(_token(rsa_key, repository_owner_id="1"))
    assert exc.value.reason == "owner_not_allowed"


@pytest.mark.asyncio
async def test_empty_allowlist_rejects_everything(
    rsa_key: rsa.RSAPrivateKey, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        oidc,
        "get_settings",
        lambda: SimpleNamespace(sbom_allowed_owner_ids=[], sbom_oidc_audience="vizzhub"),
    )
    with pytest.raises(OidcError) as exc:
        await verify_github_oidc(_token(rsa_key))
    assert exc.value.reason == "owner_not_allowed"


@pytest.mark.asyncio
async def test_wrong_issuer_and_bad_signature_rejected(rsa_key: rsa.RSAPrivateKey) -> None:
    with pytest.raises(OidcError) as exc:
        await verify_github_oidc(_token(rsa_key, iss="https://evil.example"))
    assert exc.value.reason == "wrong_issuer"
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(OidcError) as exc:
        await verify_github_oidc(_token(other))
    assert exc.value.reason == "invalid_token"


@pytest.mark.asyncio
async def test_non_integer_id_claim_rejected(rsa_key: rsa.RSAPrivateKey) -> None:
    with pytest.raises(OidcError) as exc:
        await verify_github_oidc(_token(rsa_key, repository_id="abc"))
    assert exc.value.reason == "invalid_claims"
    with pytest.raises(OidcError) as exc:
        await verify_github_oidc(_token(rsa_key, repository_id=None))
    assert exc.value.reason == "invalid_claims"


@pytest.mark.asyncio
async def test_jwks_failure_is_oidc_error(
    rsa_key: rsa.RSAPrivateKey, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_t: str) -> None:
        raise jwt.PyJWKClientConnectionError("down")

    monkeypatch.setattr(oidc._jwks_client, "get_signing_key_from_jwt", boom)
    with pytest.raises(OidcError) as exc:
        await verify_github_oidc(_token(rsa_key))
    assert exc.value.reason == "jwks_unavailable"


@pytest.mark.parametrize(
    "error",
    [ValueError("Expecting value"), jwt.PyJWKSetError("no usable keys")],
)
@pytest.mark.asyncio
async def test_bad_jwks_payload_is_jwks_unavailable(
    rsa_key: rsa.RSAPrivateKey, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def boom(_t: str) -> None:
        raise error

    monkeypatch.setattr(oidc._jwks_client, "get_signing_key_from_jwt", boom)
    with pytest.raises(OidcError) as exc:
        await verify_github_oidc(_token(rsa_key))
    assert exc.value.reason == "jwks_unavailable"


@pytest.mark.asyncio
async def test_unknown_kid_is_invalid_token(
    rsa_key: rsa.RSAPrivateKey, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_t: str) -> None:
        raise jwt.PyJWKClientError("Unable to find a signing key")

    monkeypatch.setattr(oidc._jwks_client, "get_signing_key_from_jwt", boom)
    with pytest.raises(OidcError) as exc:
        await verify_github_oidc(_token(rsa_key))
    assert exc.value.reason == "invalid_token"
