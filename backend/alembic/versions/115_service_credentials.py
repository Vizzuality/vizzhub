"""Machine credentials for service callers.

Revision ID: 115_service_credentials
Revises: 114_sbom_collector
"""

from collections.abc import Sequence

from alembic import op

revision: str = "115_service_credentials"
down_revision: str | None = "114_sbom_collector"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS service_credentials (
            id UUID PRIMARY KEY,
            name VARCHAR(64) NOT NULL,
            secret_hash CHAR(64) NOT NULL,
            prefix VARCHAR(16) NOT NULL,
            scopes JSONB NOT NULL DEFAULT '[]'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_used_at TIMESTAMPTZ,
            revoked_at TIMESTAMPTZ,
            CONSTRAINT uq_service_credentials_name UNIQUE (name),
            CONSTRAINT uq_service_credentials_secret_hash UNIQUE (secret_hash)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS service_credentials")
