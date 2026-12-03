"""Verification of GitHub Actions OIDC tokens."""

import asyncio
from dataclasses import dataclass

import jwt
import structlog
from jwt import PyJWKClient

from app.config import get_settings

logger = structlog.get_logger()

GITHUB_OIDC_ISSUER = "https://token.actions.githubusercontent.com"
GITHUB_JWKS_URL = f"{GITHUB_OIDC_ISSUER}/.well-known/jwks"

_jwks_client = PyJWKClient(GITHUB_JWKS_URL, cache_keys=True, lifespan=3600)


class OidcError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class OidcClaims:
    repository: str
    repository_id: int
    repository_owner_id: int
    sha: str
    ref: str
    environment: str | None
    run_id: str
    job_workflow_ref: str | None = None

    @property
    def workflow_run_url(self) -> str:
        return f"https://github.com/{self.repository}/actions/runs/{self.run_id}"


def _int_claim(payload: dict[str, object], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise OidcError("invalid_claims")
    try:
        return int(value)
    except ValueError:
        raise OidcError("invalid_claims") from None


def _str_claim(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise OidcError("invalid_claims")
    return value


async def verify_github_oidc(token: str) -> OidcClaims:
    settings = get_settings()
    try:
        signing_key = await asyncio.to_thread(_jwks_client.get_signing_key_from_jwt, token)
    except (jwt.PyJWKClientConnectionError, jwt.PyJWKSetError):
        raise OidcError("jwks_unavailable") from None
    except jwt.PyJWTError:
        raise OidcError("invalid_token") from None
    except ValueError:
        # The JWKS endpoint answered with something that is not JSON.
        raise OidcError("jwks_unavailable") from None

    try:
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.sbom_oidc_audience,
            issuer=GITHUB_OIDC_ISSUER,
            options={"require": ["exp", "iss", "aud"]},
        )
    except jwt.ExpiredSignatureError:
        raise OidcError("expired") from None
    except jwt.InvalidAudienceError:
        raise OidcError("wrong_audience") from None
    except jwt.InvalidIssuerError:
        raise OidcError("wrong_issuer") from None
    except jwt.MissingRequiredClaimError:
        raise OidcError("invalid_claims") from None
    except jwt.PyJWTError:
        raise OidcError("invalid_token") from None

    owner_id = _int_claim(payload, "repository_owner_id")
    repository_id = _int_claim(payload, "repository_id")
    if owner_id not in settings.sbom_allowed_owner_ids:
        raise OidcError("owner_not_allowed")

    environment = payload.get("environment")
    workflow_ref = payload.get("job_workflow_ref")
    return OidcClaims(
        repository=_str_claim(payload, "repository"),
        repository_id=repository_id,
        repository_owner_id=owner_id,
        sha=_str_claim(payload, "sha"),
        ref=_str_claim(payload, "ref"),
        environment=environment if isinstance(environment, str) and environment else None,
        run_id=_str_claim(payload, "run_id"),
        job_workflow_ref=workflow_ref if isinstance(workflow_ref, str) and workflow_ref else None,
    )
