"""Cerebro GitHub App: mints installation tokens narrowed to one repo.

The App's private key lives only in VizzHub. Error messages carry status codes and
exception classes, never the key, the app JWT or a minted token.
"""

import base64
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx
import jwt
import structlog
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from app.config import get_settings

logger = structlog.get_logger()

GITHUB_API = "https://api.github.com"
GITHUB_TIMEOUT_SECONDS = 10
CEREBRO_APP_PERMISSIONS: dict[str, str] = {
    "contents": "write",
    "pull_requests": "write",
    "actions": "write",
    "metadata": "read",
    "vulnerability_alerts": "read",
}
# GitHub rejects app JWTs that live longer than 10 minutes; iat is backdated for clock drift.
JWT_BACKDATE = timedelta(seconds=60)
JWT_LIFETIME = timedelta(minutes=9)
REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class GithubAppError(Exception):
    """GitHub refused or failed a request. The message never holds a secret."""


@dataclass(frozen=True)
class InstallationToken:
    token: str = field(repr=False)
    expires_at: datetime


def _json_object(response: httpx.Response) -> dict[str, object]:
    try:
        body = response.json()
    except ValueError:
        raise GithubAppError("GitHub returned a non-JSON body") from None
    if not isinstance(body, dict):
        raise GithubAppError("GitHub returned an unexpected JSON shape")
    return body


def _is_valid_repo(repo: str) -> bool:
    return bool(REPO_PATTERN.match(repo)) and ".." not in repo


class GithubAppClient:
    def __init__(self, app_id: str, private_key_pem: str, http: httpx.AsyncClient) -> None:
        self._app_id = app_id
        self._private_key = private_key_pem
        self._http = http

    def __repr__(self) -> str:
        return f"GithubAppClient(app_id={self._app_id!r})"

    def app_jwt(self, now: datetime | None = None) -> str:
        issued = (now or datetime.now(UTC)) - JWT_BACKDATE
        claims = {
            "iat": int(issued.timestamp()),
            "exp": int((issued + JWT_BACKDATE + JWT_LIFETIME).timestamp()),
            "iss": self._app_id,
        }
        return jwt.encode(claims, self._private_key, algorithm="RS256")

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.app_jwt()}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    async def installation_id(self, repo: str) -> int | None:
        if not _is_valid_repo(repo):
            return None
        response = await self._http.get(
            f"{GITHUB_API}/repos/{repo}/installation", headers=self._headers()
        )
        if response.status_code == httpx.codes.NOT_FOUND:
            return None
        if not response.is_success:
            raise GithubAppError(f"installation lookup failed with HTTP {response.status_code}")
        installation = _json_object(response).get("id")
        if not isinstance(installation, int):
            raise GithubAppError("installation lookup returned no id")
        return installation

    async def repo_token(self, repo: str) -> InstallationToken | None:
        installation = await self.installation_id(repo)
        if installation is None:
            return None
        response = await self._http.post(
            f"{GITHUB_API}/app/installations/{installation}/access_tokens",
            headers=self._headers(),
            json={"repositories": [repo.split("/")[1]], "permissions": CEREBRO_APP_PERMISSIONS},
        )
        if not response.is_success:
            raise GithubAppError(f"token request failed with HTTP {response.status_code}")
        body = _json_object(response)
        token, expires_at = body.get("token"), body.get("expires_at")
        if not isinstance(token, str) or not token or not isinstance(expires_at, str):
            raise GithubAppError("token response is missing token or expires_at")
        try:
            expiry = datetime.fromisoformat(expires_at)
        except ValueError:
            raise GithubAppError("token response has an unparseable expires_at") from None
        return InstallationToken(token=token, expires_at=expiry)


def _decode_private_key(key_b64: str) -> str | None:
    try:
        pem = base64.b64decode(key_b64, validate=True).decode()
        key = load_pem_private_key(pem.encode(), password=None)
        if not isinstance(key, rsa.RSAPrivateKey):
            logger.error("github_app_misconfigured", error="NotRsaKey")
            return None
    except (ValueError, TypeError, UnsupportedAlgorithm) as exc:
        # ValueError covers binascii.Error and UnicodeDecodeError.
        # Exception class only: the message of a key-parsing error may quote key material.
        logger.error("github_app_misconfigured", error=type(exc).__name__)
        return None
    return pem


def cerebro_app_client(http: httpx.AsyncClient) -> GithubAppClient | None:
    """The Cerebro App client, or None when the App is not configured."""
    settings = get_settings()
    if not settings.cerebro_github_app_id or not settings.cerebro_github_app_private_key_b64:
        return None
    pem = _decode_private_key(settings.cerebro_github_app_private_key_b64)
    if pem is None:
        return None
    return GithubAppClient(settings.cerebro_github_app_id, pem, http)
