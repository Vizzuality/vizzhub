"""Let the missing-SBOM alert post to a channel picked in the alert admin.

Revision ID: 113_sbom_alert_channel
Revises: 112_sbom_expected_components
"""

from collections.abc import Sequence

from alembic import op

revision: str = "113_sbom_alert_channel"
down_revision: str | None = "112_sbom_expected_components"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALERT_NAME = "sbom_missing_on_deploy"
DESCRIPTION = (
    "Notifies a Slack channel (leadership by default) when a production deploy "
    "has no SBOM, or only part of its components."
)


def upgrade() -> None:
    # The alert never DMs a user; the channel key makes the admin show a channel picker.
    # An empty channel keeps the leadership channel.
    op.execute(
        f"""
        UPDATE alert_definitions
        SET config_json = (COALESCE(config_json, '{{}}'::jsonb) - 'recipient_slack_user_id')
            || jsonb_build_object(
                'recipient_slack_channel_id',
                COALESCE(config_json->>'recipient_slack_channel_id', '')
            ),
            description = '{DESCRIPTION}'
        WHERE name = '{ALERT_NAME}'
        """
    )


def downgrade() -> None:
    op.execute(
        f"""
        UPDATE alert_definitions
        SET config_json = '{{"recipient_slack_user_id": ""}}'::jsonb,
            description = 'Notifies leadership when a production deploy has no SBOM recorded.'
        WHERE name = '{ALERT_NAME}'
        """
    )
