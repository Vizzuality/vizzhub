"""Add per-project manual platform services for the SBOM inventory.

Revision ID: 111_sbom_platform_services
Revises: 110_sbom_inventory
"""

from collections.abc import Sequence

from alembic import op

revision: str = "111_sbom_platform_services"
down_revision: str | None = "110_sbom_inventory"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_platform_services (
            id UUID PRIMARY KEY,
            project_id UUID NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
            name VARCHAR(255) NOT NULL,
            normalized_name VARCHAR(255) NOT NULL,
            version VARCHAR(100),
            provider VARCHAR(100),
            notes TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_sbom_platform_services_normalized_name "
        "ON sbom_platform_services (normalized_name)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_sbom_platform_services_project_id "
        "ON sbom_platform_services (project_id)"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_sbom_platform_services_identity "
        "ON sbom_platform_services (project_id, normalized_name, COALESCE(provider, ''))"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS sbom_platform_services")
