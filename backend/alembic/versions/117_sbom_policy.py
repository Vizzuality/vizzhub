"""Add SBOM crypto-policy tables and the policy-finding alert definition.

Revision ID: 117_sbom_policy
Revises: 116_project_github_tokens
"""

from collections.abc import Sequence

from alembic import op

revision: str = "117_sbom_policy"
down_revision: str | None = "116_project_github_tokens"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALERT_NAME = "sbom_policy_finding"
ALERT_TEMPLATE = ":lock: *{project_name}* · SBOM policy: {summary} <{policy_url}|Details>"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_policy_findings (
            id UUID PRIMARY KEY,
            project_id UUID NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
            rule VARCHAR(40) NOT NULL,
            subject VARCHAR(255) NOT NULL,
            detected_version VARCHAR(255),
            locations JSONB NOT NULL,
            source VARCHAR(20) NOT NULL,
            status VARCHAR(20) NOT NULL,
            first_detected_at TIMESTAMPTZ NOT NULL,
            effective_at TIMESTAMPTZ NOT NULL,
            deadline_at TIMESTAMPTZ NOT NULL,
            last_seen_at TIMESTAMPTZ NOT NULL,
            resolved_at TIMESTAMPTZ,
            notified_state VARCHAR(20),
            CONSTRAINT uq_sbom_policy_findings_subject UNIQUE (project_id, rule, subject)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_sbom_policy_findings_status ON sbom_policy_findings (status)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_policy_exceptions (
            id UUID PRIMARY KEY,
            project_id UUID NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
            rule VARCHAR(40) NOT NULL,
            subject VARCHAR(255) NOT NULL,
            reason TEXT NOT NULL,
            compensating_measures TEXT NOT NULL,
            requested_by_id UUID REFERENCES users (id) ON DELETE SET NULL,
            requested_at TIMESTAMPTZ NOT NULL,
            status VARCHAR(20) NOT NULL,
            decided_by_id UUID REFERENCES users (id) ON DELETE SET NULL,
            decided_at TIMESTAMPTZ,
            decision_note TEXT,
            expires_at TIMESTAMPTZ
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_sbom_policy_exceptions_subject "
        "ON sbom_policy_exceptions (project_id, rule, subject)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_policy_project_status (
            project_id UUID PRIMARY KEY REFERENCES projects (id) ON DELETE CASCADE,
            last_run_at TIMESTAMPTZ NOT NULL,
            ok BOOLEAN NOT NULL,
            error TEXT,
            undetermined JSONB NOT NULL DEFAULT '[]'::jsonb
        )
        """
    )
    op.execute(
        f"""
        INSERT INTO alert_definitions
            (name, description, category, channel_type, schedule, is_enabled, config_json)
        VALUES (
            '{ALERT_NAME}',
            'Notifies the project channel when a crypto-policy finding opens or nears its deadline.',
            'security',
            'project',
            'event',
            false,
            '{{}}'::jsonb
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
    op.execute("DROP TABLE IF EXISTS sbom_policy_project_status")
    op.execute("DROP TABLE IF EXISTS sbom_policy_exceptions")
    op.execute("DROP TABLE IF EXISTS sbom_policy_findings")
