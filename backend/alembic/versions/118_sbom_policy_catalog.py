"""Store the POL09 catalog (prohibited libraries, support windows) as data.

Revision ID: 118_sbom_policy_catalog
Revises: 117_sbom_policy
"""

from collections.abc import Sequence

from alembic import op

revision: str = "118_sbom_policy_catalog"
down_revision: str | None = "117_sbom_policy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALERT_NAME = "sbom_policy_candidate"
ALERT_TEMPLATE = ":mag: SBOM policy: {summary} <{catalog_url}|Review>"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_policy_prohibited_libraries (
            id UUID PRIMARY KEY,
            ecosystem VARCHAR(20) NOT NULL,
            name VARCHAR(255) NOT NULL,
            display_name VARCHAR(255) NOT NULL,
            replacement TEXT NOT NULL,
            reason TEXT NOT NULL,
            origin VARCHAR(20) NOT NULL,
            added_by_id UUID REFERENCES users (id) ON DELETE SET NULL,
            added_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            removed_at TIMESTAMPTZ
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_sbom_policy_prohibited_active "
        "ON sbom_policy_prohibited_libraries (ecosystem, name) WHERE removed_at IS NULL"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_policy_support_windows (
            id UUID PRIMARY KEY,
            component VARCHAR(20) NOT NULL,
            line VARCHAR(20) NOT NULL,
            end_of_support DATE,
            source VARCHAR(20) NOT NULL,
            refreshed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_sbom_policy_window_line UNIQUE (component, line)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_policy_candidates (
            id UUID PRIMARY KEY,
            ecosystem VARCHAR(20) NOT NULL,
            name VARCHAR(255) NOT NULL,
            display_name VARCHAR(255) NOT NULL,
            signals JSONB NOT NULL,
            evidence JSONB NOT NULL,
            projects JSONB NOT NULL,
            status VARCHAR(20) NOT NULL,
            first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            decided_by_id UUID REFERENCES users (id) ON DELETE SET NULL,
            decided_at TIMESTAMPTZ,
            note TEXT,
            CONSTRAINT uq_sbom_policy_candidate UNIQUE (ecosystem, name)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_policy_catalog_changes (
            id UUID PRIMARY KEY,
            at TIMESTAMPTZ NOT NULL DEFAULT now(),
            actor_id UUID REFERENCES users (id) ON DELETE SET NULL,
            action VARCHAR(30) NOT NULL,
            subject VARCHAR(255) NOT NULL,
            detail TEXT NOT NULL
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_policy_observed_packages (
            project_id UUID NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
            ecosystem VARCHAR(20) NOT NULL,
            name VARCHAR(255) NOT NULL,
            display_name VARCHAR(255) NOT NULL,
            last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (project_id, ecosystem, name)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sbom_policy_package_meta (
            ecosystem VARCHAR(20) NOT NULL,
            name VARCHAR(255) NOT NULL,
            fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            deprecated TEXT,
            latest_published_at TIMESTAMPTZ,
            maintained_score INTEGER,
            source_project VARCHAR(255),
            evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
            PRIMARY KEY (ecosystem, name)
        )
        """
    )
    op.execute(
        """
        INSERT INTO sbom_policy_prohibited_libraries
            (id, ecosystem, name, display_name, replacement, reason, origin)
        SELECT gen_random_uuid(), v.ecosystem, v.name, v.display_name, v.replacement, v.reason,
               v.origin
        FROM (VALUES
            ('pypi', 'pycrypto', 'pycrypto', 'cryptography or pycryptodome', 'POL09 Annex A (2026-12-08)', 'seed'),
            ('pypi', 'python-jose', 'python-jose', 'pyjwt or joserfc', 'POL09 Annex A (2026-12-08)', 'seed'),
            ('npm', 'crypto-js', 'crypto-js', 'Web Crypto API or node:crypto', 'POL09 Annex A (2026-12-08)', 'seed'),
            ('npm', 'bcrypt-nodejs', 'bcrypt-nodejs', 'bcrypt or bcryptjs', 'POL09 Annex A (2026-12-08)', 'seed')
        ) AS v (ecosystem, name, display_name, replacement, reason, origin)
        WHERE NOT EXISTS (
            SELECT 1 FROM sbom_policy_prohibited_libraries p
            WHERE p.ecosystem = v.ecosystem AND p.name = v.name AND p.removed_at IS NULL
        )
        """
    )
    op.execute(
        """
        INSERT INTO sbom_policy_support_windows (id, component, line, end_of_support, source)
        SELECT gen_random_uuid(), v.component, v.line, v.end_of_support::date, v.source
        FROM (VALUES
            ('node', '16', '2023-09-11', 'seed'),
            ('node', '17', '2022-06-01', 'seed'),
            ('node', '18', '2025-04-30', 'seed'),
            ('node', '19', '2023-06-01', 'seed'),
            ('node', '20', '2026-04-30', 'seed'),
            ('node', '21', '2024-06-01', 'seed'),
            ('node', '22', '2027-04-30', 'seed'),
            ('node', '23', '2025-06-01', 'seed'),
            ('node', '24', '2028-04-30', 'seed'),
            ('node', '25', '2026-06-01', 'seed'),
            ('node', '26', '2029-04-30', 'seed'),
            ('python', '3.6', '2021-12-23', 'seed'),
            ('python', '3.7', '2023-06-27', 'seed'),
            ('python', '3.8', '2024-10-07', 'seed'),
            ('python', '3.9', '2025-10-31', 'seed'),
            ('python', '3.10', '2026-10-31', 'seed'),
            ('python', '3.11', '2027-10-31', 'seed'),
            ('python', '3.12', '2028-10-31', 'seed'),
            ('python', '3.13', '2029-10-31', 'seed'),
            ('python', '3.14', '2030-10-31', 'seed'),
            ('debian', '10', '2024-06-30', 'seed'),
            ('debian', '11', '2026-08-31', 'seed'),
            ('debian', '12', '2028-06-30', 'seed'),
            ('debian', '13', '2030-06-30', 'seed'),
            ('ubuntu', '18.04', '2023-05-31', 'seed'),
            ('ubuntu', '20.04', '2025-05-31', 'seed'),
            ('ubuntu', '22.04', '2027-06-01', 'seed'),
            ('ubuntu', '23.10', '2024-07-11', 'seed'),
            ('ubuntu', '24.04', '2029-05-31', 'seed'),
            ('ubuntu', '24.10', '2025-07-10', 'seed'),
            ('ubuntu', '25.04', '2026-01-15', 'seed'),
            ('ubuntu', '25.10', '2026-07-09', 'seed'),
            ('ubuntu', '26.04', '2031-05-29', 'seed'),
            ('alpine', '3.16', '2024-05-23', 'seed'),
            ('alpine', '3.17', '2024-11-22', 'seed'),
            ('alpine', '3.18', '2025-05-09', 'seed'),
            ('alpine', '3.19', '2025-11-01', 'seed'),
            ('alpine', '3.20', '2026-04-01', 'seed'),
            ('alpine', '3.21', '2026-11-01', 'seed'),
            ('alpine', '3.22', '2027-05-01', 'seed'),
            ('alpine', '3.23', '2027-11-01', 'seed')
        ) AS v (component, line, end_of_support, source)
        ON CONFLICT (component, line) DO NOTHING
        """
    )
    op.execute(
        f"""
        INSERT INTO alert_definitions
            (name, description, category, channel_type, schedule, is_enabled, config_json)
        VALUES (
            '{ALERT_NAME}',
            'Notifies leadership when the weekly refresh finds a new prohibited-library candidate.',
            'security',
            'leadership',
            'event',
            true,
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
    op.execute("DROP TABLE IF EXISTS sbom_policy_package_meta")
    op.execute("DROP TABLE IF EXISTS sbom_policy_observed_packages")
    op.execute("DROP TABLE IF EXISTS sbom_policy_catalog_changes")
    op.execute("DROP TABLE IF EXISTS sbom_policy_candidates")
    op.execute("DROP TABLE IF EXISTS sbom_policy_support_windows")
    op.execute("DROP TABLE IF EXISTS sbom_policy_prohibited_libraries")
