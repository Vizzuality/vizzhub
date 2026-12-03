"""Schema for deploy environment mapping, collector components and SBOM fidelity.

Revision ID: 114_sbom_collector
Revises: 113_sbom_alert_channel
"""

from collections.abc import Sequence

from alembic import op

revision: str = "114_sbom_collector"
down_revision: str | None = "113_sbom_alert_channel"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_environment_names (
            id UUID PRIMARY KEY,
            repository_id BIGINT NOT NULL,
            repository_full_name VARCHAR(255) NOT NULL,
            name VARCHAR(255) NOT NULL,
            target VARCHAR(20),
            mode VARCHAR(20) NOT NULL DEFAULT 'action',
            deploy_count INTEGER NOT NULL DEFAULT 0,
            last_deployment_id BIGINT,
            first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_sbom_environment_names_repo_name UNIQUE (repository_id, name)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_collector_components (
            id UUID PRIMARY KEY,
            project_id UUID NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
            name VARCHAR(64) NOT NULL,
            context VARCHAR(255) NOT NULL DEFAULT '.',
            dockerfile VARCHAR(255) NOT NULL DEFAULT 'Dockerfile',
            target VARCHAR(64),
            source VARCHAR(20) NOT NULL DEFAULT 'rebuild',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_sbom_collector_components_project_name UNIQUE (project_id, name)
        )
        """
    )
    op.execute(
        "ALTER TABLE sbom_deploy_events ADD COLUMN IF NOT EXISTS raw_environment VARCHAR(255)"
    )
    op.execute("ALTER TABLE sbom_deploy_events ALTER COLUMN environment TYPE VARCHAR(255)")
    op.execute(
        "ALTER TABLE sbom_deploy_events "
        "ADD COLUMN IF NOT EXISTS collection_mode VARCHAR(20) NOT NULL DEFAULT 'action'"
    )
    op.execute("ALTER TABLE sbom_deploy_events ADD COLUMN IF NOT EXISTS expected_components JSONB")
    op.execute(
        "ALTER TABLE sbom_deploy_events "
        "ADD COLUMN IF NOT EXISTS collector_attempts JSONB NOT NULL DEFAULT '{}'::jsonb"
    )
    op.execute("ALTER TABLE sbom_deploy_events ADD COLUMN IF NOT EXISTS collector_error TEXT")
    op.execute(
        "ALTER TABLE sbom_documents "
        "ADD COLUMN IF NOT EXISTS fidelity VARCHAR(20) NOT NULL DEFAULT 'exact'"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE sbom_documents DROP COLUMN IF EXISTS fidelity")
    op.execute("ALTER TABLE sbom_deploy_events DROP COLUMN IF EXISTS collector_error")
    op.execute("ALTER TABLE sbom_deploy_events DROP COLUMN IF EXISTS collector_attempts")
    op.execute("ALTER TABLE sbom_deploy_events DROP COLUMN IF EXISTS expected_components")
    op.execute("ALTER TABLE sbom_deploy_events DROP COLUMN IF EXISTS collection_mode")
    op.execute("ALTER TABLE sbom_deploy_events DROP COLUMN IF EXISTS raw_environment")
    op.execute("DROP TABLE IF EXISTS sbom_collector_components")
    op.execute("DROP TABLE IF EXISTS sbom_environment_names")
