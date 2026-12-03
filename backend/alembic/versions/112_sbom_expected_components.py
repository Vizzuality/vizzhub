"""Track which components a deploy expected, so a partial upload counts as missing.

Revision ID: 112_sbom_expected_components
Revises: 111_sbom_platform_services
"""

from collections.abc import Sequence

from alembic import op

revision: str = "112_sbom_expected_components"
down_revision: str | None = "111_sbom_platform_services"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALERT_NAME = "sbom_missing_on_deploy"
OLD_TEMPLATE = (
    ":warning: Production deploy without SBOM: *{repository}* ({environment}) "
    "commit {commit_short} · project *{project_name}*. <{coverage_url}|SBOM coverage>"
)
NEW_TEMPLATE = (
    ":warning: Production deploy without SBOM: *{repository}* ({environment}) "
    "commit {commit_short} · project *{project_name}* · missing: {missing_components}. "
    "<{coverage_url}|SBOM coverage>"
)


def _swap_template(old: str, new: str) -> None:
    # Only the seeded text: a template edited in the admin UI is left alone.
    op.execute(
        f"""
        UPDATE message_templates SET message_template = '{new}'
        WHERE template_type = 'initial'
          AND message_template = '{old}'
          AND alert_definition_id IN (
              SELECT id FROM alert_definitions WHERE name = '{ALERT_NAME}'
          )
        """
    )


def upgrade() -> None:
    op.execute("ALTER TABLE sbom_documents ADD COLUMN IF NOT EXISTS expected_components JSONB")
    op.execute("ALTER TABLE sbom_deploy_events ADD COLUMN IF NOT EXISTS missing_components JSONB")
    _swap_template(OLD_TEMPLATE, NEW_TEMPLATE)


def downgrade() -> None:
    _swap_template(NEW_TEMPLATE, OLD_TEMPLATE)
    op.execute("ALTER TABLE sbom_deploy_events DROP COLUMN IF EXISTS missing_components")
    op.execute("ALTER TABLE sbom_documents DROP COLUMN IF EXISTS expected_components")
