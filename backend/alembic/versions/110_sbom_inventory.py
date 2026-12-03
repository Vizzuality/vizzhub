"""Add the SBOM inventory tables and the missing-SBOM alert definition.

Revision ID: 110_sbom_inventory
Revises: 109_github_pr_cache
"""

from collections.abc import Sequence

from alembic import op

revision: str = "110_sbom_inventory"
down_revision: str | None = "109_github_pr_cache"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALERT_NAME = "sbom_missing_on_deploy"
ALERT_TEMPLATE = (
    ":warning: Production deploy without SBOM: *{repository}* ({environment}) "
    "commit {commit_short} · project *{project_name}*. <{coverage_url}|SBOM coverage>"
)


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_repositories (
            repository_id BIGINT PRIMARY KEY,
            full_name VARCHAR(255) NOT NULL,
            previous_full_name VARCHAR(255),
            first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_documents (
            id UUID PRIMARY KEY,
            repository_id BIGINT NOT NULL REFERENCES sbom_repositories (repository_id),
            component VARCHAR(64) NOT NULL,
            environment VARCHAR(100) NOT NULL,
            image VARCHAR(512) NOT NULL,
            digest VARCHAR(80) NOT NULL,
            commit_sha VARCHAR(40) NOT NULL,
            ref VARCHAR(255) NOT NULL,
            workflow_run_url TEXT NOT NULL,
            generator VARCHAR(255),
            spec_version VARCHAR(10) NOT NULL,
            storage_key TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            component_count INTEGER NOT NULL,
            counts_by_type JSONB NOT NULL,
            licenses JSONB NOT NULL,
            received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_sbom_documents_deploy
                UNIQUE (repository_id, digest, commit_sha, component, environment)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_sbom_documents_repo_commit_env
        ON sbom_documents (repository_id, commit_sha, environment)
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_document_projects (
            document_id UUID NOT NULL REFERENCES sbom_documents (id) ON DELETE CASCADE,
            project_id UUID NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
            is_current BOOLEAN NOT NULL,
            PRIMARY KEY (document_id, project_id)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_sbom_document_projects_current
        ON sbom_document_projects (project_id) WHERE is_current
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_components (
            id BIGSERIAL PRIMARY KEY,
            document_id UUID NOT NULL REFERENCES sbom_documents (id) ON DELETE CASCADE,
            name VARCHAR(512) NOT NULL,
            normalized_name VARCHAR(512) NOT NULL,
            version VARCHAR(255),
            type VARCHAR(64) NOT NULL,
            purl TEXT,
            licenses JSONB NOT NULL
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_sbom_components_normalized_name "
        "ON sbom_components (normalized_name)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_sbom_components_document_id ON sbom_components (document_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_deploy_events (
            id UUID PRIMARY KEY,
            deployment_id BIGINT NOT NULL UNIQUE,
            repository_id BIGINT NOT NULL,
            repository_full_name VARCHAR(255) NOT NULL,
            environment VARCHAR(100) NOT NULL,
            commit_sha VARCHAR(40) NOT NULL,
            deployed_at TIMESTAMPTZ NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            notified_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        f"""
        INSERT INTO alert_definitions
            (name, description, category, channel_type, schedule, is_enabled, config_json)
        VALUES (
            '{ALERT_NAME}',
            'Notifies leadership when a production deploy has no SBOM recorded.',
            'security',
            'leadership',
            'event',
            false,
            '{{"recipient_slack_user_id": ""}}'::jsonb
        )
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        f"""
        INSERT INTO message_templates
            (alert_definition_id, template_type, message_template, is_active)
        SELECT id, 'initial', '{ALERT_TEMPLATE}', true
        FROM alert_definitions WHERE name = '{ALERT_NAME}'
        AND NOT EXISTS (
            SELECT 1 FROM message_templates m WHERE m.alert_definition_id = alert_definitions.id
        )
        """
    )


def downgrade() -> None:
    op.execute(
        f"""
        DELETE FROM message_templates
        WHERE alert_definition_id = (SELECT id FROM alert_definitions WHERE name = '{ALERT_NAME}')
        """
    )
    op.execute(f"DELETE FROM alert_definitions WHERE name = '{ALERT_NAME}'")
    op.execute("DROP TABLE IF EXISTS sbom_deploy_events")
    op.execute("DROP TABLE IF EXISTS sbom_components")
    op.execute("DROP TABLE IF EXISTS sbom_document_projects")
    op.execute("DROP TABLE IF EXISTS sbom_documents")
    op.execute("DROP TABLE IF EXISTS sbom_repositories")
