"""Short-lived MCP access tokens for service identities (Cerebro).

Lives in the backend (not ``mcp_server``) because the internal API mints these tokens and the
backend must not depend on the MCP package; ``mcp_server.auth.service_access`` re-exports it.
The claim layout mirrors user tokens (``VizzHubOAuthProvider._build_access_token``) plus
``service=True``, so ``VizzHubTokenVerifier`` accepts it unchanged.
"""

from datetime import UTC, datetime, timedelta

import jwt

SERVICE_MCP_TTL = timedelta(minutes=15)
SERVICE_MCP_PERMISSIONS = [
    "sbom:view",
    "scorecard:view",
    "devstack:view",
    "portfolio:view",
    "iso:view",
]
MCP_TOKEN_ISSUER = "vizzhub"
MCP_TOKEN_AUDIENCE = "vizzhub-mcp"


def mint_service_mcp_token(name: str, secret: str) -> tuple[str, datetime]:
    """Sign an MCP access token for service *name*. Returns (token, expiry)."""
    now = datetime.now(UTC)
    expiry = now + SERVICE_MCP_TTL
    subject = f"service:{name}"
    payload = {
        "sub": subject,
        "client_id": subject,
        "email": "",
        "roles": [],
        "permissions": list(SERVICE_MCP_PERMISSIONS),
        "scopes": ["read"],
        "service": True,
        "iss": MCP_TOKEN_ISSUER,
        "aud": MCP_TOKEN_AUDIENCE,
        "iat": now,
        "exp": expiry,
    }
    return jwt.encode(payload, secret, algorithm="HS256"), expiry
